import { useMemo, useState } from 'react'
import type { DetectionPoint } from '../types/telemetry'

interface EventStreamTableProps {
  points: DetectionPoint[]
}

export function EventStreamTable({ points }: EventStreamTableProps) {
  const [anomaliesOnly, setAnomaliesOnly] = useState(false)

  const rows = useMemo(() => {
    const filtered = anomaliesOnly ? points.filter((p) => p.is_anomaly) : points
    return [...filtered].reverse().slice(0, 40)
  }, [points, anomaliesOnly])

  return (
    <section className="panel" aria-label="Recent Telemetry Events">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Recent Event Stream</h2>
          <span className="panel-subtitle">
            Showing latest {rows.length} of {points.length} scored observations
          </span>
        </div>
        <div style={{ display: 'flex', gap: '6px' }}>
          <button
            type="button"
            className="btn-secondary"
            aria-pressed={!anomaliesOnly}
            onClick={() => setAnomaliesOnly(false)}
            style={
              !anomaliesOnly
                ? { borderColor: 'var(--accent-primary)', color: 'var(--accent-primary)' }
                : undefined
            }
          >
            All Events
          </button>
          <button
            type="button"
            className="btn-secondary"
            aria-pressed={anomaliesOnly}
            onClick={() => setAnomaliesOnly(true)}
            style={
              anomaliesOnly
                ? { borderColor: 'var(--status-anomaly)', color: 'var(--status-anomaly)' }
                : undefined
            }
          >
            Anomalies Only
          </button>
        </div>
      </div>

      <div className="table-scroll" style={{ maxHeight: '360px', overflowY: 'auto' }}>
        <table className="data-table">
          <thead>
            <tr>
              <th>Timestamp (UTC)</th>
              <th>Service / Host</th>
              <th className="num-right">Latency</th>
              <th className="num-right">Error %</th>
              <th className="num-right">Score</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr>
                <td colSpan={6} style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 20 }}>
                  No matching anomaly events at current threshold.
                </td>
              </tr>
            ) : (
              rows.map((pt) => (
                <tr key={pt.event_id} className={pt.is_anomaly ? 'row-anomaly' : undefined}>
                  <td className="mono">{pt.timestamp.slice(11, 19)}</td>
                  <td>
                    <div style={{ fontWeight: 500 }}>{pt.service}</div>
                    <div className="mono" style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
                      {pt.host}
                    </div>
                  </td>
                  <td className="num-right">{pt.latency_ms.toFixed(1)} ms</td>
                  <td className="num-right">{pt.error_rate.toFixed(2)}%</td>
                  <td className="num-right">{pt.anomaly_score.toFixed(3)}</td>
                  <td>
                    <span className={`status-tag ${pt.is_anomaly ? 'status-anomaly' : 'status-normal'}`}>
                      {pt.is_anomaly ? 'ANOMALY' : 'NORMAL'}
                    </span>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </section>
  )
}
