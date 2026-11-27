import { Activity, Database, FlaskConical, Gauge, Plus } from 'lucide-react'
import type { ScenarioId, ScenarioInfo, WorkbenchTab } from '../types/telemetry'

interface HeaderBarProps {
  scenarios: ScenarioInfo[]
  selectedScenario: ScenarioId
  onScenarioChange: (scenario: ScenarioId) => void
  activeTab: WorkbenchTab
  onTabChange: (tab: WorkbenchTab) => void
  onIngestBatch: () => void
  ingesting: boolean
}

const TAB_ITEMS: { id: WorkbenchTab; label: string; icon: typeof Activity }[] = [
  { id: 'live', label: 'Live Stream', icon: Activity },
  { id: 'inspector', label: 'Anomaly Inspector', icon: FlaskConical },
  { id: 'sql', label: 'SQL Explorer', icon: Database },
  { id: 'evaluate', label: 'Model Evaluation', icon: Gauge },
]

export function HeaderBar({
  scenarios,
  selectedScenario,
  onScenarioChange,
  activeTab,
  onTabChange,
  onIngestBatch,
  ingesting,
}: HeaderBarProps) {
  const renderTabs = (suffix: string) =>
    TAB_ITEMS.map(({ id, label, icon: Icon }) => (
      <button
        key={`${id}-${suffix}`}
        type="button"
        role="tab"
        aria-selected={activeTab === id}
        className="tab-btn"
        onClick={() => onTabChange(id)}
      >
        <Icon size={15} strokeWidth={2} aria-hidden="true" />
        <span>{label}</span>
      </button>
    ))

  return (
    <header className="command-header">
      <div className="command-bar-inner">
        <div className="brand-cluster">
          <a href="#top" className="brand-mark" aria-label="StreamLens Workbench Home">
            <svg
              width="24"
              height="24"
              viewBox="0 0 24 24"
              fill="none"
              aria-hidden="true"
            >
              <rect
                x="1.5"
                y="1.5"
                width="21"
                height="21"
                rx="4.5"
                stroke="#1D4ED8"
                strokeWidth="1.75"
                fill="#EFF6FF"
              />
              <path
                d="M4.5 14H8L10.2 7.5L13.2 16.5L15.6 11.5H19.5"
                stroke="#1D4ED8"
                strokeWidth="1.85"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              <circle cx="13.2" cy="16.5" r="1.6" fill="#DC2626" />
            </svg>
            <span className="brand-title">StreamLens</span>
          </a>

          <div className="scenario-control">
            <label htmlFor="scenario-selector" className="scenario-label">
              Stream
            </label>
            <select
              id="scenario-selector"
              aria-label="Active telemetry stream scenario"
              className="select-input"
              value={selectedScenario}
              onChange={(e) => onScenarioChange(e.target.value as ScenarioId)}
            >
              {scenarios.length > 0 ? (
                scenarios.map((sc) => (
                  <option key={sc.id} value={sc.id}>
                    {sc.name}
                  </option>
                ))
              ) : (
                <>
                  <option value="edge-spike">Edge Gateway Spike</option>
                  <option value="payment-db-lock">Payment DB Lock</option>
                  <option value="cdn-cache-stampede">CDN Cache Stampede</option>
                </>
              )}
            </select>
          </div>
        </div>

        <nav className="nav-tabs-desktop" role="tablist" aria-label="Workbench Views">
          {renderTabs('desktop')}
        </nav>

        <div className="header-actions">
          <button
            type="button"
            className="btn-primary"
            onClick={onIngestBatch}
            disabled={ingesting}
          >
            <Plus size={15} strokeWidth={2.2} aria-hidden="true" />
            <span>{ingesting ? 'Ingesting...' : 'Ingest Batch'}</span>
          </button>
        </div>
      </div>

      <nav className="nav-subbar-mobile" role="tablist" aria-label="Workbench Views Mobile">
        {renderTabs('mobile')}
      </nav>
    </header>
  )
}
