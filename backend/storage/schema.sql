-- StreamLens SQLite & PostgreSQL-compatible schema
-- Uses standard ANSI SQL column types and explicit deterministic primary keys.

CREATE TABLE IF NOT EXISTS telemetry_events (
    event_id TEXT PRIMARY KEY,
    scenario TEXT NOT NULL,
    ts TEXT NOT NULL,
    epoch_sec INTEGER NOT NULL,
    service TEXT NOT NULL,
    host TEXT NOT NULL,
    latency_ms DOUBLE PRECISION NOT NULL,
    error_rate DOUBLE PRECISION NOT NULL,
    throughput_rps DOUBLE PRECISION NOT NULL,
    cpu_pct DOUBLE PRECISION NOT NULL,
    db_lock_wait_ms DOUBLE PRECISION NOT NULL,
    cache_miss_pct DOUBLE PRECISION NOT NULL,
    anomaly_score DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    is_anomaly INTEGER NOT NULL DEFAULT 0,
    ground_truth_anomaly INTEGER NOT NULL DEFAULT 0,
    detector_used TEXT NOT NULL DEFAULT 'isolation_forest'
);

CREATE TABLE IF NOT EXISTS minute_rollups (
    rollup_id TEXT PRIMARY KEY,
    scenario TEXT NOT NULL,
    bucket_ts TEXT NOT NULL,
    bucket_epoch INTEGER NOT NULL,
    service TEXT NOT NULL,
    event_count INTEGER NOT NULL,
    anomaly_count INTEGER NOT NULL,
    avg_latency_ms DOUBLE PRECISION NOT NULL,
    p95_latency_ms DOUBLE PRECISION NOT NULL,
    max_latency_ms DOUBLE PRECISION NOT NULL,
    avg_error_rate DOUBLE PRECISION NOT NULL,
    avg_throughput_rps DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS anomaly_incidents (
    incident_id TEXT PRIMARY KEY,
    scenario TEXT NOT NULL,
    detector TEXT NOT NULL,
    start_ts TEXT NOT NULL,
    end_ts TEXT NOT NULL,
    event_count INTEGER NOT NULL,
    severity_score DOUBLE PRECISION NOT NULL,
    severity_label TEXT NOT NULL,
    primary_service TEXT NOT NULL,
    diagnosis TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_telemetry_scenario_epoch
    ON telemetry_events (scenario, epoch_sec);

CREATE INDEX IF NOT EXISTS idx_telemetry_service_anomaly
    ON telemetry_events (service, is_anomaly);

CREATE INDEX IF NOT EXISTS idx_telemetry_host
    ON telemetry_events (host);

CREATE INDEX IF NOT EXISTS idx_rollups_scenario_bucket
    ON minute_rollups (scenario, bucket_epoch);

CREATE INDEX IF NOT EXISTS idx_incidents_scenario_severity
    ON anomaly_incidents (scenario, severity_score);
