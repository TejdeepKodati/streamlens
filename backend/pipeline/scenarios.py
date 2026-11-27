"""Deterministic benchmark telemetry streams and synthetic batch ingestion generators."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Sequence

from backend.models import DetectorType, ScenarioId, ScenarioInfo, TelemetryEvent

BASE_EPOCH = 1764244800  # 2025-11-27T12:00:00Z (clean fixed benchmark epoch)


@dataclass(frozen=True)
class ScenarioSpec:
    id: ScenarioId
    name: str
    description: str
    default_service: str
    recommended_detector: DetectorType
    services: tuple[str, ...]
    hosts: tuple[str, ...]
    baseline_latency_ms: float
    baseline_error_rate: float
    baseline_throughput_rps: float
    baseline_cpu_pct: float
    baseline_db_lock_ms: float
    baseline_cache_miss_pct: float
    seed: int
    length: int = 160


SCENARIO_SPECS: dict[ScenarioId, ScenarioSpec] = {
    "edge-spike": ScenarioSpec(
        id="edge-spike",
        name="Edge Gateway Spike",
        description="Upstream edge proxy traffic surge triggering tail latency spikes and 5xx bursts.",
        default_service="edge-gateway",
        recommended_detector="ewma_mad",
        services=("edge-gateway", "auth-proxy", "api-router"),
        hosts=("edge-lon-01", "edge-lon-02", "edge-fra-03", "auth-edge-02"),
        baseline_latency_ms=36.0,
        baseline_error_rate=0.35,
        baseline_throughput_rps=1240.0,
        baseline_cpu_pct=38.0,
        baseline_db_lock_ms=2.4,
        baseline_cache_miss_pct=5.2,
        seed=101,
        length=160,
    ),
    "payment-db-lock": ScenarioSpec(
        id="payment-db-lock",
        name="Payment DB Lock",
        description="Sustained row-lock contention on ledger primary causing queue buildup and throughput drop.",
        default_service="payment-core",
        recommended_detector="cusum",
        services=("payment-core", "ledger-db", "settlement-worker"),
        hosts=("pg-primary-01", "pay-svc-04", "pay-svc-07", "settle-wrk-02"),
        baseline_latency_ms=62.0,
        baseline_error_rate=0.25,
        baseline_throughput_rps=460.0,
        baseline_cpu_pct=34.0,
        baseline_db_lock_ms=5.8,
        baseline_cache_miss_pct=3.4,
        seed=202,
        length=160,
    ),
    "cdn-cache-stampede": ScenarioSpec(
        id="cdn-cache-stampede",
        name="CDN Cache Stampede",
        description="Synchronized cache TTL expiration causing miss surges and origin shield CPU saturation.",
        default_service="origin-shield",
        recommended_detector="isolation_forest",
        services=("cdn-pop-west", "origin-shield", "media-manifest"),
        hosts=("pop-sjc-09", "pop-sea-04", "shield-usw-01", "shield-usw-02"),
        baseline_latency_ms=24.0,
        baseline_error_rate=0.28,
        baseline_throughput_rps=2380.0,
        baseline_cpu_pct=35.0,
        baseline_db_lock_ms=1.8,
        baseline_cache_miss_pct=4.5,
        seed=303,
        length=160,
    ),
}


def _iso_from_epoch(epoch_sec: int) -> str:
    return datetime.fromtimestamp(epoch_sec, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _build_normal_point(
    spec: ScenarioSpec,
    idx: int,
    epoch_sec: int,
    rng: random.Random,
    prefix: str = "ev",
) -> TelemetryEvent:
    diurnal = math.sin(idx / 14.0)
    service = spec.services[idx % len(spec.services)]
    host = spec.hosts[idx % len(spec.hosts)]

    latency = max(6.0, spec.baseline_latency_ms + diurnal * 3.8 + rng.gauss(0.0, 3.2))
    error_rate = max(0.05, spec.baseline_error_rate + rng.gauss(0.0, 0.11))
    throughput = max(40.0, spec.baseline_throughput_rps + diurnal * 45.0 + rng.gauss(0.0, 28.0))
    cpu = max(8.0, min(92.0, spec.baseline_cpu_pct + diurnal * 3.0 + rng.gauss(0.0, 2.4)))
    db_lock = max(0.5, spec.baseline_db_lock_ms + rng.gauss(0.0, 0.9))
    cache_miss = max(0.5, min(95.0, spec.baseline_cache_miss_pct + rng.gauss(0.0, 0.7)))

    # Natural benign micro-bursts (brief 1-tick cache warm/GC jitter that tests false-positive sensitivity)
    if idx in (22, 86, 142):
        latency *= 1.85
        cpu = min(91.0, cpu + 18.0)
        error_rate += 0.65

    return TelemetryEvent(
        event_id=f"{prefix}-{spec.id[:4]}-{idx:04d}",
        scenario=spec.id,
        timestamp=_iso_from_epoch(epoch_sec),
        epoch_sec=epoch_sec,
        service=service,
        host=host,
        latency_ms=round(latency, 2),
        error_rate=round(error_rate, 3),
        throughput_rps=round(throughput, 1),
        cpu_pct=round(cpu, 2),
        db_lock_wait_ms=round(db_lock, 2),
        cache_miss_pct=round(cache_miss, 2),
        ground_truth_anomaly=False,
        incident_tag=None,
    )


def _apply_fault(
    ev: TelemetryEvent,
    spec: ScenarioSpec,
    severity: float,
    rng: random.Random,
    tag: str,
) -> TelemetryEvent:
    """Inject realistic domain-specific fault physics into a telemetry event."""
    sev = max(0.38, min(1.5, severity))
    if spec.id == "edge-spike":
        ev.service = "edge-gateway" if rng.random() < 0.7 else "auth-proxy"
        ev.host = spec.hosts[0] if rng.random() < 0.65 else spec.hosts[1]
        ev.latency_ms = round(spec.baseline_latency_ms * (5.8 * sev) + rng.uniform(25.0, 85.0), 2)
        ev.error_rate = round(min(28.0, 5.2 * sev + rng.uniform(1.2, 4.4)), 3)
        ev.throughput_rps = round(spec.baseline_throughput_rps * (1.42 * sev) + rng.uniform(60.0, 210.0), 1)
        ev.cpu_pct = round(min(99.0, 79.0 + 14.0 * sev + rng.uniform(-2.0, 4.0)), 2)
        ev.db_lock_wait_ms = round(spec.baseline_db_lock_ms + rng.uniform(3.0, 9.0), 2)
        ev.cache_miss_pct = round(spec.baseline_cache_miss_pct + rng.uniform(4.0, 11.0), 2)
    elif spec.id == "payment-db-lock":
        ev.service = "ledger-db" if rng.random() < 0.6 else "payment-core"
        ev.host = "pg-primary-01" if rng.random() < 0.7 else "pay-svc-04"
        ev.db_lock_wait_ms = round(145.0 * sev + rng.uniform(25.0, 95.0), 2)
        ev.latency_ms = round(spec.baseline_latency_ms * (4.4 * sev) + ev.db_lock_wait_ms * 0.9, 2)
        ev.error_rate = round(min(18.0, 3.6 * sev + rng.uniform(0.9, 3.1)), 3)
        # Lock contention stalls workers, dropping effective throughput!
        ev.throughput_rps = round(max(85.0, spec.baseline_throughput_rps * (0.44 / sev) + rng.uniform(-20.0, 20.0)), 1)
        ev.cpu_pct = round(max(14.0, spec.baseline_cpu_pct * 0.85 + rng.uniform(-3.0, 5.0)), 2)
        ev.cache_miss_pct = round(spec.baseline_cache_miss_pct + rng.uniform(1.0, 4.0), 2)
    else:
        # cdn-cache-stampede
        ev.service = "origin-shield" if rng.random() < 0.65 else "cdn-pop-west"
        ev.host = "shield-usw-01" if rng.random() < 0.65 else "pop-sjc-09"
        ev.cache_miss_pct = round(min(92.0, 46.0 * sev + rng.uniform(8.0, 24.0)), 2)
        ev.cpu_pct = round(min(99.2, 76.0 + 16.0 * sev + rng.uniform(-2.0, 4.0)), 2)
        ev.latency_ms = round(spec.baseline_latency_ms * (6.2 * sev) + rng.uniform(30.0, 70.0), 2)
        ev.error_rate = round(min(22.0, 3.8 * sev + rng.uniform(0.8, 3.6)), 3)
        ev.throughput_rps = round(spec.baseline_throughput_rps * 1.18 + rng.uniform(50.0, 180.0), 1)
        ev.db_lock_wait_ms = round(spec.baseline_db_lock_ms + rng.uniform(2.0, 6.0), 2)

    ev.ground_truth_anomaly = True
    ev.incident_tag = tag
    return ev


def _anomaly_windows(scenario: ScenarioId) -> list[tuple[int, int, float, str]]:
    """Return (start_idx, end_idx_exclusive, severity, tag) fault windows per scenario."""
    if scenario == "edge-spike":
        return [
            (48, 60, 1.12, "edge_burst_primary"),
            (114, 124, 0.92, "auth_proxy_spike"),
        ]
    if scenario == "payment-db-lock":
        return [
            (52, 68, 1.05, "ledger_row_lock"),
            (118, 130, 0.95, "settlement_deadlock"),
        ]
    return [
        (44, 58, 1.08, "ttl_cache_stampede"),
        (110, 122, 0.96, "origin_shield_overload"),
    ]


def generate_scenario_stream(scenario: ScenarioId) -> list[TelemetryEvent]:
    """Generate the canonical labeled benchmark telemetry stream for a scenario."""
    spec = SCENARIO_SPECS[scenario]
    rng = random.Random(spec.seed)
    windows = _anomaly_windows(scenario)

    events: list[TelemetryEvent] = []
    for idx in range(spec.length):
        epoch_sec = BASE_EPOCH + idx * 30
        ev = _build_normal_point(spec, idx, epoch_sec, rng, prefix="bm")
        for start, end, sev, tag in windows:
            if start <= idx < end:
                # Realistic onset ramp at edges of incident window
                dist_edge = min(idx - start, end - 1 - idx)
                ramp = 0.45 if dist_edge == 0 else (0.78 if dist_edge == 1 else 1.0)
                ev = _apply_fault(ev, spec, sev * ramp, rng, tag)
                break
        events.append(ev)
    return events


def generate_batch_events(
    scenario: ScenarioId,
    start_epoch: int,
    start_index: int,
    batch_size: int = 12,
    inject_anomaly: bool = True,
) -> list[TelemetryEvent]:
    """Synthesize an incoming batch of streaming events continuing after existing stream."""
    spec = SCENARIO_SPECS[scenario]
    rng = random.Random(spec.seed + start_index * 17 + (999 if inject_anomaly else 0))
    events: list[TelemetryEvent] = []

    anom_start = max(2, batch_size // 3)
    anom_end = min(batch_size - 1, anom_start + max(3, batch_size // 2))

    for offset in range(batch_size):
        idx = start_index + offset
        epoch_sec = start_epoch + (offset + 1) * 30
        ev = _build_normal_point(spec, idx, epoch_sec, rng, prefix="ing")
        if inject_anomaly and anom_start <= offset < anom_end:
            ev = _apply_fault(ev, spec, severity=1.08, rng=rng, tag="ingested_batch_fault")
        events.append(ev)
    return events


def get_scenario_info(scenario: ScenarioId, current_count: int | None = None) -> ScenarioInfo:
    spec = SCENARIO_SPECS[scenario]
    return ScenarioInfo(
        id=spec.id,
        name=spec.name,
        description=spec.description,
        default_service=spec.default_service,
        recommended_detector=spec.recommended_detector,
        event_count=current_count if current_count is not None else spec.length,
        baseline_latency_ms=spec.baseline_latency_ms,
    )


def list_scenarios(counts: dict[str, int] | None = None) -> list[ScenarioInfo]:
    c = counts or {}
    return [get_scenario_info(sid, c.get(sid)) for sid in SCENARIO_SPECS]
