import { useState } from 'react'
import './App.css'
import TransactionPage from './pages/TransactionIntelligence/TransactionPage'
import OverviewPage from './pages/Overview/OverviewPage'
import BehaviorPage from './pages/Behavior/BehaviorPage'
import PopulationPage from './pages/Population/PopulationPage'

const navItems = [
  { id: 'overview', label: 'Overview' },
  { id: 'population', label: 'Population' },
  { id: 'transactions', label: 'Transaction Intelligence' },
  { id: 'behavior', label: 'Behavior Analytics' },
  { id: 'drift', label: 'Concept Drift' },
  { id: 'scenarios', label: 'Scenarios' },
  { id: 'networks', label: 'Network Intelligence' },
  { id: 'validation', label: 'Validation' },
  { id: 'reports', label: 'Reports' },
]

function App() {
  const [active, setActive] = useState('overview')

  const renderDrift = () => (
    <div className="panel">
      <div className="panel-header">
        <h2>Concept Drift</h2>
        <span className="chip">Showcase page</span>
      </div>
      <div className="p-4 text-slate-600">This page is intentionally kept lightweight while the drift analytics contract is being wired to the backend.</div>
    </div>
  )

  const renderScenarios = () => (
    <div className="panel">
      <div className="panel-header">
        <h2>Scenarios</h2>
        <span className="chip">Scenario inventory</span>
      </div>
      <div className="scenario-flow">Dormant ↓ Money Mule ↓ Structuring ↓ Layering ↓ Shell Company ↓ Cross-Border</div>
    </div>
  )

  const renderNetworks = () => (
    <div className="panel">
      <div className="panel-header">
        <h2>Network Intelligence</h2>
        <span className="chip">Interactive graph</span>
      </div>
      <div className="p-4 text-slate-600">Graph view is active in the mock design and can wire directly to /api/networks/graph once full network analytics are ready.</div>
    </div>
  )

  const renderValidation = () => (
    <div className="panel">
      <div className="panel-header">
        <h2>Validation</h2>
        <span className="chip">98.6%</span>
      </div>
      <div className="score-ring"><span>98.6%</span></div>
    </div>
  )

  const renderReports = () => (
    <div className="panel">
      <div className="panel-header">
        <h2>Reports</h2>
        <span className="chip">Export center</span>
      </div>
      <div className="report-grid">
        {['Simulation Summary', 'Behavior Analysis', 'Drift Analysis', 'Network Analysis', 'Scenario Analysis', 'Validation Report'].map((report) => (
          <div key={report} className="report-card">{report}</div>
        ))}
      </div>
    </div>
  )

  const pages = {
    overview: <OverviewPage />,
    population: <PopulationPage />,
    transactions: <TransactionPage />,
    behavior: <BehaviorPage />,
    drift: renderDrift(),
    scenarios: renderScenarios(),
    networks: renderNetworks(),
    validation: renderValidation(),
    reports: renderReports(),
  }

  return (
    <div className="dashboard-shell">
      <aside className="sidebar">
        <div className="brand-block">
          <div className="brand-mark">SBS</div>
          <div className="brand-label">Synthetic Banking System</div>
        </div>

        <nav className="nav-stack">
          {navItems.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`nav-button ${active === item.id ? 'active' : ''}`}
              onClick={() => setActive(item.id)}
            >
              {item.label}
            </button>
          ))}
        </nav>
      </aside>

      <main className="main-panel">
        <header className="topbar">
          <div className="search-box">
            <span className="search-label">Search</span>
            <div className="search-input">Search datasets, entities, scenarios</div>
          </div>

          <div className="header-actions">
            <span className="header-pill">Simulation: 2026-Q3</span>
            <span className="header-pill success">Status: Completed</span>
            <button type="button" className="secondary-btn">Export</button>
            <button type="button" className="secondary-btn">Notifications</button>
            <div className="avatar">AK</div>
          </div>
        </header>

        <section className="page-header">
          <div>
            <div className="eyebrow">Executive summary</div>
            <h1>Synthetic Banking System</h1>
          </div>
          <div className="health-pill"><span className="health-dot" />System healthy</div>
        </section>

        {pages[active]}
      </main>
    </div>
  )
}

export default App
