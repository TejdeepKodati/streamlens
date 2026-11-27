"""Pure-Python anomaly detectors: Isolation Forest, EWMA+MAD, and CUSUM.

All algorithms use Python stdlib math/statistics/random only so serverless
deployments remain lightweight and deterministic.
"""

from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass
from typing import Optional

from backend.models import (
    DetectionPoint,
    DetectorType,
    FeatureAttribution,
    IncidentCluster,
    TelemetryEvent,
)

FEATURE_NAMES: tuple[str, ...] = (
    "latency_ms",
    "error_rate",
    "throughput_rps",
    "cpu_pct",
    "db_lock_wait_ms",
    "cache_miss_pct",
)

FEATURE_FLOORS: tuple[float, ...] = (3.0, 0.25, 35.0, 3.0, 1.2, 1.0)
FEATURE_WEIGHTS: tuple[float, ...] = (1.05, 1.10, 0.85, 0.85, 1.05, 1.00)
EULER_MASCHERONI = 0.5772156649015329


def _extract_vector(event: TelemetryEvent) -> list[float]:
    return [
        float(event.latency_ms),
        float(event.error_rate),
        float(event.throughput_rps),
        float(event.cpu_pct),
        float(event.db_lock_wait_ms),
        float(event.cache_miss_pct),
    ]


def _median_and_mad(values: list[float], floor: float) -> tuple[float, float]:
    """Compute robust median and consistency-scaled MAD."""
    if not values:
        return 0.0, floor
    med = statistics.median(values)
    abs_devs = [abs(v - med) for v in values]
    mad = statistics.median(abs_devs)
    sigma = max(1.4826 * mad, floor)
    return med, sigma


def _normalize_contributions(raw_scores: list[float]) -> dict[str, float]:
    total = sum(max(0.0, v) for v in raw_scores)
    if total <= 1e-12:
        even = round(1.0 / len(FEATURE_NAMES), 4)
        return {name: even for name in FEATURE_NAMES}
    normalized = [round(max(0.0, v) / total, 4) for v in raw_scores]
    # Keep exact sum close to 1.0 by adjusting largest bucket
    diff = round(1.0 - sum(normalized), 4)
    max_idx = max(range(len(normalized)), key=lambda idx: normalized[idx])
    normalized[max_idx] = round(max(0.0, normalized[max_idx] + diff), 4)
    return {name: val for name, val in zip(FEATURE_NAMES, normalized)}


