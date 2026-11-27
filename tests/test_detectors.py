"""Tests for pure-Python Isolation Forest, EWMA+MAD, CUSUM detectors and clustering."""

from __future__ import annotations

import math

from backend.ml.detectors import (
    CUSUMDetector,
    EWMAMADDetector,
    IsolationForestDetector,
    average_path_length,
    cluster_incidents,
    harmonic_number,
    run_detector,
)
from backend.models import TelemetryEvent
from backend.pipeline.scenarios import generate_scenario_stream


def _make_event(idx: int, latency: float, error_rate: float = 0.3, lock: float = 2.0) -> TelemetryEvent:
    return TelemetryEvent(
        event_id=f"t-{idx:03d}",
        scenario="edge-spike",
        timestamp=f"2025-11-27T12:{idx // 2:02d}:{(idx % 2) * 30:02d}Z",
        epoch_sec=1764244800 + idx * 30,
        service="edge-gateway",
        host="edge-lon-01",
        latency_ms=latency,
        error_rate=error_rate,
        throughput_rps=1200.0,
        cpu_pct=38.0,
        db_lock_wait_ms=lock,
        cache_miss_pct=4.5,
        ground_truth_anomaly=latency > 120.0,
    )


def test_isolation_forest_math_constants() -> None:
    assert math.isclose(harmonic_number(1), 1.0, rel_tol=1e-9)
    assert math.isclose(harmonic_number(4), 1.0 + 0.5 + 1.0 / 3.0 + 0.25, rel_tol=1e-9)
    assert average_path_length(1) == 0.0
    assert average_path_length(2) == 1.0
    # c(256) from Liu et al. (2008) is ~10.24
    c_256 = average_path_length(256)
    assert 10.1 < c_256 < 10.4


def test_isolation_forest_separates_anomalies_and_attributions() -> None:
    events = generate_scenario_stream("edge-spike")
    detector = IsolationForestDetector(n_trees=80, subsample_size=36, seed=42)
    detector.fit(events)
    scored = detector.score_events(events, threshold=0.60)

    normal_scores = [p.anomaly_score for p in scored if not p.ground_truth_anomaly]
    anomaly_scores = [p.anomaly_score for p in scored if p.ground_truth_anomaly]

    assert max(normal_scores) < min(anomaly_scores) or (
        sum(anomaly_scores) / len(anomaly_scores) > sum(normal_scores) / len(normal_scores) + 0.14
    )
    for pt in scored:
        assert 0.0 <= pt.anomaly_score <= 1.0
        assert math.isclose(sum(pt.feature_contributions.values()), 1.0, abs_tol=1e-2)


def test_ewma_mad_detects_sudden_latency_spike() -> None:
    events = [_make_event(i, 35.0 + (i % 4)) for i in range(40)]
    events.extend([_make_event(40 + j, 290.0, error_rate=9.5) for j in range(5)])
    events.extend([_make_event(45 + j, 36.0) for j in range(10)])

    scored = EWMAMADDetector().score_events(events, threshold=0.60)
    assert all(not p.is_anomaly for p in scored[:35])
    assert all(p.is_anomaly for p in scored[40:45])
    # Baseline recovers cleanly after spike ends
    assert not scored[-1].is_anomaly


def test_cusum_catches_sustained_mean_shift_and_recovers() -> None:
    events = [_make_event(i, 40.0 + (i % 3), lock=4.0) for i in range(35)]
    # Sustained moderate shift in db_lock_wait_ms + latency
    events.extend([_make_event(35 + j, 155.0, error_rate=3.8, lock=95.0) for j in range(12)])
    events.extend([_make_event(47 + j, 41.0, lock=4.2) for j in range(12)])

    scored = CUSUMDetector().score_events(events, threshold=0.60)
    assert all(not p.is_anomaly for p in scored[:35])
    # CUSUM flags sustained shift across the fault window
    assert sum(1 for p in scored[35:47] if p.is_anomaly) >= 10
    # After 12 normal ticks, CUSUM decays back below threshold
    assert not scored[-1].is_anomaly


def test_incident_clustering_synthesizes_diagnosis() -> None:
    events = generate_scenario_stream("payment-db-lock")
    points = run_detector(events, detector="cusum", threshold=0.60)
    clusters = cluster_incidents(points, scenario="payment-db-lock", detector="cusum")

    major = [c for c in clusters if c.event_count >= 5]
    assert len(major) >= 2
    first = major[0]
    assert first.severity_label in ("critical", "high", "elevated")
    assert len(first.top_features) >= 2
    assert "lock" in first.diagnosis.lower() or "latency" in first.diagnosis.lower()
