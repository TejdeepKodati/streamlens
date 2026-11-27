"""Pydantic data models and schema contracts for StreamLens."""

from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

DetectorType = Literal["isolation_forest", "ewma_mad", "cusum"]
ScenarioId = Literal["edge-spike", "payment-db-lock", "cdn-cache-stampede"]


class TelemetryEvent(BaseModel):
    """Single multivariate telemetry observation."""

    event_id: str
    scenario: str
    timestamp: str
    epoch_sec: int
    service: str
    host: str
    latency_ms: float
    error_rate: float
    throughput_rps: float
    cpu_pct: float
    db_lock_wait_ms: float
    cache_miss_pct: float
    ground_truth_anomaly: bool = False
    incident_tag: Optional[str] = None


class CustomTelemetryInput(BaseModel):
    """Payload shape for ingesting custom telemetry observations."""

    service: str = Field(default="edge-gateway", min_length=1, max_length=64)
    host: str = Field(default="edge-custom-01", min_length=1, max_length=64)
    latency_ms: float = Field(ge=0.0, le=60000.0)
    error_rate: float = Field(ge=0.0, le=100.0)
    throughput_rps: float = Field(default=1100.0, ge=0.0, le=1000000.0)
    cpu_pct: float = Field(default=42.0, ge=0.0, le=100.0)
    db_lock_wait_ms: float = Field(default=3.0, ge=0.0, le=60000.0)
    cache_miss_pct: float = Field(default=5.0, ge=0.0, le=100.0)
    timestamp: Optional[str] = None
    ground_truth_anomaly: bool = False


class DetectionPoint(BaseModel):
    """Telemetry event enriched with anomaly detection scoring and bands."""

    event_id: str
    timestamp: str
    epoch_sec: int
    service: str
    host: str
    latency_ms: float
    error_rate: float
    throughput_rps: float
    cpu_pct: float
    db_lock_wait_ms: float
    cache_miss_pct: float
    anomaly_score: float
    raw_statistic: float
    threshold_upper_ms: float
    threshold_lower_ms: float
    is_anomaly: bool
    ground_truth_anomaly: bool = False
    feature_contributions: dict[str, float]


class FeatureAttribution(BaseModel):
    """Per-feature attribution details inside an incident cluster."""

    feature: str
    contribution: float
    observed_peak: float
    baseline_median: float
    ratio_to_baseline: float


class IncidentCluster(BaseModel):
    """Grouped anomaly burst with heuristic root-cause synthesis."""

    cluster_id: str
    scenario: str
    detector: str
    start_timestamp: str
    end_timestamp: str
    event_count: int
    affected_services: list[str]
    affected_hosts: list[str]
    peak_latency_ms: float
    peak_error_rate: float
    peak_score: float
    severity_score: float
    severity_label: Literal["critical", "high", "elevated"]
    diagnosis: str
    top_features: list[FeatureAttribution]
    event_ids: list[str]


class ScenarioInfo(BaseModel):
    """Metadata describing a benchmark telemetry stream scenario."""

    id: str
    name: str
    description: str
    default_service: str
    recommended_detector: DetectorType
    event_count: int
    baseline_latency_ms: float


class StreamSummary(BaseModel):
    """Aggregate KPI summary for the rendered stream."""

    total_events: int
    anomaly_count: int
    anomaly_rate_pct: float
    p95_latency_ms: float
    mean_error_rate: float
    active_incidents: int
    mean_anomaly_score: float


class StreamResponse(BaseModel):
    """Response payload for /api/stream/{scenario} and /api/ingest."""

    scenario: ScenarioInfo
    detector: DetectorType
    threshold: float
    ingested_count: int = 0
    new_anomalies: int = 0
    summary: StreamSummary
    points: list[DetectionPoint]
    incidents: list[IncidentCluster]


class IngestRequest(BaseModel):
    """Batch ingestion request for synthetic or custom telemetry observations."""

    scenario: ScenarioId = "edge-spike"
    detector: DetectorType = "isolation_forest"
    threshold: float = Field(default=0.62, ge=0.1, le=0.99)
    inject_anomaly: bool = True
    batch_size: int = Field(default=12, ge=1, le=60)
    events: Optional[list[CustomTelemetryInput]] = None


class ResetRequest(BaseModel):
    """Reset scenario store back to initial benchmark seed."""

    scenario: ScenarioId = "edge-spike"


class ThresholdMetricPoint(BaseModel):
    """Evaluation metrics at a single decision threshold."""

    threshold: float
    tp: int
    fp: int
    fn: int
    tn: int
    precision: float
    recall: float
    f1: float
    fpr: float
    tpr: float
    accuracy: float


class DetectorEvaluation(BaseModel):
    """Full evaluation scorecard for a detector across a benchmark stream."""

    detector: DetectorType
    display_name: str
    threshold: float
    tp: int
    fp: int
    fn: int
    tn: int
    precision: float
    recall: float
    f1: float
    fpr: float
    accuracy: float
    roc_auc: float
    compute_ms: float
    threshold_sweep: list[ThresholdMetricPoint]


class EvaluationResponse(BaseModel):
    """Side-by-side benchmark evaluation across all three detectors."""

    scenario: str
    total_events: int
    positive_events: int
    threshold: float
    detectors: list[DetectorEvaluation]


class SqlQueryRequest(BaseModel):
    """Read-only analytical SQL query payload."""

    query: str = Field(min_length=1, max_length=4000)


class SqlPreset(BaseModel):
    """Curated SQL analytical query preset."""

    id: str
    title: str
    description: str
    query: str


class SqlQueryResponse(BaseModel):
    """Result set from executing a validated read-only SELECT query."""

    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    execution_ms: float
    dialect: str
    truncated: bool = False
