import { useEffect, useState } from 'react'
import { AlertTriangle, Play, ShieldCheck } from 'lucide-react'
import { executeSqlQuery, fetchSqlPresets } from '../api/client'
import type { SqlPreset, SqlQueryResponse } from '../types/telemetry'

const FALLBACK_PRESET: SqlPreset = {
  id: 'p95-by-service',
  title: 'P95 Latency & Anomaly Rate by Service',
  description: 'Aggregates latency, error rate, and anomaly ratio across monitored services.',
  query:
    'SELECT scenario, service,\n' +
    '       COUNT(*) AS total_events,\n' +
    '       SUM(is_anomaly) AS anomaly_events,\n' +
    '       ROUND(100.0 * SUM(is_anomaly) / COUNT(*), 2) AS anomaly_rate_pct,\n' +
    '       ROUND(AVG(latency_ms), 2) AS avg_latency_ms,\n' +
    '       ROUND(MAX(latency_ms), 2) AS peak_latency_ms\n' +
    'FROM telemetry_events\n' +
    'GROUP BY scenario, service\n' +
    'ORDER BY anomaly_events DESC, peak_latency_ms DESC;',
}

export function SqlExplorerView() {
  const [presets, setPresets] = useState<SqlPreset[]>([FALLBACK_PRESET])
  const [activePresetId, setActivePresetId] = useState<string>(FALLBACK_PRESET.id)
  const [queryText, setQueryText] = useState<string>(FALLBACK_PRESET.query)
  const [result, setResult] = useState<SqlQueryResponse | null>(null)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [running, setRunning] = useState(false)

  const runSql = async (sql: string) => {
    setRunning(true)
    setErrorMsg(null)
    try {
      const res = await executeSqlQuery(sql)
      setResult(res)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'SQL execution error')
    } finally {
      setRunning(false)
    }
  }

  useEffect(() => {
    let mounted = true
    fetchSqlPresets()
      .then((list) => {
        if (!mounted || list.length === 0) return
        setPresets(list)
        setActivePresetId(list[0].id)
        setQueryText(list[0].query)
        void runSql(list[0].query)
      })
      .catch(() => {
        if (mounted) {
          void runSql(FALLBACK_PRESET.query)
        }
      })
    return () => {
      mounted = false
    }
  }, [])

  const selectPreset = (preset: SqlPreset) => {
    setActivePresetId(preset.id)
    setQueryText(preset.query)
    void runSql(preset.query)
  }

  const testSafetyGuard = () => {
    const unsafeSql = 'SELECT * FROM telemetry_events; DROP TABLE telemetry_events;'
    setActivePresetId('custom')
    setQueryText(unsafeSql)
    void runSql(unsafeSql)
  }

  return (
    <div>
      <div className="view-header">
        <div>
          <h1 className="view-title">SQL Explorer — Read-Only Rollup Console</h1>
          <p className="view-subtitle">
            Query indexed tables <code className="mono">telemetry_events</code>,{' '}
            <code className="mono">minute_rollups</code>, and{' '}
            <code className="mono">anomaly_incidents</code> with strict read-only validation.
          </p>
        </div>

        <span className="status-tag status-normal">
          <ShieldCheck size={13} strokeWidth={2.2} aria-hidden="true" />
          SELECT / WITH ONLY
        </span>
      </div>

      {/* Preset Query Bar */}
      <div className="toolbar-strip">
        <div className="toolbar-group">
          <span className="control-label">Analytical Presets:</span>
          {presets.map((preset) => (
            <button
              key={preset.id}
              type="button"
              className="btn-secondary"
              onClick={() => selectPreset(preset)}
              style={
                activePresetId === preset.id
                  ? {
                      borderColor: 'var(--accent-primary)',
                      backgroundColor: 'var(--accent-soft)',
                      color: 'var(--accent-primary)',
                      fontWeight: 600,
                    }
                  : undefined
              }
            >
              {preset.title}
            </button>
          ))}
        </div>

        <button type="button" className="btn-secondary" onClick={testSafetyGuard}>
          Test Injection Guard
        </button>
      </div>

      <div className="grid-12">
        <section className="panel col-span-12" aria-label="SQL Query Editor">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Query Editor</h2>
              <span className="panel-subtitle">
                Press Ctrl+Enter (or click Execute Query) · DML, DDL, PRAGMA, and stacked queries are rejected
              </span>
            </div>
            <button
              type="button"
              className="btn-primary"
              disabled={running}
              onClick={() => void runSql(queryText)}
            >
              <Play size={14} strokeWidth={2.2} aria-hidden="true" />
              <span>{running ? 'Executing...' : 'Execute Query'}</span>
            </button>
          </div>

          <div className="panel-body">
            <label htmlFor="sql-editor-textarea" className="control-label" style={{ display: 'block', marginBottom: 6 }}>
              SQL Statement
            </label>
            <textarea
              id="sql-editor-textarea"
              className="sql-textarea"
              value={queryText}
              onChange={(e) => {
                setQueryText(e.target.value)
                setActivePresetId('custom')
              }}
              onKeyDown={(e) => {
                if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                  e.preventDefault()
                  void runSql(queryText)
                }
              }}
              spellCheck={false}
            />
          </div>
        </section>

        <section className="panel col-span-12" aria-label="SQL Query Result Table">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Query Output</h2>
              <span className="panel-subtitle">
                {result
                  ? `${result.row_count} rows returned (${result.dialect})${result.truncated ? ' · truncated at 250 rows' : ''}`
                  : 'Ready to execute'}
              </span>
            </div>
            {result && (
              <span className="value-pill">
                Execution: {result.execution_ms.toFixed(2)} ms
              </span>
            )}
          </div>

          {errorMsg && (
            <div style={{ padding: '14px 16px 0' }}>
              <div className="alert-banner alert-error" role="alert">
                <AlertTriangle size={16} strokeWidth={2} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
                <div>
                  <strong>Query Blocked / Error: </strong>
                  <span>{errorMsg}</span>
                </div>
              </div>
            </div>
          )}

          {result && result.columns.length > 0 ? (
            <div className="table-scroll" style={{ maxHeight: '420px', overflowY: 'auto' }}>
              <table className="data-table">
                <thead>
                  <tr>
                    {result.columns.map((col) => (
                      <th key={col}>{col}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {result.rows.length === 0 ? (
                    <tr>
                      <td
                        colSpan={result.columns.length}
                        style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 20 }}
                      >
                        Query executed successfully and returned 0 rows.
                      </td>
                    </tr>
                  ) : (
                    result.rows.map((row, rIdx) => (
                      <tr key={rIdx}>
                        {row.map((cell, cIdx) => {
                          const isNum = typeof cell === 'number'
                          return (
                            <td key={cIdx} className={isNum ? 'num-right' : 'mono'}>
                              {cell === null ? 'NULL' : String(cell)}
                            </td>
                          )
                        })}
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          ) : (
            !errorMsg && (
              <div className="panel-body" style={{ color: 'var(--text-muted)' }}>
                Select a preset or write a custom SELECT statement above.
              </div>
            )
          )}
        </section>
      </div>
    </div>
  )
}
