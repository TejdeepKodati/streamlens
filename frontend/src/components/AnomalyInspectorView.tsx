import { useEffect, useMemo, useState } from 'react'
import { DETECTOR_DISPLAY } from './LiveStreamView'
import type { DetectorType, IncidentCluster, StreamResponse } from '../types/telemetry'

interface AnomalyInspectorViewProps {
  stream: StreamResponse
  detector: DetectorType
  threshold: number
  onDetectorChange: (detector: DetectorType) => void
  onThresholdChange: (threshold: number) => void
}

const FEATURE_LABELS: Record<string, string> = {
  latency_ms: 'Latency (ms)',
  error_rate: 'Error Rate (%)',
  throughput_rps: 'Throughput (req/s)',
  cpu_pct: 'CPU Utilization (%)',
  db_lock_wait_ms: 'DB Lock Wait (ms)',
  cache_miss_pct: 'Cache Miss (%)',
}

function sensitivityDescription(threshold: number): { label: string; tone: string } {
  if (threshold <= 0.50) {
    return { label: 'High Sensitivity (Higher Recall)', tone: 'status-warn' }
  }
  if (threshold <= 0.68) {
    return { label: 'Balanced Operating Point', tone: 'status-normal' }
  }
  return { label: 'Conservative (Low False Positives)', tone: 'status-normal' }
}

