import { ArrowRight, Pause, Radio, RotateCcw } from 'lucide-react'
import { EventStreamTable } from './EventStreamTable'
import { TelemetryChart } from './TelemetryChart'
import type { DetectorType, StreamResponse } from '../types/telemetry'

interface LiveStreamViewProps {
  stream: StreamResponse
  detector: DetectorType
  threshold: number
  onDetectorChange: (detector: DetectorType) => void
  onThresholdChange: (threshold: number) => void
  sseActive: boolean
  onToggleSse: () => void
  onResetStream: () => void
  onInspectIncidents: () => void
  statusMessage: string | null
}

export const DETECTOR_DISPLAY: Record<DetectorType, string> = {
  isolation_forest: 'Isolation Forest (iForest)',
  ewma_mad: 'EWMA + Robust Z-Score (MAD)',
  cusum: 'CUSUM Change-Point',
}

export function LiveStreamView({
  stream,
  detector,
  threshold,
  onDetectorChange,
  onThresholdChange,
  sseActive,
  onToggleSse,
  onResetStream,
  onInspectIncidents,
  statusMessage,
}: LiveStreamViewProps) {
  const { summary, scenario, points, incidents } = stream

  return (
    <div>
      <div className="view-header">
        <div>
          <h1 className="view-title">{scenario.name} — Live Telemetry Stream</h1>
          <p className="view-subtitle">{scenario.description}</p>
        </div>
        <div className="mono" style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
          Recommended: <strong style={{ color: 'var(--text-primary)' }}>{DETECTOR_DISPLAY[scenario.recommended_detector]}</strong>
        </div>
      </div>

      {statusMessage && (
        <div className="alert-banner alert-info" role="status">
          <span>{statusMessage}</span>
        </div>
      )}

      <div className="toolbar-strip">
        <div className="toolbar-group">
          <div className="control-field">
            <label htmlFor="live-detector-select" className="control-label">
              Detector
            </label>
            <select
              id="live-detector-select"
              className="select-input"
              value={detector}
              onChange={(e) => onDetectorChange(e.target.value as DetectorType)}
            >
              <option value="isolation_forest">Isolation Forest</option>
              <option value="ewma_mad">EWMA + MAD</option>
              <option value="cusum">CUSUM Change-Point</option>
            </select>
          </div>

          <div className="control-field">
            <label htmlFor="live-threshold-slider" className="control-label">
              Score Threshold
            </label>
            <input
              id="live-threshold-slider"
              type="range"
              min="0.35"
              max="0.88"
              step="0.01"
              value={threshold}
              onChange={(e) => onThresholdChange(Number(e.target.value))}
              className="range-slider"
            />
            <span className="value-pill">{threshold.toFixed(2)}</span>
          </div>
        </div>

        <div className="toolbar-group">
          <button
            type="button"
            className={`btn-secondary ${sseActive ? 'active-live' : ''}`}
            onClick={onToggleSse}
          >
            {sseActive ? (
              <>
                <Pause size={14} strokeWidth={2} aria-hidden="true" />
                <span>Pause SSE</span>
              </>
            ) : (
              <>
                <Radio size={14} strokeWidth={2} aria-hidden="true" />
                <span>Stream SSE</span>
              </>
            )}
          </button>

          <button type="button" className="btn-secondary" onClick={onResetStream}>
            <RotateCcw size={14} strokeWidth={2} aria-hidden="true" />
            <span>Reset Seed</span>
          </button>
        </div>
      </div>

      {/* Segmented Clinical Readout Strip */}
      <div className="readout-strip" aria-label="Stream Summary Metrics">
        <div className="readout-cell">
          <div className="readout-caption">P95 Latency</div>
          <div className="readout-value">{summary.p95_latency_ms.toFixed(1)} ms</div>
          <div className="readout-meta">
            Baseline {scenario.baseline_latency_ms.toFixed(0)} ms
          </div>
        </div>

        <div className="readout-cell">
          <div className="readout-caption">Mean Error Rate</div>
          <div
            className="readout-value"
            style={{
              color: summary.mean_error_rate > 1.5 ? 'var(--status-warn)' : 'var(--text-primary)',
            }}
          >
            {summary.mean_error_rate.toFixed(2)}%
          </div>
          <div className="readout-meta">{summary.total_events} total events</div>
        </div>

        <div className="readout-cell">
          <div className="readout-caption">Flagged Anomalies</div>
          <div
            className="readout-value"
            style={{
              color: summary.anomaly_count > 0 ? 'var(--status-anomaly)' : 'var(--status-normal)',
            }}
          >
            {summary.anomaly_count}
          </div>
          <div className="readout-meta">{summary.anomaly_rate_pct.toFixed(1)}% of stream</div>
        </div>

        <div className="readout-cell">
          <div className="readout-caption">Incident Clusters</div>
          <div
            className="readout-value"
            style={{
              color: summary.active_incidents > 0 ? 'var(--accent-primary)' : 'var(--status-normal)',
            }}
          >
            {summary.active_incidents}
          </div>
          <div className="readout-meta">
            Mean score {summary.mean_anomaly_score.toFixed(3)}
          </div>
        </div>
      </div>

      {/* Full-Width Time Series Chart + 2-Column Analytical Split */}
      <div className="grid-12">
        <section className="panel col-span-12" aria-label="Time-Series Telemetry Chart">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Latency &amp; Error Rate Envelope</h2>
              <span className="panel-subtitle">
                Shaded control band and point-level anomaly flags ({DETECTOR_DISPLAY[detector]})
              </span>
            </div>
            <span className={`status-tag ${summary.anomaly_count > 0 ? 'status-anomaly' : 'status-normal'}`}>
              {summary.anomaly_count > 0 ? `${summary.anomaly_count} FLAGS` : 'NOMINAL'}
            </span>
          </div>
          <TelemetryChart
            points={points}
            threshold={threshold}
            detectorLabel={DETECTOR_DISPLAY[detector]}
          />
        </section>

        <div className="col-span-7">
          <EventStreamTable points={points} />
        </div>

        <section className="panel col-span-5" aria-label="Detected Incident Clusters">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Detected Incident Clusters</h2>
              <span className="panel-subtitle">
                Contiguous anomaly windows grouped for triage
              </span>
            </div>
            <button type="button" className="btn-secondary" onClick={onInspectIncidents}>
              <span>Inspect Root Cause</span>
              <ArrowRight size={14} strokeWidth={2} aria-hidden="true" />
            </button>
          </div>

          {incidents.length === 0 ? (
            <div className="panel-body" style={{ color: 'var(--text-muted)' }}>
              No clustered anomalies detected at threshold {threshold.toFixed(2)}. Lower the threshold or ingest an anomaly batch to test clustering.
            </div>
          ) : (
            <div>
              {incidents.map((inc) => (
                <div
                  key={inc.cluster_id}
                  style={{
                    padding: '12px 16px',
                    borderBottom: '1px solid var(--border-default)',
                  }}
                >
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: '8px',
                      marginBottom: '6px',
                    }}
                  >
                    <span className="mono" style={{ fontWeight: 600, fontSize: '13px' }}>
                      {inc.cluster_id}
                    </span>
                    <span
                      className={`status-tag ${
                        inc.severity_label === 'critical'
                          ? 'status-anomaly'
                          : inc.severity_label === 'high'
                            ? 'status-warn'
                            : 'status-normal'
                      }`}
                    >
                      {inc.severity_label.toUpperCase()} · {inc.severity_score.toFixed(0)}
                    </span>
                  </div>
                  <p style={{ margin: '0 0 6px', fontSize: '13px', color: 'var(--text-primary)' }}>
                    {inc.diagnosis}
                  </p>
                  <div
                    className="mono"
                    style={{
                      display: 'flex',
                      flexWrap: 'wrap',
                      gap: '12px',
                      fontSize: '11px',
                      color: 'var(--text-muted)',
                    }}
                  >
                    <span>
                      {inc.start_timestamp.slice(11, 19)}–{inc.end_timestamp.slice(11, 19)} UTC
                    </span>
                    <span>{inc.event_count} events</span>
                    <span>Peak {inc.peak_latency_ms.toFixed(0)} ms</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  )
}