def _compute_baseline_stats(
    events: list[TelemetryEvent], warmup_count: Optional[int] = None
) -> tuple[list[float], list[float]]:
    """Compute robust baseline median and MAD scale from initial clean prefix or full set."""
    if not events:
        return [0.0] * len(FEATURE_NAMES), list(FEATURE_FLOORS)
    n = warmup_count if warmup_count is not None else min(len(events), max(12, len(events) // 3))
    subset = events[:n]
    medians: list[float] = []
    sigmas: list[float] = []
    for idx, floor in enumerate(FEATURE_FLOORS):
        col = [_extract_vector(ev)[idx] for ev in subset]
        med, sig = _median_and_mad(col, floor)
        medians.append(med)
        sigmas.append(sig)
    return medians, sigmas


def harmonic_number(n: int) -> float:
    """Compute H(n) = sum_{i=1}^n 1/i exactly for small n and asymptotically for larger n."""
    if n <= 0:
        return 0.0
    if n <= 64:
        return sum(1.0 / i for i in range(1, n + 1))
    return math.log(n) + EULER_MASCHERONI


def average_path_length(n: int) -> float:
    """Average path length c(n) of unsuccessful search in a Binary Search Tree (Liu et al. 2008)."""
    if n <= 1:
        return 0.0
    if n == 2:
        return 1.0
    return 2.0 * harmonic_number(n - 1) - (2.0 * (n - 1) / n)


@dataclass
class _IsoNode:
    """Node inside an Isolation Tree."""

    size: int
    split_feature: Optional[int] = None
    split_value: Optional[float] = None
    left: Optional[_IsoNode] = None
    right: Optional[_IsoNode] = None
    left_size: int = 0
    right_size: int = 0


class IsolationForestDetector:
    """Pure-Python Isolation Forest (iForest) multivariate anomaly detector."""

    def __init__(
        self,
        n_trees: int = 80,
        subsample_size: int = 36,
        seed: int = 42,
    ) -> None:
        self.n_trees = n_trees
        self.subsample_size = subsample_size
        self.seed = seed
        self._trees: list[_IsoNode] = []
        self._psi: int = 0
        self._c_psi: float = 1.0
        self._medians: list[float] = [0.0] * len(FEATURE_NAMES)
        self._sigmas: list[float] = list(FEATURE_FLOORS)

    def _build_tree(
        self,
        rows: list[list[float]],
        depth: int,
        height_limit: int,
        rng: random.Random,
    ) -> _IsoNode:
        n_rows = len(rows)
        if depth >= height_limit or n_rows <= 1:
            return _IsoNode(size=n_rows)

        n_features = len(rows[0])
        candidate_features = list(range(n_features))
        rng.shuffle(candidate_features)

        for feat in candidate_features:
            col_vals = [r[feat] for r in rows]
            lo = min(col_vals)
            hi = max(col_vals)
            if hi - lo <= 1e-9:
                continue
            split_val = rng.uniform(lo, hi)
            left_rows = [r for r in rows if r[feat] < split_val]
            right_rows = [r for r in rows if r[feat] >= split_val]
            if not left_rows or not right_rows:
                continue
            return _IsoNode(
                size=n_rows,
                split_feature=feat,
                split_value=split_val,
                left=self._build_tree(left_rows, depth + 1, height_limit, rng),
                right=self._build_tree(right_rows, depth + 1, height_limit, rng),
                left_size=len(left_rows),
                right_size=len(right_rows),
            )

        return _IsoNode(size=n_rows)

    def fit(self, events: list[TelemetryEvent]) -> None:
        """Fit Isolation Forest ensemble on telemetry feature vectors."""
        if not events:
            self._trees = []
            return

        matrix = [_extract_vector(ev) for ev in events]
        self._medians, self._sigmas = _compute_baseline_stats(events, warmup_count=len(events))

        # Standardize features so random splits operate cleanly across heterogeneous units
        scaled_matrix = [
            [(row[j] - self._medians[j]) / self._sigmas[j] for j in range(len(FEATURE_NAMES))]
            for row in matrix
        ]

        n_samples = len(scaled_matrix)
        self._psi = min(self.subsample_size, n_samples)
        self._c_psi = max(average_path_length(self._psi), 1e-6)
        height_limit = max(1, math.ceil(math.log2(max(2, self._psi))))

        rng = random.Random(self.seed)
        self._trees = []
        for _ in range(self.n_trees):
            if n_samples > self._psi:
                sample = rng.sample(scaled_matrix, self._psi)
            else:
                sample = list(scaled_matrix)
            self._trees.append(self._build_tree(sample, 0, height_limit, rng))

    def _path_and_attribution(
        self, vec_scaled: list[float], node: _IsoNode, depth: int, feat_imp: list[float]
    ) -> float:
        if node.split_feature is None or node.split_value is None or node.left is None or node.right is None:
            return float(depth) + average_path_length(node.size)

        feat = node.split_feature
        if vec_scaled[feat] < node.split_value:
            # Sparser branch isolates anomalous samples earlier
            sparsity_ratio = 1.0 - (node.left_size / max(1, node.size))
            feat_imp[feat] += sparsity_ratio / (depth + 1.0)
            return self._path_and_attribution(vec_scaled, node.left, depth + 1, feat_imp)

        sparsity_ratio = 1.0 - (node.right_size / max(1, node.size))
        feat_imp[feat] += sparsity_ratio / (depth + 1.0)
        return self._path_and_attribution(vec_scaled, node.right, depth + 1, feat_imp)

    def score_events(
        self, events: list[TelemetryEvent], threshold: float = 0.62
    ) -> list[DetectionPoint]:
        """Score telemetry events using s(x, psi) = 2^(-E(h(x)) / c(psi))."""
        if not events:
            return []
        if not self._trees:
            self.fit(events)

        med_lat = self._medians[0]
        sig_lat = self._sigmas[0]
        # Map decision threshold to interpretable latency band envelope
        band_mult = max(2.2, min(6.0, 2.2 + (threshold - 0.35) * 7.2))
        upper_band = round(med_lat + band_mult * sig_lat, 2)
        lower_band = round(max(0.0, med_lat - 2.2 * sig_lat), 2)

        results: list[DetectionPoint] = []
        for ev in events:
            raw_vec = _extract_vector(ev)
            scaled_vec = [
                (raw_vec[j] - self._medians[j]) / self._sigmas[j]
                for j in range(len(FEATURE_NAMES))
            ]

            path_sum = 0.0
            tree_imp = [0.0] * len(FEATURE_NAMES)
            for tree in self._trees:
                path_sum += self._path_and_attribution(scaled_vec, tree, 0, tree_imp)

            mean_path = path_sum / max(1, len(self._trees))
            anomaly_score = 2.0 ** (-mean_path / self._c_psi)
            anomaly_score = max(0.0, min(1.0, anomaly_score))

            # Combine shallow-split attribution with normalized robust deviation
            blended_imp = [
                (tree_imp[j] / max(1, len(self._trees))) * max(0.2, abs(scaled_vec[j]))
                + 0.35 * max(0.0, abs(scaled_vec[j]) - 1.0)
                for j in range(len(FEATURE_NAMES))
            ]

            results.append(
                DetectionPoint(
                    event_id=ev.event_id,
                    timestamp=ev.timestamp,
                    epoch_sec=ev.epoch_sec,
                    service=ev.service,
                    host=ev.host,
                    latency_ms=round(ev.latency_ms, 2),
                    error_rate=round(ev.error_rate, 3),
                    throughput_rps=round(ev.throughput_rps, 1),
                    cpu_pct=round(ev.cpu_pct, 2),
                    db_lock_wait_ms=round(ev.db_lock_wait_ms, 2),
                    cache_miss_pct=round(ev.cache_miss_pct, 2),
                    anomaly_score=round(anomaly_score, 4),
                    raw_statistic=round(mean_path, 4),
                    threshold_upper_ms=upper_band,
                    threshold_lower_ms=lower_band,
                    is_anomaly=anomaly_score >= threshold,
                    ground_truth_anomaly=ev.ground_truth_anomaly,
                    feature_contributions=_normalize_contributions(blended_imp),
                )
            )
        return results


class EWMAMADDetector:
    """Streaming EWMA + Robust Z-Score (Median + MAD) anomaly detector."""

    def __init__(self, alpha: float = 0.28, window_size: int = 36) -> None:
        self.alpha = alpha
        self.window_size = window_size

    def score_events(
        self, events: list[TelemetryEvent], threshold: float = 0.62
    ) -> list[DetectionPoint]:
        if not events:
            return []

        warmup = min(len(events), max(10, min(20, len(events) // 4)))
        init_vecs = [_extract_vector(ev) for ev in events[:warmup]]

        windows: list[list[float]] = [
            [row[j] for row in init_vecs] for j in range(len(FEATURE_NAMES))
        ]
        ewma_state: list[float] = [
            statistics.median(windows[j]) for j in range(len(FEATURE_NAMES))
        ]

        # Convert score threshold back into sigma multiplier for dynamic control band
        clamped_t = max(0.15, min(0.95, threshold))
        sigma_cutoff = max(2.2, min(6.5, 3.65 + math.log(clamped_t / (1.0 - clamped_t)) / 0.92))

        results: list[DetectionPoint] = []
        for idx, ev in enumerate(events):
            vec = _extract_vector(ev)
            feature_z: list[float] = []
            lat_med = 0.0
            lat_sig = FEATURE_FLOORS[0]

            for j, floor in enumerate(FEATURE_FLOORS):
                med, sig = _median_and_mad(windows[j], floor)
                if j == 0:
                    lat_med, lat_sig = med, sig

                ewma_state[j] = self.alpha * vec[j] + (1.0 - self.alpha) * ewma_state[j]
                z_inst = abs(vec[j] - med) / sig
                z_ewma = abs(ewma_state[j] - med) / sig
                z_comb = (0.74 * z_inst + 0.26 * z_ewma) * FEATURE_WEIGHTS[j]
                feature_z.append(z_comb)

                # Update reference window while winsorizing extreme spikes so outages don't poison baseline
                if idx >= warmup:
                    clamped_val = med + max(-2.5 * sig, min(2.5 * sig, vec[j] - med))
                    windows[j].append(clamped_val)
                    if len(windows[j]) > self.window_size:
                        windows[j].pop(0)

            max_z = max(feature_z)
            rms_z = math.sqrt(sum(z * z for z in feature_z) / len(feature_z))
            agg_z = 0.62 * max_z + 0.38 * rms_z

            score = 1.0 / (1.0 + math.exp(-0.92 * (agg_z - 3.65)))
            score = max(0.0, min(1.0, score))

            upper_band = round(lat_med + sigma_cutoff * lat_sig, 2)
            lower_band = round(max(0.0, lat_med - 2.2 * lat_sig), 2)

            results.append(
                DetectionPoint(
                    event_id=ev.event_id,
                    timestamp=ev.timestamp,
                    epoch_sec=ev.epoch_sec,
                    service=ev.service,
                    host=ev.host,
                    latency_ms=round(ev.latency_ms, 2),
                    error_rate=round(ev.error_rate, 3),
                    throughput_rps=round(ev.throughput_rps, 1),
                    cpu_pct=round(ev.cpu_pct, 2),
                    db_lock_wait_ms=round(ev.db_lock_wait_ms, 2),
                    cache_miss_pct=round(ev.cache_miss_pct, 2),
                    anomaly_score=round(score, 4),
                    raw_statistic=round(agg_z, 4),
                    threshold_upper_ms=upper_band,
                    threshold_lower_ms=lower_band,
                    is_anomaly=score >= threshold,
                    ground_truth_anomaly=ev.ground_truth_anomaly,
                    feature_contributions=_normalize_contributions(feature_z),
                )
            )
        return results


class CUSUMDetector:
    """Two-sided standardized tabular CUSUM change-point detector for sustained shifts."""

    def __init__(self, slack_k: float = 1.05, cap_s: float = 9.0) -> None:
        self.slack_k = slack_k
        self.cap_s = cap_s

    def score_events(
        self, events: list[TelemetryEvent], threshold: float = 0.62
    ) -> list[DetectionPoint]:
        if not events:
            return []

        warmup = min(len(events), max(12, len(events) // 3))
        medians, sigmas = _compute_baseline_stats(events, warmup_count=warmup)

        s_pos = [0.0] * len(FEATURE_NAMES)
        s_neg = [0.0] * len(FEATURE_NAMES)

        clamped_t = max(0.15, min(0.95, threshold))
        decision_h = max(1.8, min(9.0, 4.1 + math.log(clamped_t / (1.0 - clamped_t)) / 0.72))
        lat_upper = round(medians[0] + (1.8 + 0.55 * decision_h) * sigmas[0], 2)
        lat_lower = round(max(0.0, medians[0] - 2.2 * sigmas[0]), 2)

        results: list[DetectionPoint] = []
        for ev in events:
            vec = _extract_vector(ev)
            feature_cusum: list[float] = []

            for j in range(len(FEATURE_NAMES)):
                u = (vec[j] - medians[j]) / sigmas[j]
                s_pos[j] = min(self.cap_s, max(0.0, s_pos[j] + u - self.slack_k))
                s_neg[j] = min(self.cap_s, max(0.0, s_neg[j] - u - self.slack_k))

                # Fast recovery decay once observation returns comfortably inside baseline envelope
                if abs(u) < 1.65:
                    s_pos[j] *= 0.12
                    s_neg[j] *= 0.12

                feat_s = max(s_pos[j], s_neg[j]) * FEATURE_WEIGHTS[j]
                feature_cusum.append(feat_s)

            max_s = max(feature_cusum)
            rms_s = math.sqrt(sum(val * val for val in feature_cusum) / len(feature_cusum))
            c_stat = 0.65 * max_s + 0.35 * rms_s

            score = 1.0 / (1.0 + math.exp(-0.72 * (c_stat - 4.1)))
            score = max(0.0, min(1.0, score))

            results.append(
                DetectionPoint(
                    event_id=ev.event_id,
                    timestamp=ev.timestamp,
                    epoch_sec=ev.epoch_sec,
                    service=ev.service,
                    host=ev.host,
                    latency_ms=round(ev.latency_ms, 2),
                    error_rate=round(ev.error_rate, 3),
                    throughput_rps=round(ev.throughput_rps, 1),
                    cpu_pct=round(ev.cpu_pct, 2),
                    db_lock_wait_ms=round(ev.db_lock_wait_ms, 2),
                    cache_miss_pct=round(ev.cache_miss_pct, 2),
                    anomaly_score=round(score, 4),
                    raw_statistic=round(c_stat, 4),
                    threshold_upper_ms=lat_upper,
                    threshold_lower_ms=lat_lower,
                    is_anomaly=score >= threshold,
                    ground_truth_anomaly=ev.ground_truth_anomaly,
                    feature_contributions=_normalize_contributions(feature_cusum),
                )
            )
        return results


def run_detector(
    events: list[TelemetryEvent],
    detector: DetectorType = "isolation_forest",
    threshold: float = 0.62,
) -> list[DetectionPoint]:
    """Dispatch telemetry stream to the chosen anomaly detector."""
    if detector == "isolation_forest":
        model = IsolationForestDetector()
        model.fit(events)
        return model.score_events(events, threshold=threshold)
    if detector == "ewma_mad":
        return EWMAMADDetector().score_events(events, threshold=threshold)
    if detector == "cusum":
        return CUSUMDetector().score_events(events, threshold=threshold)
    raise ValueError(f"Unsupported detector: {detector}")


def _synthesize_diagnosis(
    top_features: list[FeatureAttribution],
    services: list[str],
    peak_latency_ms: float,
    peak_error_rate: float,
) -> str:
    """Produce concise heuristic root-cause diagnosis from feature attributions."""
    if not top_features:
        return "Transient telemetry variance detected across monitored services."
    primary = top_features[0].feature
    svc_label = ", ".join(services[:2])

    if primary == "db_lock_wait_ms" or any(
        f.feature == "db_lock_wait_ms" and f.contribution >= 0.25 for f in top_features[:2]
    ):
        return (
            f"Database lock contention on {svc_label}: row-lock wait amplified "
            f"{top_features[0].ratio_to_baseline:.1f}x above baseline, driving latency to "
            f"{peak_latency_ms:.0f} ms and error rate to {peak_error_rate:.1f}%."
        )
    if primary == "cache_miss_pct" or any(
        f.feature == "cache_miss_pct" and f.contribution >= 0.24 for f in top_features[:2]
    ):
        return (
            f"Origin cache stampede across {svc_label}: cache miss surge forced "
            f"downstream origin saturation ({peak_latency_ms:.0f} ms peak latency, "
            f"{peak_error_rate:.1f}% errors)."
        )
    if primary in ("error_rate", "latency_ms"):
        return (
            f"Upstream edge saturation on {svc_label}: tail latency surged to "
            f"{peak_latency_ms:.0f} ms alongside {peak_error_rate:.1f}% 5xx error bursts."
        )
    if primary == "cpu_pct":
        return (
            f"Compute exhaustion on {svc_label}: CPU utilization spike correlated with "
            f"{peak_latency_ms:.0f} ms request queuing."
        )
    return (
        f"Throughput shift on {svc_label}: traffic anomaly deviated sharply from "
        f"rolling baseline ({peak_latency_ms:.0f} ms peak latency)."
    )


def cluster_incidents(
    points: list[DetectionPoint],
    scenario: str,
    detector: str,
    max_gap: int = 2,
) -> list[IncidentCluster]:
    """Group adjacent flagged anomaly events into root-cause incident clusters."""
    if not points:
        return []

    # Compute baseline medians across non-anomalous points (or full stream fallback)
    normal_points = [p for p in points if not p.is_anomaly] or points
    baseline_medians = {
        "latency_ms": statistics.median(p.latency_ms for p in normal_points),
        "error_rate": statistics.median(p.error_rate for p in normal_points),
        "throughput_rps": statistics.median(p.throughput_rps for p in normal_points),
        "cpu_pct": statistics.median(p.cpu_pct for p in normal_points),
        "db_lock_wait_ms": statistics.median(p.db_lock_wait_ms for p in normal_points),
        "cache_miss_pct": statistics.median(p.cache_miss_pct for p in normal_points),
    }

    groups: list[list[DetectionPoint]] = []
    current_group: list[DetectionPoint] = []
    gap_counter = 0

    for pt in points:
        if pt.is_anomaly:
            current_group.append(pt)
            gap_counter = 0
        elif current_group:
            gap_counter += 1
            if gap_counter > max_gap:
                groups.append(current_group)
                current_group = []
                gap_counter = 0

    if current_group:
        groups.append(current_group)

    clusters: list[IncidentCluster] = []
    for idx, grp in enumerate(groups, start=1):
        services = sorted({p.service for p in grp})
        hosts = sorted({p.host for p in grp})
        peak_lat = max(p.latency_ms for p in grp)
        peak_err = max(p.error_rate for p in grp)
        peak_score = max(p.anomaly_score for p in grp)

        # Aggregate feature attributions across cluster events
        agg_contrib = {name: 0.0 for name in FEATURE_NAMES}
        for p in grp:
            for name in FEATURE_NAMES:
                agg_contrib[name] += p.feature_contributions.get(name, 0.0)

        total_c = sum(agg_contrib.values()) or 1.0
        sorted_feats = sorted(
            FEATURE_NAMES, key=lambda name: agg_contrib[name], reverse=True
        )[:4]

        top_features: list[FeatureAttribution] = []
        for name in sorted_feats:
            base = max(baseline_medians[name], 0.1)
            if name == "throughput_rps":
                # Peak deviation could be drop (lock contention) or surge (spike)
                peak_obs = max(
                    (getattr(p, name) for p in grp),
                    key=lambda v: abs(v - base),
                )
                ratio = max(peak_obs / base, base / max(peak_obs, 0.1))
            else:
                peak_obs = max(getattr(p, name) for p in grp)
                ratio = peak_obs / base

            top_features.append(
                FeatureAttribution(
                    feature=name,
                    contribution=round(agg_contrib[name] / total_c, 3),
                    observed_peak=round(peak_obs, 2),
                    baseline_median=round(baseline_medians[name], 2),
                    ratio_to_baseline=round(ratio, 2),
                )
            )

        severity_raw = (
            45.0 * peak_score
            + 25.0 * min(1.0, len(grp) / 10.0)
            + 20.0 * min(1.0, peak_err / 10.0)
            + 10.0 * min(1.0, peak_lat / 400.0)
        )
        severity_score = round(max(10.0, min(99.5, severity_raw)), 1)
        if severity_score >= 74.0:
            sev_label = "critical"
        elif severity_score >= 52.0:
            sev_label = "high"
        else:
            sev_label = "elevated"

        clusters.append(
            IncidentCluster(
                cluster_id=f"INC-{scenario[:4].upper()}-{idx:02d}",
                scenario=scenario,
                detector=detector,
                start_timestamp=grp[0].timestamp,
                end_timestamp=grp[-1].timestamp,
                event_count=len(grp),
                affected_services=services,
                affected_hosts=hosts,
                peak_latency_ms=round(peak_lat, 2),
                peak_error_rate=round(peak_err, 2),
                    peak_score=round(peak_score, 4),
                severity_score=severity_score,
                severity_label=sev_label,
                diagnosis=_synthesize_diagnosis(top_features, services, peak_lat, peak_err),
                top_features=top_features,
                event_ids=[p.event_id for p in grp],
            )
        )

    return clusters
