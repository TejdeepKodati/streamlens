"""FastAPI integration tests across telemetry stream, ingest, evaluation, SQL, SSE, and Vercel entrypoint."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.index import app as vercel_app
from backend import app as app_module
from backend.storage.sql_store import StreamStore


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Provide an isolated TestClient backed by a fresh temporary SQLite DB."""
    db_file = tmp_path / "api_test.db"
    monkeypatch.setenv("STREAMLENS_DB_PATH", str(db_file))
    app_module._STORE = StreamStore(db_path=db_file)
    app_module._SCENARIO_EVENTS.clear()
    app_module._LAST_PERSISTED_SIG.clear()
    return TestClient(app_module.app)


def test_vercel_entrypoint_exports_fastapi_app() -> None:
    assert vercel_app is app_module.app


def test_health_and_scenarios_endpoints(client: TestClient) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["scenarios_loaded"] == 3

    scenarios = client.get("/api/scenarios")
    assert scenarios.status_code == 200
    items = scenarios.json()
    assert [item["id"] for item in items] == [
        "edge-spike",
        "payment-db-lock",
        "cdn-cache-stampede",
    ]


def test_stream_and_detector_switching(client: TestClient) -> None:
    for detector in ("isolation_forest", "ewma_mad", "cusum"):
        resp = client.get(
            f"/api/stream/payment-db-lock?detector={detector}&threshold=0.60"
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["detector"] == detector
        assert len(data["points"]) == 160
        assert data["summary"]["anomaly_count"] > 0
        assert len(data["incidents"]) >= 1


def test_ingest_synthetic_and_custom_batch_then_reset(client: TestClient) -> None:
    ingest = client.post(
        "/api/ingest",
        json={
            "scenario": "edge-spike",
            "detector": "ewma_mad",
            "threshold": 0.60,
            "inject_anomaly": True,
            "batch_size": 8,
        },
    )
    assert ingest.status_code == 200
    payload = ingest.json()
    assert payload["ingested_count"] == 8
    assert payload["summary"]["total_events"] == 168
    assert payload["new_anomalies"] >= 1

    custom = client.post(
        "/api/ingest",
        json={
            "scenario": "edge-spike",
            "detector": "ewma_mad",
            "threshold": 0.60,
            "events": [
                {
                    "service": "edge-gateway",
                    "host": "edge-custom-99",
                    "latency_ms": 480.0,
                    "error_rate": 14.5,
                    "throughput_rps": 1950.0,
                    "cpu_pct": 94.0,
                }
            ],
        },
    )
    assert custom.status_code == 200
    assert custom.json()["summary"]["total_events"] == 169
    assert custom.json()["new_anomalies"] == 1

    reset = client.post("/api/reset", json={"scenario": "edge-spike"})
    assert reset.status_code == 200
    assert reset.json()["summary"]["total_events"] == 160


def test_evaluate_endpoint(client: TestClient) -> None:
    resp = client.get("/api/evaluate?scenario=all&threshold=0.60")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_events"] == 480
    assert len(data["detectors"]) == 3
    names = {d["detector"] for d in data["detectors"]}
    assert names == {"isolation_forest", "ewma_mad", "cusum"}


def test_sql_explorer_endpoint_and_injection_block(client: TestClient) -> None:
    presets = client.get("/api/sql/presets")
    assert presets.status_code == 200
    assert len(presets.json()) >= 4

    ok = client.post(
        "/api/sql",
        json={
            "query": (
                "SELECT scenario, COUNT(*) AS rows_n, SUM(is_anomaly) AS anom_n "
                "FROM telemetry_events GROUP BY scenario ORDER BY scenario;"
            )
        },
    )
    assert ok.status_code == 200
    res = ok.json()
    assert res["row_count"] == 3
    assert res["columns"] == ["scenario", "rows_n", "anom_n"]

    bad = client.post(
        "/api/sql",
        json={"query": "SELECT * FROM telemetry_events; DROP TABLE telemetry_events;"},
    )
    assert bad.status_code == 400
    assert "forbidden" in bad.json()["detail"].lower() or "stacked" in bad.json()["detail"].lower()


def test_sse_live_stream_endpoint(client: TestClient) -> None:
    with client.stream(
        "GET",
        "/api/stream/sse?scenario=cdn-cache-stampede&detector=isolation_forest&threshold=0.60&max_events=2&interval_ms=10",
    ) as resp:
        assert resp.status_code == 200
        body = "".join(chunk for chunk in resp.iter_text())
        assert "event: telemetry" in body
        assert "event: done" in body
