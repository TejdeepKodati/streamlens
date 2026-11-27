import { useMemo, useState } from 'react'
import type { DetectionPoint } from '../types/telemetry'

interface TelemetryChartProps {
  points: DetectionPoint[]
  threshold: number
  detectorLabel: string
}

const W = 980
const H = 310
const PAD = { top: 22, right: 58, bottom: 38, left: 60 }

function formatUtcShort(ts: string): string {
  const idx = ts.indexOf('T')
  if (idx === -1) return ts
  return ts.slice(idx + 1, idx + 9)
}

export function TelemetryChart({ points, threshold, detectorLabel }: TelemetryChartProps) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null)

  const chart = useMemo(() => {
    if (points.length === 0) {
      return null
    }

    const innerW = W - PAD.left - PAD.right
    const innerH = H - PAD.top - PAD.bottom

    const maxLatRaw = Math.max(
      ...points.map((p) => Math.max(p.latency_ms, p.threshold_upper_ms)),
      60,
    )
    const maxLat = Math.ceil((maxLatRaw * 1.12) / 20) * 20

    const maxErrRaw = Math.max(...points.map((p) => p.error_rate), 2.5)
    const maxErr = Math.ceil(maxErrRaw * 1.2)

    const xFor = (i: number) =>
      points.length === 1
        ? PAD.left + innerW / 2
        : PAD.left + (i / (points.length - 1)) * innerW

    const yLat = (ms: number) => PAD.top + innerH - (ms / maxLat) * innerH
    const yErr = (pct: number) => PAD.top + innerH - (pct / maxErr) * innerH

    const latPath = points
      .map((p, i) => `${i === 0 ? 'M' : 'L'}${xFor(i).toFixed(1)},${yLat(p.latency_ms).toFixed(1)}`)
      .join(' ')

    const errPath = points
      .map((p, i) => `${i === 0 ? 'M' : 'L'}${xFor(i).toFixed(1)},${yErr(p.error_rate).toFixed(1)}`)
      .join(' ')

    const upperLinePath = points
      .map(
        (p, i) =>
          `${i === 0 ? 'M' : 'L'}${xFor(i).toFixed(1)},${yLat(p.threshold_upper_ms).toFixed(1)}`,
      )
      .join(' ')

    const bandTopCoords = points.map(
      (p, i) => `${xFor(i).toFixed(1)},${yLat(p.threshold_upper_ms).toFixed(1)}`,
    )
    const bandBottomCoords = [...points]
      .reverse()
      .map((p, revIdx) => {
        const i = points.length - 1 - revIdx
        return `${xFor(i).toFixed(1)},${yLat(p.threshold_lower_ms).toFixed(1)}`
      })
    const bandPolygon = [...bandTopCoords, ...bandBottomCoords].join(' ')

    const yTicks = [0, 0.25, 0.5, 0.75, 1].map((frac) => ({
      latVal: Math.round(maxLat * frac),
      errVal: Number((maxErr * frac).toFixed(1)),
      y: PAD.top + innerH * (1 - frac),
    }))

    const xTickIndices = [0, 0.25, 0.5, 0.75, 1].map((frac) =>
      Math.min(points.length - 1, Math.round(frac * (points.length - 1))),
    )

    return {
      innerW,
      innerH,
      maxLat,
      maxErr,
      xFor,
      yLat,
      yErr,
      latPath,
      errPath,
      upperLinePath,
      bandPolygon,
      yTicks,
      xTickIndices,
    }
  }, [points])

  if (!chart || points.length === 0) {
    return (
      <div className="panel-body" style={{ color: 'var(--text-muted)' }}>
        No telemetry points available for this stream.
      </div>
    )
  }

  const activeIdx =
    hoverIdx !== null && hoverIdx >= 0 && hoverIdx < points.length ? hoverIdx : null
  const activePoint = activeIdx !== null ? points[activeIdx] : null

  return (
    <div style={{ padding: '12px 16px 14px' }}>
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '12px',
          marginBottom: '8px',
          fontSize: '12px',
          color: 'var(--text-muted)',
        }}
      >
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '16px' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
            <span
              style={{ width: 14, height: 2.5, background: '#1D4ED8', display: 'inline-block' }}
            />
            Latency (ms)
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
            <span
              style={{
                width: 14,
                height: 0,
                borderTop: '2px dashed #D97706',
                display: 'inline-block',
              }}
            />
            Error Rate (%)
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
            <span
              style={{
                width: 12,
                height: 10,
                background: 'rgba(13, 148, 136, 0.16)',
                border: '1px dashed #0D9488',
                display: 'inline-block',
              }}
            />
            Normal Control Band ({detectorLabel}, τ={threshold.toFixed(2)})
          </span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
            <span
              style={{
                width: 8,
                height: 8,
                borderRadius: '50%',
                background: '#DC2626',
                display: 'inline-block',
              }}
            />
            Flagged Anomaly
          </span>
        </div>

        {activePoint ? (
          <div
            className="mono"
            style={{
              fontSize: '12px',
              color: 'var(--text-primary)',
              background: 'var(--bg-subtle)',
              border: '1px solid var(--border-default)',
              borderRadius: '4px',
              padding: '3px 8px',
            }}
          >
            {formatUtcShort(activePoint.timestamp)} · {activePoint.service} ·{' '}
            <strong>{activePoint.latency_ms.toFixed(1)}ms</strong> ·{' '}
            {activePoint.error_rate.toFixed(2)}% err · score{' '}
            <strong
              style={{
                color: activePoint.is_anomaly ? 'var(--status-anomaly)' : 'var(--status-normal)',
              }}
            >
              {activePoint.anomaly_score.toFixed(3)}
            </strong>
          </div>
        ) : (
          <span>Hover chart points to inspect telemetry vector &amp; score</span>
        )}
      </div>

      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={`Dual-series latency and error rate telemetry chart for ${detectorLabel}`}
        style={{ width: '100%', height: 'auto', display: 'block', overflow: 'visible' }}
        onMouseLeave={() => setHoverIdx(null)}
      >
        {/* Horizontal gridlines and left/right axis labels */}
        {chart.yTicks.map((tick) => (
          <g key={tick.latVal}>
            <line
              x1={PAD.left}
              y1={tick.y}
              x2={W - PAD.right}
              y2={tick.y}
              stroke="#E2E8F0"
              strokeWidth="1"
            />
            <text
              x={PAD.left - 8}
              y={tick.y + 4}
              textAnchor="end"
              fontSize="11"
              fontFamily="Fira Code, monospace"
              fill="#475569"
            >
              {tick.latVal}
            </text>
            <text
              x={W - PAD.right + 8}
              y={tick.y + 4}
              textAnchor="start"
              fontSize="11"
              fontFamily="Fira Code, monospace"
              fill="#B45309"
            >
              {tick.errVal}%
            </text>
          </g>
        ))}

        {/* Axis Titles */}
        <text
          x={14}
          y={PAD.top + chart.innerH / 2}
          textAnchor="middle"
          fontSize="11"
          fontWeight="600"
          fill="#1D4ED8"
          transform={`rotate(-90 14 ${PAD.top + chart.innerH / 2})`}
        >
          Latency (ms)
        </text>
        <text
          x={W - 10}
          y={PAD.top + chart.innerH / 2}
          textAnchor="middle"
          fontSize="11"
          fontWeight="600"
          fill="#B45309"
          transform={`rotate(90 ${W - 10} ${PAD.top + chart.innerH / 2})`}
        >
          Error Rate (%)
        </text>

        {/* Shaded normal threshold band */}
        <polygon points={chart.bandPolygon} fill="#0D9488" fillOpacity="0.11" />
        <path
          d={chart.upperLinePath}
          fill="none"
          stroke="#0D9488"
          strokeWidth="1.25"
          strokeDasharray="4 4"
        />

        {/* Vertical anomaly marker guides */}
        {points.map((pt, i) =>
          pt.is_anomaly ? (
            <line
              key={`anom-guide-${pt.event_id}`}
              x1={chart.xFor(i)}
              y1={PAD.top}
              x2={chart.xFor(i)}
              y2={PAD.top + chart.innerH}
              stroke="#DC2626"
              strokeOpacity="0.14"
              strokeWidth="2"
            />
          ) : null,
        )}

        {/* Secondary Series: Error Rate % */}
        <path
          d={chart.errPath}
          fill="none"
          stroke="#D97706"
          strokeWidth="1.6"
          strokeDasharray="5 3"
          strokeLinejoin="round"
        />

        {/* Primary Series: Latency ms */}
        <path
          d={chart.latPath}
          fill="none"
          stroke="#1D4ED8"
          strokeWidth="2.1"
          strokeLinejoin="round"
        />

        {/* Flagged Anomaly Dots */}
        {points.map((pt, i) =>
          pt.is_anomaly ? (
            <circle
              key={`anom-dot-${pt.event_id}`}
              cx={chart.xFor(i)}
              cy={chart.yLat(pt.latency_ms)}
              r={activeIdx === i ? 5.5 : 3.8}
              fill="#DC2626"
              stroke="#FFFFFF"
              strokeWidth="1.2"
            />
          ) : null,
        )}

        {/* Active Hover Crosshair */}
        {activeIdx !== null && activePoint && (
          <g>
            <line
              x1={chart.xFor(activeIdx)}
              y1={PAD.top}
              x2={chart.xFor(activeIdx)}
              y2={PAD.top + chart.innerH}
              stroke="#0F172A"
              strokeWidth="1"
              strokeDasharray="2 2"
            />
            <circle
              cx={chart.xFor(activeIdx)}
              cy={chart.yLat(activePoint.latency_ms)}
              r="5"
              fill={activePoint.is_anomaly ? '#DC2626' : '#1D4ED8'}
              stroke="#FFFFFF"
              strokeWidth="1.6"
            />
          </g>
        )}

        {/* X Axis Ticks */}
        <line
          x1={PAD.left}
          y1={PAD.top + chart.innerH}
          x2={W - PAD.right}
          y2={PAD.top + chart.innerH}
          stroke="#CBD5E1"
          strokeWidth="1"
        />
        {chart.xTickIndices.map((idx, k) => (
          <text
            key={`xtick-${k}-${idx}`}
            x={chart.xFor(idx)}
            y={H - 12}
            textAnchor="middle"
            fontSize="11"
            fontFamily="Fira Code, monospace"
            fill="#475569"
          >
            {formatUtcShort(points[idx].timestamp)}
          </text>
        ))}

        {/* Invisible Pointer Hit Rectangles for Smooth Crosshair */}
        {points.map((pt, i) => {
          const stepW = chart.innerW / Math.max(1, points.length - 1)
          return (
            <rect
              key={`hit-${pt.event_id}`}
              x={Math.max(PAD.left, chart.xFor(i) - stepW / 2)}
              y={PAD.top}
              width={Math.max(4, stepW)}
              height={chart.innerH}
              fill="transparent"
              onMouseEnter={() => setHoverIdx(i)}
            />
          )
        })}
      </svg>
    </div>
  )
}
