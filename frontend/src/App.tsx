import { useCallback, useEffect, useRef, useState } from 'react'
import {
  buildSseUrl,
  fetchScenarios,
  fetchStream,
  ingestBatch,
  resetScenario,
} from './api/client'
import { AnomalyInspectorView } from './components/AnomalyInspectorView'
import { Footer } from './components/Footer'
import { HeaderBar } from './components/HeaderBar'
import { LiveStreamView } from './components/LiveStreamView'
import { ModelEvaluationView } from './components/ModelEvaluationView'
import { SqlExplorerView } from './components/SqlExplorerView'
import type {
  DetectionPoint,
  DetectorType,
  ScenarioId,
  ScenarioInfo,
  StreamResponse,
  WorkbenchTab,
} from './types/telemetry'

export function App() {
  const [scenarios, setScenarios] = useState<ScenarioInfo[]>([])
  const [selectedScenario, setSelectedScenario] = useState<ScenarioId>('edge-spike')
  const [detector, setDetector] = useState<DetectorType>('isolation_forest')
  const [threshold, setThreshold] = useState<number>(0.6)
  const [activeTab, setActiveTab] = useState<WorkbenchTab>('live')

  const [stream, setStream] = useState<StreamResponse | null>(null)
  const [loading, setLoading] = useState<boolean>(true)
  const [ingesting, setIngesting] = useState<boolean>(false)
  const [error, setError] = useState<string | null>(null)
  const [statusMessage, setStatusMessage] = useState<string | null>(null)
  const [sseActive, setSseActive] = useState<boolean>(false)

  const sseRef = useRef<EventSource | null>(null)

  const closeSse = useCallback(() => {
    if (sseRef.current) {
      sseRef.current.close()
      sseRef.current = null
    }
    setSseActive(false)
  }, [])

  useEffect(() => {
    fetchScenarios()
      .then((list) => setScenarios(list))
      .catch(() => {
        // Non-fatal: select fallback still works
      })
  }, [])

  const loadStream = useCallback(
    async (sc: ScenarioId, det: DetectorType, th: number) => {
      setLoading(true)
      setError(null)
      try {
        const res = await fetchStream(sc, det, th)
        setStream(res)
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Unable to fetch telemetry stream')
      } finally {
        setLoading(false)
      }
    },
    [],
  )

  useEffect(() => {
    closeSse()
    void loadStream(selectedScenario, detector, threshold)
  }, [selectedScenario, detector, threshold, loadStream, closeSse])

  useEffect(() => {
    return () => {
      closeSse()
    }
  }, [closeSse])

  const handleIngestBatch = async () => {
    closeSse()
    setIngesting(true)
    setError(null)
    try {
      const updated = await ingestBatch(selectedScenario, detector, threshold, true, 10)
      setStream(updated)
      setStatusMessage(
        `Ingested ${updated.ingested_count} new events into ${updated.scenario.name}: ${updated.new_anomalies} anomalies flagged.`,
      )
      if (activeTab === 'sql' || activeTab === 'evaluate') {
        setActiveTab('live')
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Batch ingestion failed')
    } finally {
      setIngesting(false)
    }
  }

  const handleResetStream = async () => {
    closeSse()
    setError(null)
    try {
      const resetRes = await resetScenario(selectedScenario, detector, threshold)
      setStream(resetRes)
      setStatusMessage(`Reset ${resetRes.scenario.name} back to benchmark seed (${resetRes.summary.total_events} events).`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reset stream')
    }
  }

  const handleToggleSse = () => {
    if (sseActive) {
      closeSse()
      setStatusMessage('Paused live SSE stream.')
      return
    }

    const url = buildSseUrl(selectedScenario, detector, threshold)
    const source = new EventSource(url)
    sseRef.current = source
    setSseActive(true)
    setStatusMessage('Connected to live SSE stream (/api/stream/sse)...')

    source.addEventListener('telemetry', (evt) => {
      try {
        const point = JSON.parse((evt as MessageEvent<string>).data) as DetectionPoint
        setStream((prev) => {
          if (!prev) return prev
          const nextPoints = [...prev.points, point]
          const anomCount = nextPoints.filter((p) => p.is_anomaly).length
          const sortedLat = [...nextPoints].map((p) => p.latency_ms).sort((a, b) => a - b)
          const p95Idx = Math.min(
            sortedLat.length - 1,
            Math.max(0, Math.ceil(0.95 * sortedLat.length) - 1),
          )
          return {
            ...prev,
            points: nextPoints,
            summary: {
              ...prev.summary,
              total_events: nextPoints.length,
              anomaly_count: anomCount,
              anomaly_rate_pct: Number(((100 * anomCount) / nextPoints.length).toFixed(2)),
              p95_latency_ms: Number((sortedLat[p95Idx] ?? 0).toFixed(2)),
            },
          }
        })
      } catch {
        // Ignore malformed frame
      }
    })

    source.addEventListener('done', () => {
      closeSse()
      void loadStream(selectedScenario, detector, threshold)
      setStatusMessage('Live SSE burst completed and persisted to SQL rollup tables.')
    })

    source.onerror = () => {
      closeSse()
    }
  }

  const handleScenarioChange = (sc: ScenarioId) => {
    setStatusMessage(null)
    setSelectedScenario(sc)
  }

  return (
    <div id="top" className="app-shell">
      <HeaderBar
        scenarios={scenarios}
        selectedScenario={selectedScenario}
        onScenarioChange={handleScenarioChange}
        activeTab={activeTab}
        onTabChange={setActiveTab}
        onIngestBatch={() => void handleIngestBatch()}
        ingesting={ingesting}
      />

      <main className="workbench-main">
        {error && (
          <div className="alert-banner alert-error" role="alert">
            <span>{error}</span>
          </div>
        )}

        {activeTab === 'live' && (
          <>
            {loading && !stream ? (
              <div className="panel">
                <div className="panel-body" style={{ color: 'var(--text-muted)' }}>
                  Loading telemetry stream...
                </div>
              </div>
            ) : (
              stream && (
                <LiveStreamView
                  stream={stream}
                  detector={detector}
                  threshold={threshold}
                  onDetectorChange={setDetector}
                  onThresholdChange={setThreshold}
                  sseActive={sseActive}
                  onToggleSse={handleToggleSse}
                  onResetStream={() => void handleResetStream()}
                  onInspectIncidents={() => setActiveTab('inspector')}
                  statusMessage={statusMessage}
                />
              )
            )}
          </>
        )}

        {activeTab === 'inspector' && stream && (
          <AnomalyInspectorView
            stream={stream}
            detector={detector}
            threshold={threshold}
            onDetectorChange={setDetector}
            onThresholdChange={setThreshold}
          />
        )}

        {activeTab === 'sql' && <SqlExplorerView />}

        {activeTab === 'evaluate' && <ModelEvaluationView selectedScenario={selectedScenario} />}
      </main>

      <Footer />
    </div>
  )
}

export default App
