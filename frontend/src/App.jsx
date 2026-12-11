import { useEffect, useState } from 'react'
import './App.css'
import TransactionPage from './pages/TransactionIntelligence/TransactionPage'
import OverviewPage from './pages/Overview/OverviewPage'
import BehaviorPage from './pages/Behavior/BehaviorPage'
import PopulationPage from './pages/Population/PopulationPage'
import AgentIntelligencePage from './pages/Agents/AgentIntelligencePage'
import CaseManagementPage from './pages/Cases/CaseManagementPage'
import MoneyTrailPage from './pages/Investigation/MoneyTrailPage'
import DriftPage from './pages/Drift/DriftPage'
import ScenariosPage from './pages/Scenarios/ScenariosPage'
import NetworkPage from './pages/Networks/NetworkPage'
import NotificationsMenu from './components/NotificationsMenu'
import LivePage from './pages/Live/LivePage'
import { WINDOWS, emptyText, getJSON } from './api'

const navItems = [
  { id: 'live', label: 'Live Bank' },
  { id: 'overview', label: 'Overview' },
  { id: 'population', label: 'Population' },
  { id: 'transactions', label: 'Transaction Intelligence' },
  { id: 'behavior', label: 'Behavior Analytics' },
  { id: 'drift', label: 'Concept Drift' },
  { id: 'scenarios', label: 'Scenarios' },
  { id: 'networks', label: 'Network Intelligence' },
  { id: 'agents', label: 'Agent Intelligence' },
  { id: 'trail', label: 'Money Trail' },
  { id: 'cases', label: 'Case Management' },
]

function App() {
  const [active, setActive] = useState('live')
  const [timeWindow, setTimeWindow] = useState('24h')
  // Answer-key toggle: off on every load, never persisted.
  const [reveal, setReveal] = useState(false)
  const [bankRunning, setBankRunning] = useState(false)
  const [searchText, setSearchText] = useState('')
  // The page a header search or cross-link opened, and what it focused; cleared by normal navigation.
  const [focus, setFocus] = useState(null)

  const navigate = (page) => {
    setFocus(null)
    setActive(page)
  }

  const openFocus = (page, query) => {
    setFocus({ page, query, at: Date.now() })
    setActive(page)
  }

  const search = (event) => {
    event.preventDefault()
    const query = searchText.trim()
    if (!query) return
    // ALT_<12 hex>: an alert (its money-trail case); CASE_<12 hex>: an analyst case; anything else: the transactions.
    const id = /^(ALT|CASE)_([0-9a-f]{12})$/i.exec(query)
    const page = !id ? 'transactions' : id[1].toUpperCase() === 'ALT' ? 'trail' : 'cases'
    // Ids are written ALT_<lowercase hex> and CASE_<lowercase hex>, whatever case was typed.
    const normalized = id ? `${id[1].toUpperCase()}_${id[2].toLowerCase()}` : query
    openFocus(page, normalized)
  }

  // Whether the bank is running decides the empty-state wording; rechecked on navigation and window change.
  useEffect(() => {
    getJSON('/live/control').then((control) => setBankRunning(Boolean(control?.running))).catch(() => setBankRunning(false))
  }, [active, timeWindow])

  const pages = {
    live: <LivePage timeWindow={timeWindow} reveal={reveal} onRevealChange={setReveal} />,
    overview: <OverviewPage timeWindow={timeWindow} empty={emptyText(bankRunning)} />,
    population: <PopulationPage timeWindow={timeWindow} empty={emptyText(bankRunning)} />,
    transactions: <TransactionPage timeWindow={timeWindow} empty={emptyText(bankRunning)} focus={focus?.page === 'transactions' ? focus : null} />,
    behavior: <BehaviorPage timeWindow={timeWindow} empty={emptyText(bankRunning)} />,
    drift: <DriftPage timeWindow={timeWindow} empty={emptyText(bankRunning)} />,
    scenarios: <ScenariosPage timeWindow={timeWindow} reveal={reveal} onRevealChange={setReveal} onOpenTrail={(id) => openFocus('trail', id)} />,
    networks: <NetworkPage timeWindow={timeWindow} empty={emptyText(bankRunning)} onOpenTrail={(id) => openFocus('trail', id)} />,
    agents: <AgentIntelligencePage timeWindow={timeWindow} empty={emptyText(bankRunning)} onOpenTrail={(id) => openFocus('trail', id)} />,
    trail: <MoneyTrailPage timeWindow={timeWindow} focus={focus?.page === 'trail' ? focus : null} onOpenCases={(id) => openFocus('cases', id)} onOpenTransactions={(q) => openFocus('transactions', q)} />,
    cases: <CaseManagementPage timeWindow={timeWindow} focus={focus?.page === 'cases' ? focus : null} onOpenTrail={(id) => openFocus('trail', id)} />,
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
              onClick={() => navigate(item.id)}
            >
              {item.label}
            </button>
          ))}
        </nav>
      </aside>

      <main className="main-panel">
        <header className="topbar">
          <form className="search-box" role="search" onSubmit={search}>
            <label className="search-label" htmlFor="global-search">Search</label>
            <input
              id="global-search"
              className="search-input"
              type="search"
              value={searchText}
              onChange={(event) => setSearchText(event.target.value)}
              placeholder="Account, transaction, alert (ALT_…), case, company, device or IP id, then Enter"
            />
          </form>

          <div className="header-actions">
            <label className="header-pill">
              Window:{' '}
              <select value={timeWindow} onChange={(event) => setTimeWindow(event.target.value)} aria-label="Time window">
                {WINDOWS.map((value) => <option key={value} value={value}>{value === 'all' ? 'All' : `Last ${value}`}</option>)}
              </select>
            </label>
            <NotificationsMenu timeWindow={timeWindow} onNavigate={navigate} />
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
