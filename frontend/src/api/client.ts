import type {
  DetectorType,
  EvaluationResponse,
  ScenarioId,
  ScenarioInfo,
  SqlPreset,
  SqlQueryResponse,
  StreamResponse,
} from '../types/telemetry'

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
    ...init,
  })

  if (!response.ok) {
    let message = `Request failed (${response.status})`
    try {
      const errBody = (await response.json()) as { detail?: string }
      if (errBody.detail) {
        message = errBody.detail
      }
    } catch {
      // Fallback to default message
    }
    throw new Error(message)
  }

  return (await response.json()) as T
}

export function fetchScenarios(): Promise<ScenarioInfo[]> {
  return requestJson<ScenarioInfo[]>('/api/scenarios')
}

export function fetchStream(
  scenario: ScenarioId,
  detector: DetectorType,
  threshold: number,
): Promise<StreamResponse> {
  const params = new URLSearchParams({
    detector,
    threshold: threshold.toFixed(2),
  })
  return requestJson<StreamResponse>(`/api/stream/${scenario}?${params.toString()}`)
}

export function ingestBatch(
  scenario: ScenarioId,
  detector: DetectorType,
  threshold: number,
  injectAnomaly = true,
  batchSize = 10,
): Promise<StreamResponse> {
  return requestJson<StreamResponse>('/api/ingest', {
    method: 'POST',
    body: JSON.stringify({
      scenario,
      detector,
      threshold,
      inject_anomaly: injectAnomaly,
      batch_size: batchSize,
    }),
  })
}

export function resetScenario(
  scenario: ScenarioId,
  detector: DetectorType,
  threshold: number,
): Promise<StreamResponse> {
  const params = new URLSearchParams({
    detector,
    threshold: threshold.toFixed(2),
  })
  return requestJson<StreamResponse>(`/api/reset?${params.toString()}`, {
    method: 'POST',
    body: JSON.stringify({ scenario }),
  })
}

export function fetchEvaluation(
  scenario: string,
  threshold: number,
): Promise<EvaluationResponse> {
  const params = new URLSearchParams({
    scenario,
    threshold: threshold.toFixed(2),
  })
  return requestJson<EvaluationResponse>(`/api/evaluate?${params.toString()}`)
}

export function fetchSqlPresets(): Promise<SqlPreset[]> {
  return requestJson<SqlPreset[]>('/api/sql/presets')
}

export function executeSqlQuery(query: string): Promise<SqlQueryResponse> {
  return requestJson<SqlQueryResponse>('/api/sql', {
    method: 'POST',
    body: JSON.stringify({ query }),
  })
}

export function buildSseUrl(
  scenario: ScenarioId,
  detector: DetectorType,
  threshold: number,
): string {
  const params = new URLSearchParams({
    scenario,
    detector,
    threshold: threshold.toFixed(2),
    max_events: '12',
    interval_ms: '700',
  })
  return `/api/stream/sse?${params.toString()}`
}
