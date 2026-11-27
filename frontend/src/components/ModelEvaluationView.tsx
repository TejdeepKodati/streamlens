import { useEffect, useMemo, useState } from 'react'
import { fetchEvaluation } from '../api/client'
import type { DetectorEvaluation, DetectorType, EvaluationResponse, ScenarioId } from '../types/telemetry'

interface ModelEvaluationViewProps {
  selectedScenario: ScenarioId
}

const CURVE_W = 620
const CURVE_H = 260
const CURVE_PAD = { top: 18, right: 24, bottom: 36, left: 48 }

export function ModelEvaluationView({ selectedScenario }: ModelEvaluationViewProps) {
  const [scope, setScope] = useState<string>('all')
  const [threshold, setThreshold] = useState<number>(0.6)
  const [activeDetector, setActiveDetector] = useState<DetectorType>('isolation_forest')
  const [evalData, setEvalData] = useState<EvaluationResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    setLoading(true)
    setError(null)
    fetchEvaluation(scope, threshold)
      .then((res) => {
        if (active) {
          setEvalData(res)
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : 'Failed to evaluate detectors')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [scope, threshold])

  const inspectedModel: DetectorEvaluation | null = useMemo(() => {
    if (!evalData) return null
    return (
      evalData.detectors.find((d) => d.detector === activeDetector) ??
      evalData.detectors[0] ??
      null
    )
  }, [evalData, activeDetector])

  const bestF1 = useMemo(() => {
    if (!evalData) return 0
    return Math.max(...evalData.detectors.map((d) => d.f1))
  }, [evalData])

  const bestAuc = useMemo(() => {
    if (!evalData) return 0
    return Math.max(...evalData.detectors.map((d) => d.roc_auc))
  }, [evalData])

  const curveGeometry = useMemo(() => {
    if (!inspectedModel || inspectedModel.threshold_sweep.length === 0) return null
    const sweep = inspectedModel.threshold_sweep
    const innerW = CURVE_W - CURVE_PAD.left - CURVE_PAD.right
    const innerH = CURVE_H - CURVE_PAD.top - CURVE_PAD.bottom
    const minT = sweep[0].threshold
    const maxT = sweep[sweep.length - 1].threshold
    const spanT = Math.max(0.01, maxT - minT)

    const xForT = (t: number) => CURVE_PAD.left + ((t - minT) / spanT) * innerW
    const yForMetric = (v: number) => CURVE_PAD.top + innerH - Math.max(0, Math.min(1, v)) * innerH

    const buildPath = (getter: (p: (typeof sweep)[number]) => number) =>
      sweep
        .map(
          (pt, idx) =>
            `${idx === 0 ? 'M' : 'L'}${xForT(pt.threshold).toFixed(1)},${yForMetric(getter(pt)).toFixed(1)}`,
        )
        .join(' ')

    return {
      sweep,
      innerW,
      innerH,
      xForT,
      yForMetric,
      precisionPath: buildPath((p) => p.precision),
      recallPath: buildPath((p) => p.recall),
      f1Path: buildPath((p) => p.f1),
    }
  }, [inspectedModel])

  return (
    <div>
      <div className="view-header">
        <div>
          <h1 className="view-title">Model Evaluation — Precision / Recall &amp; ROC-AUC</h1>
          <p className="view-subtitle">
            Labeled benchmark evaluation comparing Isolation Forest, EWMA+MAD, and CUSUM across telemetry scenarios.
          </p>
        </div>
        {evalData && (
          <div className="mono" style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
            Dataset: <strong>{evalData.total_events}</strong> events ({evalData.positive_events} labeled anomalies)
          </div>
        )}
      </div>

      <div className="toolbar-strip">
        <div className="toolbar-group">
          <div className="control-field">
            <label htmlFor="eval-scope-select" className="control-label">
              Benchmark Scope
            </label>
            <select
              id="eval-scope-select"
              className="select-input"
              value={scope}
              onChange={(e) => setScope(e.target.value)}
            >
              <option value="all">All 3 Scenarios Combined (480 pts)</option>
              <option value={selectedScenario}>Active Stream ({selectedScenario})</option>
              <option value="edge-spike">Edge Gateway Spike</option>
              <option value="payment-db-lock">Payment DB Lock</option>
              <option value="cdn-cache-stampede">CDN Cache Stampede</option>
            </select>
          </div>

          <div className="control-field">
            <label htmlFor="eval-model-select" className="control-label">
              Inspect Matrix &amp; Curve
            </label>
            <select
              id="eval-model-select"
              className="select-input"
              value={activeDetector}
              onChange={(e) => setActiveDetector(e.target.value as DetectorType)}
            >
              <option value="isolation_forest">Isolation Forest</option>
              <option value="ewma_mad">EWMA + MAD</option>
              <option value="cusum">CUSUM Change-Point</option>
            </select>
          </div>
        </div>

        <div className="control-field">
          <label htmlFor="eval-threshold-slider" className="control-label">
            Decision Threshold (τ)
          </label>
          <input
            id="eval-threshold-slider"
            type="range"
            min="0.25"
            max="0.90"
            step="0.05"
            value={threshold}
            onChange={(e) => setThreshold(Number(e.target.value))}
            className="range-slider"
          />
          <span className="value-pill">{threshold.toFixed(2)}</span>
        </div>
      </div>

      {error && (
        <div className="alert-banner alert-error" role="alert">
          <span>{error}</span>
        </div>
      )}

      <div className="grid-12">
        {/* Side-by-side comparison table */}
        <section className="panel col-span-12" aria-label="Detector Benchmark Comparison Table">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Detector Comparison Scorecard (τ = {threshold.toFixed(2)})</h2>
              <span className="panel-subtitle">
                Click any row to focus its Confusion Matrix and Precision/Recall sweep below
              </span>
            </div>
            {loading && <span className="panel-subtitle">Recomputing...</span>}
          </div>

          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Algorithm</th>
                  <th className="num-right">Precision</th>
                  <th className="num-right">Recall</th>
                  <th className="num-right">F1-Score</th>
                  <th className="num-right">FPR</th>
                  <th className="num-right">ROC-AUC</th>
                  <th className="num-right">TP / FP / FN / TN</th>
                  <th className="num-right">Runtime</th>
                </tr>
              </thead>
              <tbody>
                {evalData?.detectors.map((det) => {
                  const selected = det.detector === activeDetector
                  return (
                    <tr
                      key={det.detector}
                      onClick={() => setActiveDetector(det.detector)}
                      style={{
                        cursor: 'pointer',
                        backgroundColor: selected ? 'var(--accent-soft)' : undefined,
                      }}
                    >
                      <td style={{ fontWeight: 600 }}>
                        <span style={{ color: selected ? 'var(--accent-primary)' : 'var(--text-primary)' }}>
                          {det.display_name}
                        </span>
                      </td>
                      <td className="num-right">{(det.precision * 100).toFixed(1)}%</td>
                      <td className="num-right">{(det.recall * 100).toFixed(1)}%</td>
                      <td className="num-right">
                        <strong
                          style={{
                            color: det.f1 === bestF1 ? 'var(--status-normal)' : 'var(--text-primary)',
                          }}
                        >
                          {det.f1.toFixed(3)}
                        </strong>
                      </td>
                      <td className="num-right">{(det.fpr * 100).toFixed(2)}%</td>
                      <td className="num-right">
                        <strong
                          style={{
                            color: det.roc_auc === bestAuc ? 'var(--status-normal)' : 'var(--text-primary)',
                          }}
                        >
                          {det.roc_auc.toFixed(4)}
                        </strong>
                      </td>
                      <td className="num-right">
                        {det.tp} / {det.fp} / {det.fn} / {det.tn}
                      </td>
                      <td className="num-right">{det.compute_ms.toFixed(1)} ms</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </section>

        {/* Left 5 cols: Interactive Confusion Matrix */}
        {inspectedModel && (
          <section className="panel col-span-5" aria-label="Interactive Confusion Matrix">
            <div className="panel-header">
              <div>
                <h2 className="panel-title">Confusion Matrix · {inspectedModel.display_name}</h2>
                <span className="panel-subtitle">
                  Operating threshold τ = {inspectedModel.threshold.toFixed(2)} · Accuracy{' '}
                  {(inspectedModel.accuracy * 100).toFixed(1)}%
                </span>
              </div>
            </div>

            <div className="panel-body">
              <div className="confusion-grid">
                <div className="cm-corner">Actual \ Pred</div>
                <div className="cm-axis-head">Pred Anomaly</div>
                <div className="cm-axis-head">Pred Normal</div>

                <div className="cm-axis-row">Actual Anomaly</div>
                <div className="cm-cell cm-tp">
                  <div style={{ fontSize: '11px', fontWeight: 600, color: 'var(--status-normal)' }}>
                    TRUE POSITIVE
                  </div>
                  <div className="readout-value" style={{ color: 'var(--status-normal)', margin: '4px 0' }}>
                    {inspectedModel.tp}
                  </div>
                  <div className="mono" style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
                    Recall {(inspectedModel.recall * 100).toFixed(1)}%
                  </div>
                </div>

                <div className="cm-cell cm-fn">
                  <div style={{ fontSize: '11px', fontWeight: 600, color: 'var(--status-anomaly)' }}>
                    FALSE NEGATIVE
                  </div>
                  <div className="readout-value" style={{ color: 'var(--status-anomaly)', margin: '4px 0' }}>
                    {inspectedModel.fn}
                  </div>
                  <div className="mono" style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
                    Missed faults
                  </div>
                </div>

                <div className="cm-axis-row">Actual Normal</div>
                <div className="cm-cell cm-fp">
                  <div style={{ fontSize: '11px', fontWeight: 600, color: 'var(--status-warn)' }}>
                    FALSE POSITIVE
                  </div>
                  <div className="readout-value" style={{ color: 'var(--status-warn)', margin: '4px 0' }}>
                    {inspectedModel.fp}
                  </div>
                  <div className="mono" style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
                    FPR {(inspectedModel.fpr * 100).toFixed(2)}%
                  </div>
                </div>

                <div className="cm-cell cm-tn">
                  <div style={{ fontSize: '11px', fontWeight: 600, color: 'var(--text-muted)' }}>
                    TRUE NEGATIVE
                  </div>
                  <div className="readout-value" style={{ margin: '4px 0' }}>
                    {inspectedModel.tn}
                  </div>
                  <div className="mono" style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
                    Clean baseline
                  </div>
                </div>
              </div>
            </div>
          </section>
        )}

        {/* Right 7 cols: Precision / Recall / F1 Threshold Curve */}
        {inspectedModel && curveGeometry && (
          <section className="panel col-span-7" aria-label="Precision and Recall Threshold Curve">
            <div className="panel-header">
              <div>
                <h2 className="panel-title">Precision / Recall Threshold Sweep</h2>
                <span className="panel-subtitle">
                  Click any node to update operating threshold (ROC-AUC {inspectedModel.roc_auc.toFixed(4)})
                </span>
              </div>
              <div style={{ display: 'flex', gap: '12px', fontSize: '12px', color: 'var(--text-muted)' }}>
                <span style={{ color: '#1D4ED8', fontWeight: 600 }}>Precision</span>
                <span style={{ color: '#0D9488', fontWeight: 600 }}>Recall</span>
                <span style={{ color: '#D97706', fontWeight: 600 }}>F1-Score</span>
              </div>
            </div>

            <div className="panel-body">
              <svg
                viewBox={`0 0 ${CURVE_W} ${CURVE_H}`}
                role="img"
                aria-label="Precision, Recall, and F1 curve across score thresholds"
                style={{ width: '100%', height: 'auto', display: 'block' }}
              >
                {[0, 0.25, 0.5, 0.75, 1].map((tick) => {
                  const y = curveGeometry.yForMetric(tick)
                  return (
                    <g key={tick}>
                      <line
                        x1={CURVE_PAD.left}
                        y1={y}
                        x2={CURVE_W - CURVE_PAD.right}
                        y2={y}
                        stroke="#E2E8F0"
                        strokeWidth="1"
                      />
                      <text
                        x={CURVE_PAD.left - 8}
                        y={y + 4}
                        textAnchor="end"
                        fontSize="11"
                        fontFamily="Fira Code, monospace"
                        fill="#475569"
                      >
                        {tick.toFixed(2)}
                      </text>
                    </g>
                  )
                })}

                {/* Active Threshold Vertical Guide */}
                <line
                  x1={curveGeometry.xForT(threshold)}
                  y1={CURVE_PAD.top}
                  x2={curveGeometry.xForT(threshold)}
                  y2={CURVE_PAD.top + curveGeometry.innerH}
                  stroke="#0F172A"
                  strokeWidth="1.25"
                  strokeDasharray="3 3"
                />

                <path d={curveGeometry.precisionPath} fill="none" stroke="#1D4ED8" strokeWidth="2.1" />
                <path d={curveGeometry.recallPath} fill="none" stroke="#0D9488" strokeWidth="2.1" />
                <path
                  d={curveGeometry.f1Path}
                  fill="none"
                  stroke="#D97706"
                  strokeWidth="1.8"
                  strokeDasharray="4 3"
                />

                {curveGeometry.sweep.map((pt) => {
                  const x = curveGeometry.xForT(pt.threshold)
                  const isCurrent = Math.abs(pt.threshold - threshold) < 0.026
                  return (
                    <g
                      key={pt.threshold}
                      style={{ cursor: 'pointer' }}
                      onClick={() => setThreshold(pt.threshold)}
                    >
                      <circle
                        cx={x}
                        cy={curveGeometry.yForMetric(pt.precision)}
                        r={isCurrent ? 5 : 3.2}
                        fill="#1D4ED8"
                        stroke="#FFFFFF"
                        strokeWidth="1.2"
                      />
                      <circle
                        cx={x}
                        cy={curveGeometry.yForMetric(pt.recall)}
                        r={isCurrent ? 5 : 3.2}
                        fill="#0D9488"
                        stroke="#FFFFFF"
                        strokeWidth="1.2"
                      />
                      <circle
                        cx={x}
                        cy={curveGeometry.yForMetric(pt.f1)}
                        r={isCurrent ? 4.5 : 2.8}
                        fill="#D97706"
                        stroke="#FFFFFF"
                        strokeWidth="1.1"
                      />
                      <text
                        x={x}
                        y={CURVE_H - 12}
                        textAnchor="middle"
                        fontSize="10"
                        fontFamily="Fira Code, monospace"
                        fontWeight={isCurrent ? '700' : '400'}
                        fill={isCurrent ? '#0F172A' : '#475569'}
                      >
                        {pt.threshold.toFixed(2)}
                      </text>
                    </g>
                  )
                })}
              </svg>
            </div>
          </section>
        )}
      </div>
    </div>
  )
}