export function AnomalyInspectorView({
  stream,
  detector,
  threshold,
  onDetectorChange,
  onThresholdChange,
}: AnomalyInspectorViewProps) {
  const { incidents, points, summary } = stream
  const [selectedId, setSelectedId] = useState<string | null>(incidents[0]?.cluster_id ?? null)

  useEffect(() => {
    if (!incidents.some((c) => c.cluster_id === selectedId)) {
      setSelectedId(incidents[0]?.cluster_id ?? null)
    }
  }, [incidents, selectedId])

  const activeCluster: IncidentCluster | null = useMemo(
    () => incidents.find((c) => c.cluster_id === selectedId) ?? incidents[0] ?? null,
    [incidents, selectedId],
  )

  const clusterPoints = useMemo(() => {
    if (!activeCluster) return []
    const idSet = new Set(activeCluster.event_ids)
    return points.filter((p) => idSet.has(p.event_id))
  }, [activeCluster, points])

  const sens = sensitivityDescription(threshold)

  return (
    <div>
      <div className="view-header">
        <div>
          <h1 className="view-title">Anomaly Inspector — Root-Cause Triage</h1>
          <p className="view-subtitle">
            Clustered incident windows with per-feature attribution and false-positive sensitivity tuning.
          </p>
        </div>
        <span className={`status-tag ${sens.tone}`}>{sens.label}</span>
      </div>

      <div className="toolbar-strip">
        <div className="toolbar-group">
          <div className="control-field">
            <label htmlFor="inspector-detector" className="control-label">
              Active Detector
            </label>
            <select
              id="inspector-detector"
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
            <label htmlFor="fp-sensitivity-slider" className="control-label">
              False-Positive Sensitivity (Threshold τ)
            </label>
            <input
              id="fp-sensitivity-slider"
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

        <div className="mono" style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
          {incidents.length} clusters · {summary.anomaly_count} flagged points ({summary.anomaly_rate_pct.toFixed(1)}%)
        </div>
      </div>

      {incidents.length === 0 ? (
        <section className="panel">
          <div className="panel-body" style={{ color: 'var(--text-muted)' }}>
            No anomaly clusters found under {DETECTOR_DISPLAY[detector]} at threshold {threshold.toFixed(2)}. Adjust the false-positive sensitivity slider left to surface milder deviations.
          </div>
        </section>
      ) : (
        <div className="grid-12">
          {/* Left 5 Columns: Clustered Timeline */}
          <section className="panel col-span-5" aria-label="Clustered Incident Timeline">
            <div className="panel-header">
              <div>
                <h2 className="panel-title">Incident Timeline ({incidents.length})</h2>
                <span className="panel-subtitle">Select cluster to inspect feature drivers</span>
              </div>
            </div>

            <div>
              {incidents.map((cluster) => {
                const isSelected = activeCluster?.cluster_id === cluster.cluster_id
                return (
                  <button
                    key={cluster.cluster_id}
                    type="button"
                    className={`incident-item ${isSelected ? 'selected' : ''}`}
                    onClick={() => setSelectedId(cluster.cluster_id)}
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
                      <span className="mono" style={{ fontWeight: 600, fontSize: '13px', color: 'var(--text-primary)' }}>
                        {cluster.cluster_id}
                      </span>
                      <span
                        className={`status-tag ${
                          cluster.severity_label === 'critical'
                            ? 'status-anomaly'
                            : cluster.severity_label === 'high'
                              ? 'status-warn'
                              : 'status-normal'
                        }`}
                      >
                        {cluster.severity_label.toUpperCase()} ({cluster.severity_score.toFixed(0)})
                      </span>
                    </div>

                    <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginBottom: '4px' }}>
                      Services: <strong style={{ color: 'var(--text-primary)' }}>{cluster.affected_services.join(', ')}</strong>
                    </div>

                    <div
                      className="mono"
                      style={{
                        display: 'flex',
                        flexWrap: 'wrap',
                        gap: '10px',
                        fontSize: '11px',
                        color: 'var(--text-muted)',
                      }}
                    >
                      <span>
                        {cluster.start_timestamp.slice(11, 19)} → {cluster.end_timestamp.slice(11, 19)}
                      </span>
                      <span>{cluster.event_count} events</span>
                      <span>Peak {cluster.peak_latency_ms.toFixed(0)} ms</span>
                    </div>
                  </button>
                )
              })}
            </div>
          </section>

          {/* Right 7 Columns: Root Cause & Feature Attribution */}
          {activeCluster && (
            <div className="col-span-7" style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
              <section className="panel" aria-label="Root-Cause Diagnosis and Feature Attribution">
                <div className="panel-header">
                  <div>
                    <h2 className="panel-title">
                      {activeCluster.cluster_id} · Root-Cause Attribution
                    </h2>
                    <span className="panel-subtitle">
                      Hosts: {activeCluster.affected_hosts.join(', ')}
                    </span>
                  </div>
                  <span className="mono" style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
                    Peak score <strong style={{ color: 'var(--status-anomaly)' }}>{activeCluster.peak_score.toFixed(4)}</strong>
                  </span>
                </div>

                <div className="panel-body">
                  <div
                    style={{
                      background: 'var(--bg-subtle)',
                      border: '1px solid var(--border-default)',
                      borderRadius: '5px',
                      padding: '11px 13px',
                      marginBottom: '16px',
                    }}
                  >
                    <div
                      style={{
                        fontSize: '11px',
                        fontWeight: 600,
                        color: 'var(--text-muted)',
                        marginBottom: '4px',
                      }}
                    >
                      Heuristic Root-Cause Synthesis
                    </div>
                    <p style={{ margin: 0, fontSize: '14px', color: 'var(--text-primary)' }}>
                      {activeCluster.diagnosis}
                    </p>
                  </div>

                  <h3 style={{ margin: '0 0 10px', fontSize: '13px', fontWeight: 600 }}>
                    Feature Contribution Breakdown
                  </h3>

                  <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
                    {activeCluster.top_features.map((feat) => {
                      const pct = Math.round(feat.contribution * 100)
                      return (
                        <div key={feat.feature}>
                          <div
                            style={{
                              display: 'flex',
                              justifyContent: 'space-between',
                              alignItems: 'baseline',
                              fontSize: '12px',
                              marginBottom: '4px',
                            }}
                          >
                            <span style={{ fontWeight: 500 }}>
                              {FEATURE_LABELS[feat.feature] ?? feat.feature}
                            </span>
                            <span className="mono" style={{ color: 'var(--text-muted)' }}>
                              Peak <strong style={{ color: 'var(--text-primary)' }}>{feat.observed_peak}</strong> vs base{' '}
                              {feat.baseline_median} ({feat.ratio_to_baseline.toFixed(1)}x) ·{' '}
                              <strong style={{ color: 'var(--accent-primary)' }}>{pct}%</strong>
                            </span>
                          </div>
                          <div
                            style={{
                              width: '100%',
                              height: '8px',
                              backgroundColor: 'var(--bg-subtle)',
                              borderRadius: '4px',
                              overflow: 'hidden',
                            }}
                          >
                            <div
                              style={{
                                width: `${Math.max(4, pct)}%`,
                                height: '100%',
                                backgroundColor:
                                  pct >= 35 ? 'var(--status-anomaly)' : 'var(--accent-primary)',
                              }}
                            />
                          </div>
                        </div>
                      )
                    })}
                  </div>
                </div>
              </section>

              <section className="panel" aria-label="Cluster Event Telemetry Details">
                <div className="panel-header">
                  <h2 className="panel-title">Cluster Events ({clusterPoints.length})</h2>
                  <span className="panel-subtitle">Exact multivariate measurements</span>
                </div>
                <div className="table-scroll" style={{ maxHeight: '260px', overflowY: 'auto' }}>
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Time (UTC)</th>
                        <th>Service</th>
                        <th className="num-right">Latency</th>
                        <th className="num-right">Err %</th>
                        <th className="num-right">DB Lock</th>
                        <th className="num-right">Cache Miss</th>
                        <th className="num-right">Score</th>
                      </tr>
                    </thead>
                    <tbody>
                      {clusterPoints.map((pt) => (
                        <tr key={pt.event_id}>
                          <td className="mono">{pt.timestamp.slice(11, 19)}</td>
                          <td>{pt.service}</td>
                          <td className="num-right">{pt.latency_ms.toFixed(1)} ms</td>
                          <td className="num-right">{pt.error_rate.toFixed(2)}%</td>
                          <td className="num-right">{pt.db_lock_wait_ms.toFixed(1)} ms</td>
                          <td className="num-right">{pt.cache_miss_pct.toFixed(1)}%</td>
                          <td className="num-right" style={{ color: 'var(--status-anomaly)', fontWeight: 600 }}>
                            {pt.anomaly_score.toFixed(3)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
