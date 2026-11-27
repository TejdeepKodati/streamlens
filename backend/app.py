"""FastAPI application entrypoint for StreamLens telemetry workbench."""

from __future__ import annotations

import asyncio
import json
import math
import threading
from datetime import datetime, timezone
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from backend.ml.detectors import cluster_incidents, run_detector
from backend.ml.evaluator import evaluate_all_detectors
from backend.models import (
    DetectionPoint,
    DetectorType,
    EvaluationResponse,
    IngestRequest,
    ResetRequest,
    ScenarioId,
    ScenarioInfo,
    SqlPreset,
    SqlQueryRequest,
    SqlQueryResponse,
    StreamResponse,
    StreamSummary,
    TelemetryEvent,
)
from backend.pipeline.scenarios import (
    SCENARIO_SPECS,
    generate_batch_events,
    generate_scenario_stream,
    get_scenario_info,
    list_scenarios,
)
from backend.storage.sql_store import PRESET_QUERIES, SqlSafetyError, StreamStore

app = FastAPI(
    title="StreamLens API",
    version="1.0.0",
    description="Real-time telemetry anomaly detection and SQL analytics workbench.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_LOCK = threading.Lock()
_STORE: StreamStore | None = None
_SCENARIO_EVENTS: dict[ScenarioId, list[TelemetryEvent]] = {}
_LAST_PERSISTED_SIG: dict[ScenarioId, tuple[int, str, float]] = {}


def _get_store() -> StreamStore:
    global _STORE
    if _STORE is None:
        _STORE = StreamStore()
    return _STORE


def _ensure_scenario_loaded(scenario: ScenarioId) -> list[TelemetryEvent]:
    store = _get_store()
    if scenario not in _SCENARIO_EVENTS:
        if store.has_scenario(scenario):
            loaded = store.load_scenario_events(scenario)
            _SCENARIO_EVENTS[scenario] = loaded if loaded else generate_scenario_stream(scenario)
        else:
            _SCENARIO_EVENTS[scenario] = generate_scenario_stream(scenario)
    return _SCENARIO_EVENTS[scenario]


def _ensure_all_seeded() -> None:
    """Seed all benchmark scenarios into SQL store if empty so SQL Explorer has full data immediately."""
    store = _get_store()
    for sid in SCENARIO_SPECS:
        events = _ensure_scenario_loaded(sid)
        if not store.has_scenario(sid):
            det = SCENARIO_SPECS[sid].recommended_detector
            points = run_detector(events, detector=det, threshold=0.60)
            incidents = cluster_incidents(points, sid, det)
            store.replace_scenario_data(sid, points, incidents, det)
            _LAST_PERSISTED_SIG[sid] = (len(events), det, 0.60)


def _percentile_95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))
    return ordered[idx]


def _build_stream_response(
    scenario: ScenarioId,
    detector: DetectorType,
    threshold: float,
    ingested_count: int = 0,
    new_anomalies: int = 0,
    limit: int | None = None,
) -> StreamResponse:
    with _LOCK:
        _ensure_all_seeded()
        events = list(_ensure_scenario_loaded(scenario))
        store = _get_store()

        points = run_detector(events, detector=detector, threshold=threshold)
        incidents = cluster_incidents(points, scenario, detector)

        sig = (len(events), detector, round(threshold, 3))
        if _LAST_PERSISTED_SIG.get(scenario) != sig:
            store.replace_scenario_data(scenario, points, incidents, detector)
            _LAST_PERSISTED_SIG[scenario] = sig

    display_points = points[-limit:] if limit and limit > 0 else points
    anom_count = sum(1 for p in display_points if p.is_anomaly)
    total = len(display_points)
    latencies = [p.latency_ms for p in display_points]

    summary = StreamSummary(
        total_events=total,
        anomaly_count=anom_count,
        anomaly_rate_pct=round((100.0 * anom_count / total) if total else 0.0, 2),
        p95_latency_ms=round(_percentile_95(latencies), 2),
        mean_error_rate=round(
            (sum(p.error_rate for p in display_points) / total) if total else 0.0, 3
        ),
        active_incidents=len(incidents),
        mean_anomaly_score=round(
            (sum(p.anomaly_score for p in display_points) / total) if total else 0.0, 4
        ),
    )

    return StreamResponse(
        scenario=get_scenario_info(scenario, len(events)),
        detector=detector,
        threshold=round(threshold, 2),
        ingested_count=ingested_count,
        new_anomalies=new_anomalies,
        summary=summary,
        points=display_points,
        incidents=incidents,
    )


