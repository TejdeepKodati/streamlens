export type DetectorType = 'isolation_forest' | 'ewma_mad' | 'cusum'
export type ScenarioId = 'edge-spike' | 'payment-db-lock' | 'cdn-cache-stampede'
export type WorkbenchTab = 'live' | 'inspector' | 'sql' | 'evaluate'

export interface ScenarioInfo {
  id: ScenarioId
  name: string
  description: string
  default_service: string
  recommended_detector: DetectorType
  event_count: number
  baseline_latency_ms: number
}

export interface DetectionPoint {
  event_id: string
  timestamp: string
  epoch_sec: number
  service: string
  host: string
  latency_ms: number
  error_rate: number
  throughput_rps: number
  cpu_pct: number
  db_lock_wait_ms: number
  cache_miss_pct: number
  anomaly_score: number
  raw_statistic: number
  threshold_upper_ms: number
  threshold_lower_ms: number
  is_anomaly: boolean
  ground_truth_anomaly: boolean
  feature_contributions: Record<string, number>
}

export interface FeatureAttribution {
  feature: string
  contribution: number
  observed_peak: number
  baseline_median: number
  ratio_to_baseline: number
}

export interface IncidentCluster {
  cluster_id: string
  scenario: string
  detector: string
  start_timestamp: string
  end_timestamp: string
  event_count: number
  affected_services: string[]
  affected_hosts: string[]
  peak_latency_ms: number
  peak_error_rate: number
  peak_score: number
  severity_score: number
  severity_label: 'critical' | 'high' | 'elevated'
  diagnosis: string
  top_features: FeatureAttribution[]
  event_ids: string[]
}

export interface StreamSummary {
  total_events: number
  anomaly_count: number
  anomaly_rate_pct: number
  p95_latency_ms: number
  mean_error_rate: number
  active_incidents: number
  mean_anomaly_score: number
}

export interface StreamResponse {
  scenario: ScenarioInfo
  detector: DetectorType
  threshold: number
  ingested_count: number
  new_anomalies: number
  summary: StreamSummary
  points: DetectionPoint[]
  incidents: IncidentCluster[]
}

export interface ThresholdMetricPoint {
  threshold: number
  tp: number
  fp: number
  fn: number
  tn: number
  precision: number
  recall: number
  f1: number
  fpr: number
  tpr: number
  accuracy: number
}

export interface DetectorEvaluation {
  detector: DetectorType
  display_name: string
  threshold: number
  tp: number
  fp: number
  fn: number
  tn: number
  precision: number
  recall: number
  f1: number
  fpr: number
  accuracy: number
  roc_auc: number
  compute_ms: number
  threshold_sweep: ThresholdMetricPoint[]
}

export interface EvaluationResponse {
  scenario: string
  total_events: number
  positive_events: number
  threshold: number
  detectors: DetectorEvaluation[]
}

export interface SqlPreset {
  id: string
  title: string
  description: string
  query: string
}

export interface SqlQueryResponse {
  columns: string[]
  rows: (string | number | null)[][]
  row_count: number
  execution_ms: number
  dialect: string
  truncated: boolean
}
