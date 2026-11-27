"""Tests for SQL schema, read-only SQL explorer safety, and serverless DB path resolution."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.ml.detectors import cluster_incidents, run_detector
from backend.pipeline.scenarios import generate_scenario_stream
from backend.storage.sql_store import (
    PRESET_QUERIES,
    SqlSafetyError,
    StreamStore,
    resolve_db_path,
    validate_readonly_sql,
)


def _seeded_store(tmp_path: Path) -> StreamStore:
    store = StreamStore(db_path=tmp_path / "test_streamlens.db")
    ev = generate_scenario_stream("edge-spike")
    pts = run_detector(ev, detector="isolation_forest", threshold=0.60)
    inc = cluster_incidents(pts, "edge-spike", "isolation_forest")
    store.replace_scenario_data("edge-spike", pts, inc, "isolation_forest")
    return store


def test_safe_select_and_cte_queries_succeed(tmp_path: Path) -> None:
    store = _seeded_store(tmp_path)
    for preset in PRESET_QUERIES:
        res = store.execute_readonly_sql(preset.query)
        assert res.execution_ms >= 0.0
        assert len(res.columns) > 0

    cte_res = store.execute_readonly_sql(
        "WITH anomal AS (SELECT service, latency_ms FROM telemetry_events WHERE is_anomaly = 1) "
        "SELECT service, COUNT(*) AS cnt FROM anomal GROUP BY service;"
    )
    assert cte_res.row_count >= 1
    assert cte_res.columns == ["service", "cnt"]


@pytest.mark.parametrize(
    "unsafe_sql",
    [
        "",
        "   ",
        "DROP TABLE telemetry_events;",
        "DELETE FROM telemetry_events WHERE 1=1;",
        "INSERT INTO telemetry_events VALUES ('x','s','t',1,'svc','h',1,1,1,1,1,1,0,0,0,'m');",
        "UPDATE telemetry_events SET latency_ms = 0;",
        "ALTER TABLE telemetry_events ADD COLUMN hacked TEXT;",
        "CREATE TABLE evil (id INT);",
        "PRAGMA table_info(telemetry_events);",
        "ATTACH DATABASE '/tmp/pwn.db' AS pwn;",
        "SELECT * FROM telemetry_events; DROP TABLE minute_rollups;",
        "SELECT * FROM telemetry_events /* comment */",
        "SELECT name FROM sqlite_master WHERE type='table';",
        "SELECT * FROM telemetry_events WHERE service = 'DROP' ; DELETE FROM telemetry_events",
    ],
)
def test_unsafe_sql_strictly_rejected(unsafe_sql: str, tmp_path: Path) -> None:
    with pytest.raises(SqlSafetyError):
        validate_readonly_sql(unsafe_sql)

    store = _seeded_store(tmp_path)
    with pytest.raises(SqlSafetyError):
        store.execute_readonly_sql(unsafe_sql)


def test_literal_keyword_inside_quotes_is_safe(tmp_path: Path) -> None:
    store = _seeded_store(tmp_path)
    res = store.execute_readonly_sql(
        "SELECT COUNT(*) AS n FROM telemetry_events WHERE service != 'DROP TABLE';"
    )
    assert res.row_count == 1
    assert res.rows[0][0] == 160


def test_serverless_env_resolves_tmp_db_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("STREAMLENS_DB_PATH", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    resolved = resolve_db_path()
    assert resolved.name == "streamlens.db"
    lowered = str(resolved).lower()
    assert "tmp" in lowered or "temp" in lowered