@app.get("/api/health")
def health_check() -> dict[str, object]:
    with _LOCK:
        _ensure_all_seeded()
        store = _get_store()
        return {
            "status": "ok",
            "service": "streamlens",
            "version": "1.0.0",
            "db_backend": store.dialect,
            "db_path": str(store.db_path),
            "scenarios_loaded": len(SCENARIO_SPECS),
        }


@app.get("/api/scenarios", response_model=list[ScenarioInfo])
def get_scenarios() -> list[ScenarioInfo]:
    with _LOCK:
        _ensure_all_seeded()
        counts = {sid: len(_ensure_scenario_loaded(sid)) for sid in SCENARIO_SPECS}
        return list_scenarios(counts)


@app.get("/api/stream/sse")
async def stream_sse(
    scenario: ScenarioId = Query(default="edge-spike"),
    detector: DetectorType = Query(default="isolation_forest"),
    threshold: float = Query(default=0.60, ge=0.1, le=0.99),
    max_events: int = Query(default=12, ge=1, le=60),
    interval_ms: int = Query(default=750, ge=10, le=5000),
) -> StreamingResponse:
    """Server-Sent Events live telemetry feed appending scored observations."""

    async def event_generator() -> AsyncIterator[str]:
        for tick in range(max_events):
            with _LOCK:
                _ensure_all_seeded()
                events = _ensure_scenario_loaded(scenario)
                last_epoch = events[-1].epoch_sec if events else 1764244800
                inject = tick % 5 == 3
                new_batch = generate_batch_events(
                    scenario=scenario,
                    start_epoch=last_epoch,
                    start_index=len(events),
                    batch_size=1,
                    inject_anomaly=inject,
                )
                if inject:
                    # Force single-tick anomaly profile for live SSE demonstration
                    new_batch = generate_batch_events(
                        scenario=scenario,
                        start_epoch=last_epoch,
                        start_index=len(events),
                        batch_size=3,
                        inject_anomaly=True,
                    )[1:2]
                    new_batch[0].epoch_sec = last_epoch + 30
                    new_batch[0].timestamp = datetime.fromtimestamp(
                        new_batch[0].epoch_sec, tz=timezone.utc
                    ).strftime("%Y-%m-%dT%H:%M:%SZ")
                    new_batch[0].event_id = f"sse-{scenario[:4]}-{len(events):04d}"

                events.extend(new_batch)
                if len(events) > 360:
                    del events[: len(events) - 360]

                scored: list[DetectionPoint] = run_detector(
                    events, detector=detector, threshold=threshold
                )
                latest_point = scored[-1]
                incidents = cluster_incidents(scored, scenario, detector)
                _get_store().replace_scenario_data(scenario, scored, incidents, detector)
                _LAST_PERSISTED_SIG[scenario] = (len(events), detector, round(threshold, 3))

            payload = json.dumps(latest_point.model_dump())
            yield f"event: telemetry\ndata: {payload}\n\n"
            await asyncio.sleep(interval_ms / 1000.0)

        yield 'event: done\ndata: {"status":"completed"}\n\n'

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/stream/{scenario}", response_model=StreamResponse)
def get_stream(
    scenario: ScenarioId,
    detector: DetectorType = Query(default="isolation_forest"),
    threshold: float = Query(default=0.60, ge=0.1, le=0.99),
    limit: int | None = Query(default=None, ge=10, le=500),
) -> StreamResponse:
    return _build_stream_response(
        scenario=scenario,
        detector=detector,
        threshold=threshold,
        limit=limit,
    )


