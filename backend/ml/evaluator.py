"""Evaluation harness computing Confusion Matrix, Precision/Recall/F1, FPR, and ROC-AUC."""

from __future__ import annotations

import time
from typing import Sequence

from backend.ml.detectors import run_detector
from backend.models import (
    DetectionPoint,
    DetectorEvaluation,
    DetectorType,
    EvaluationResponse,
    TelemetryEvent,
    ThresholdMetricPoint,
)

DETECTOR_LABELS: dict[DetectorType, str] = {
    "isolation_forest": "Isolation Forest",
    "ewma_mad": "EWMA + MAD",
    "cusum": "CUSUM Change-Point",
}

SWEEP_THRESHOLDS: tuple[float, ...] = (
    0.25,
    0.30,
    0.35,
    0.40,
    0.45,
    0.50,
    0.55,
    0.60,
    0.65,
    0.70,
    0.75,
    0.80,
    0.85,
    0.90,
)


def compute_confusion_metrics(
    y_true: Sequence[bool],
    scores: Sequence[float],
    threshold: float,
) -> ThresholdMetricPoint:
    """Compute exact TP, FP, FN, TN, Precision, Recall, F1, FPR, and Accuracy."""
    tp = fp = fn = tn = 0
    for truth, score in zip(y_true, scores):
        pred = score >= threshold
        if truth and pred:
            tp += 1
        elif not truth and pred:
            fp += 1
        elif truth and not pred:
            fn += 1
        else:
            tn += 1

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (
        2.0 * precision * recall / (precision + recall)
        if (precision + recall) > 0
        else 0.0
    )
    fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0
    total = tp + fp + fn + tn
    accuracy = (tp + tn) / total if total > 0 else 0.0

    return ThresholdMetricPoint(
        threshold=round(threshold, 2),
        tp=tp,
        fp=fp,
        fn=fn,
        tn=tn,
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1=round(f1, 4),
        fpr=round(fpr, 4),
        tpr=round(recall, 4),
        accuracy=round(accuracy, 4),
    )


def compute_roc_auc(y_true: Sequence[bool], scores: Sequence[float]) -> float:
    """Compute exact nonparametric ROC-AUC via trapezoidal integration over sorted scores."""
    positives = sum(1 for y in y_true if y)
    negatives = len(y_true) - positives
    if positives == 0 or negatives == 0:
        return 0.5

    paired = sorted(zip(scores, y_true), key=lambda item: item[0], reverse=True)
    tp = 0
    fp = 0
    prev_fpr = 0.0
    prev_tpr = 0.0
    auc = 0.0

    idx = 0
    n = len(paired)
    while idx < n:
        current_score = paired[idx][0]
        while idx < n and paired[idx][0] == current_score:
            if paired[idx][1]:
                tp += 1
            else:
                fp += 1
            idx += 1
        tpr = tp / positives
        fpr = fp / negatives
        auc += 0.5 * (fpr - prev_fpr) * (tpr + prev_tpr)
        prev_fpr = fpr
        prev_tpr = tpr

    return round(max(0.0, min(1.0, auc)), 4)


def evaluate_detector(
    events: list[TelemetryEvent],
    detector: DetectorType,
    threshold: float = 0.62,
    scored_points: list[DetectionPoint] | None = None,
) -> DetectorEvaluation:
    """Evaluate a single detector on labeled telemetry events."""
    t0 = time.perf_counter()
    points = (
        scored_points
        if scored_points is not None
        else run_detector(events, detector=detector, threshold=threshold)
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    y_true = [pt.ground_truth_anomaly for pt in points]
    scores = [pt.anomaly_score for pt in points]

    at_threshold = compute_confusion_metrics(y_true, scores, threshold)
    roc_auc = compute_roc_auc(y_true, scores)
    sweep = [compute_confusion_metrics(y_true, scores, th) for th in SWEEP_THRESHOLDS]

    return DetectorEvaluation(
        detector=detector,
        display_name=DETECTOR_LABELS[detector],
        threshold=round(threshold, 2),
        tp=at_threshold.tp,
        fp=at_threshold.fp,
        fn=at_threshold.fn,
        tn=at_threshold.tn,
        precision=at_threshold.precision,
        recall=at_threshold.recall,
        f1=at_threshold.f1,
        fpr=at_threshold.fpr,
        accuracy=at_threshold.accuracy,
        roc_auc=roc_auc,
        compute_ms=round(elapsed_ms, 2),
        threshold_sweep=sweep,
    )


def evaluate_all_detectors(
    streams: list[list[TelemetryEvent]],
    scenario_label: str,
    threshold: float = 0.62,
) -> EvaluationResponse:
    """Evaluate all 3 detectors across one or more labeled telemetry streams."""
    detectors: tuple[DetectorType, ...] = ("isolation_forest", "ewma_mad", "cusum")
    evaluations: list[DetectorEvaluation] = []
    total_events = sum(len(s) for s in streams)
    positive_events = sum(
        1 for s in streams for ev in s if ev.ground_truth_anomaly
    )

    for det in detectors:
        t0 = time.perf_counter()
        combined_points: list[DetectionPoint] = []
        for stream in streams:
            combined_points.extend(run_detector(stream, detector=det, threshold=threshold))
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        ev_res = evaluate_detector(
            events=[],
            detector=det,
            threshold=threshold,
            scored_points=combined_points,
        )
        ev_res.compute_ms = round(elapsed_ms, 2)
        evaluations.append(ev_res)

    return EvaluationResponse(
        scenario=scenario_label,
        total_events=total_events,
        positive_events=positive_events,
        threshold=round(threshold, 2),
        detectors=evaluations,
    )
