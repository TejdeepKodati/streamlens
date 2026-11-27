"""Tests for confusion matrix metrics, ROC-AUC, and multi-detector evaluation."""

from __future__ import annotations

import math

from backend.ml.evaluator import (
    compute_confusion_metrics,
    compute_roc_auc,
    evaluate_all_detectors,
)
from backend.pipeline.scenarios import generate_scenario_stream


def test_confusion_matrix_counts_and_rates() -> None:
    y_true = [True, True, False, False, True, False]
    scores = [0.90, 0.40, 0.75, 0.20, 0.65, 0.10]
    m = compute_confusion_metrics(y_true, scores, threshold=0.60)

    assert m.tp == 2
    assert m.fp == 1
    assert m.fn == 1
    assert m.tn == 2
    assert math.isclose(m.precision, 2 / 3, rel_tol=1e-4)
    assert math.isclose(m.recall, 2 / 3, rel_tol=1e-4)
    assert math.isclose(m.f1, 2 / 3, rel_tol=1e-4)
    assert math.isclose(m.fpr, 1 / 3, rel_tol=1e-4)


def test_confusion_matrix_zero_division_safety() -> None:
    y_true = [False, False, False]
    scores = [0.1, 0.2, 0.3]
    m = compute_confusion_metrics(y_true, scores, threshold=0.8)
    assert m.tp == 0
    assert m.precision == 0.0
    assert m.recall == 0.0
    assert m.f1 == 0.0
    assert m.fpr == 0.0


def test_roc_auc_exact_ranking() -> None:
    y_true = [True, True, False, False]
    perfect_scores = [0.95, 0.85, 0.30, 0.10]
    inverted_scores = [0.10, 0.20, 0.80, 0.90]
    tied_scores = [0.5, 0.5, 0.5, 0.5]

    assert compute_roc_auc(y_true, perfect_scores) == 1.0
    assert compute_roc_auc(y_true, inverted_scores) == 0.0
    assert compute_roc_auc(y_true, tied_scores) == 0.5


def test_evaluate_all_detectors_benchmark_quality() -> None:
    streams = [
        generate_scenario_stream("edge-spike"),
        generate_scenario_stream("payment-db-lock"),
        generate_scenario_stream("cdn-cache-stampede"),
    ]
    result = evaluate_all_detectors(streams, scenario_label="all", threshold=0.60)

    assert result.total_events == 480
    assert result.positive_events > 50
    assert len(result.detectors) == 3

    for scorecard in result.detectors:
        assert scorecard.f1 >= 0.78
        assert scorecard.roc_auc >= 0.95
        assert len(scorecard.threshold_sweep) >= 10
        assert scorecard.tp + scorecard.fp + scorecard.fn + scorecard.tn == result.total_events