@app.post("/api/ingest", response_model=StreamResponse)
def ingest_batch(payload: IngestRequest) -> StreamResponse:
    with _LOCK:
        _ensure_all_seeded()
        events = _ensure_scenario_loaded(payload.scenario)
        last_epoch = events[-1].epoch_sec if events else 1764244800

        incoming: list[TelemetryEvent] = []
        if payload.events:
            for idx, item in enumerate(payload.events):
                epoch = last_epoch + (idx + 1) * 30
                ts = item.timestamp or datetime.fromtimestamp(
                    epoch, tz=timezone.utc
                ).strftime("%Y-%m-%dT%H:%M:%SZ")
                incoming.append(
                    TelemetryEvent(
                        event_id=f"cust-{payload.scenario[:4]}-{len(events) + idx:04d}",
                        scenario=payload.scenario,
                        timestamp=ts,
                        epoch_sec=epoch,
                        service=item.service,
                        host=item.host,
                        latency_ms=item.latency_ms,
                        error_rate=item.error_rate,
                        throughput_rps=item.throughput_rps,
                        cpu_pct=item.cpu_pct,
                        db_lock_wait_ms=item.db_lock_wait_ms,
                        cache_miss_pct=item.cache_miss_pct,
                        ground_truth_anomaly=item.ground_truth_anomaly,
                        incident_tag="custom_ingest",
                    )
                )
        else:
            incoming = generate_batch_events(
                scenario=payload.scenario,
                start_epoch=last_epoch,
                start_index=len(events),
                batch_size=payload.batch_size,
                inject_anomaly=payload.inject_anomaly,
            )

        events.extend(incoming)
        if len(events) > 360:
            del events[: len(events) - 360]

    response = _build_stream_response(
        scenario=payload.scenario,
        detector=payload.detector,
        threshold=payload.threshold,
        ingested_count=len(incoming),
    )
    incoming_ids = {ev.event_id for ev in incoming}
    response.new_anomalies = sum(
        1 for pt in response.points if pt.event_id in incoming_ids and pt.is_anomaly
    )
    return response


@app.post("/api/reset", response_model=StreamResponse)
def reset_scenario(
    payload: ResetRequest,
    detector: DetectorType = Query(default="isolation_forest"),
    threshold: float = Query(default=0.60, ge=0.1, le=0.99),
) -> StreamResponse:
    with _LOCK:
        _SCENARIO_EVENTS[payload.scenario] = generate_scenario_stream(payload.scenario)
        _LAST_PERSISTED_SIG.pop(payload.scenario, None)
    return _build_stream_response(
        scenario=payload.scenario,
        detector=detector,
        threshold=threshold,
    )


@app.get("/api/evaluate", response_model=EvaluationResponse)
def evaluate_models(
    scenario: str = Query(default="edge-spike"),
    threshold: float = Query(default=0.60, ge=0.1, le=0.99),
) -> EvaluationResponse:
    if scenario == "all":
        streams = [generate_scenario_stream(sid) for sid in SCENARIO_SPECS]
        return evaluate_all_detectors(streams, scenario_label="all", threshold=threshold)

    if scenario not in SCENARIO_SPECS:
        raise HTTPException(status_code=404, detail=f"Unknown scenario '{scenario}'.")

    stream = generate_scenario_stream(scenario)  # type: ignore[arg-type]
    return evaluate_all_detectors([stream], scenario_label=scenario, threshold=threshold)


@app.get("/api/sql/presets", response_model=list[SqlPreset])
def get_sql_presets() -> list[SqlPreset]:
    return PRESET_QUERIES


@app.post("/api/sql", response_model=SqlQueryResponse)
def run_sql_query(payload: SqlQueryRequest) -> SqlQueryResponse:
    with _LOCK:
        _ensure_all_seeded()
        store = _get_store()
        try:
            return store.execute_readonly_sql(payload.query)
        except SqlSafetyError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
