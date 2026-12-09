import { useEffect, useState } from 'react'
import './App.css'
import TransactionPage from './pages/TransactionIntelligence/TransactionPage'
import OverviewPage from './pages/Overview/OverviewPage'
import BehaviorPage from './pages/Behavior/BehaviorPage'
import PopulationPage from './pages/Population/PopulationPage'
import AgentIntelligencePage from './pages/Agents/AgentIntelligencePage'
import CaseManagementPage from './pages/Cases/CaseManagementPage'
import MoneyTrailPage from './pages/Investigation/MoneyTrailPage'
import NotificationsMenu from './components/NotificationsMenu'
import LivePage from './pages/Live/LivePage'
import { WINDOWS, emptyText, getJSON, inr } from './api'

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

const pct = (value) => `${(value * 100).toFixed(1)}%`

// [field from /drift/periods, label, formatter(value, inr)]
const DRIFT_METRICS = [
  ['transactions', 'Transactions', (v) => v.toLocaleString()],
  ['transactions_per_day', 'Transactions / day', (v) => v.toFixed(1)],
  ['mean_amount', 'Mean amount', (v, inr) => inr.format(v)],
  ['median_amount', 'Median amount', (v, inr) => inr.format(v)],
  ['night_share', 'Night-time share (22:00–06:00)', pct],
  ['top_channel', 'Top channel', (v) => v],
  ['top_channel_share', 'Top channel share', pct],
  ['cross_border_share', 'Cross-border share', pct],
  ['device_sharing_fraction', 'Devices shared across customers', pct],
]

function App() {
  const [active, setActive] = useState('live')
  const [timeWindow, setTimeWindow] = useState('24h')
  // Answer-key toggle: off on every load, never persisted.
  const [reveal, setReveal] = useState(false)
  const [driftPeriods, setDriftPeriods] = useState([])
  const [scenarioData, setScenarioData] = useState({ scenarios: [], prevalence: [] })
  const [networkData, setNetworkData] = useState({ graph: null, metrics: null, structures: [] })
  const [loadError, setLoadError] = useState('')
  const [bankRunning, setBankRunning] = useState(false)
  const [searchText, setSearchText] = useState('')
  // The page a header search opened, and what it searched for; cleared by normal navigation.
  const [focus, setFocus] = useState(null)

  const navigate = (page) => {
    setFocus(null)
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
    setFocus({ page, query: normalized, at: Date.now() })
    setActive(page)
  }

  // Whether the bank is running decides the empty-state wording; rechecked on navigation and window change.
  useEffect(() => {
    getJSON('/live/control').then((control) => setBankRunning(Boolean(control?.running))).catch(() => setBankRunning(false))
  }, [active, timeWindow])

  useEffect(() => {
    setLoadError('')
    const fail = (error) => setLoadError(error.message)
    const params = { window: timeWindow }

    getJSON('/drift/periods', params).then((data) => setDriftPeriods(data.periods || [])).catch((error) => { setDriftPeriods([]); fail(error) })
    // The graph is a 404 when the window has no transfers; that is an empty state. Any other failure is shown.
    const graph = getJSON('/networks/graph', params).catch((error) => {
      if (error.status !== 404) fail(error)
      return null
    })
    Promise.all([graph, getJSON('/networks/metrics', params), getJSON('/networks/suspicious-structures', params)])
      .then(([graph, metrics, structures]) => setNetworkData({ graph, metrics, structures: structures.structures || [] }))
      .catch((error) => { setNetworkData({ graph: null, metrics: null, structures: [] }); fail(error) })
  }, [timeWindow])

  // Scenarios are the answer key: fetched only while the toggle is on.
  useEffect(() => {
    setScenarioData({ scenarios: [], prevalence: [] })
    if (!reveal) return undefined
    let current = true
    const params = { window: timeWindow, reveal: 'true' }
    Promise.all([getJSON('/scenarios', params), getJSON('/scenarios/prevalence', params)])
      .then(([summary, prevalence]) => current && setScenarioData({ scenarios: summary.scenarios || [], prevalence: prevalence.prevalence || [] }))
      .catch((error) => current && setLoadError(error.message))
    return () => { current = false }
  }, [timeWindow, reveal])


  const renderDrift = () => (
    <div className="panel">
      <div className="panel-header">
        <h2>Concept Drift</h2>
        <span className="chip">{driftPeriods.length} periods</span>
      </div>
      <div className="p-4 space-y-4">
        {/* The backend returns a zero row for every day, so an all-zero table is the empty state. */}
        {driftPeriods.some((period) => period.transactions) ? (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-slate-500">
                  <th className="p-2">Metric</th>
                  {driftPeriods.map((period) => (
                    <th key={period.id} className="p-2">
                      <div className="font-medium text-slate-700">{period.label}</div>
                      <div className="text-xs font-normal">Bank day {period.start_day}</div>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {DRIFT_METRICS.map(([key, label, format]) => {
                  const base = driftPeriods[0][key]
                  return (
                    <tr key={key} className="border-t border-slate-200">
                      <td className="p-2 text-slate-600">{label}</td>
                      {driftPeriods.map((period, index) => {
                        const value = period[key]
                        const change = index > 0 && typeof value === 'number' && typeof base === 'number' && base !== 0
                          ? Math.round(((value - base) / Math.abs(base)) * 100) : null
                        return (
                          <td key={period.id} className="p-2">
                            {value == null ? '—' : format(value, inr)}
                            {change !== null && change !== 0 && (
                              <span className={`ml-1 text-xs ${Math.abs(change) >= 20 ? 'font-semibold text-red-600' : 'text-slate-500'}`}>
                                {change > 0 ? '+' : ''}{change}%
                              </span>
                            )}
                          </td>
                        )
                      })}
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        ) : <div className="text-slate-500">{emptyText(bankRunning)}</div>}
        <div className="rounded border border-slate-200 p-3 text-sm text-slate-600">
          Each period is one bank day in the selected window. Percentages are the change against the first day; changes
          of 20% or more are highlighted. Shifts in amounts, channels, timing or device sharing are what the agents must
          stay robust to.
        </div>
      </div>
    </div>
  )

  const renderScenarios = () => (
    <div className="panel">
      <div className="panel-header">
        <h2>Scenarios</h2>
        <span className="chip">Planted by the live bank (answer key)</span>
      </div>
      {!reveal ? (
        <div className="p-4 text-sm text-slate-500">The answer key is hidden. Turn on “Show answer key” on the Live Bank page to see the planted schemes.</div>
      ) : (<>
      <div className="grid gap-4 p-4 md:grid-cols-2">
        {scenarioData.scenarios.map((scenario) => (
          <div key={scenario.id} className="rounded border border-slate-200 bg-slate-50 p-3">
            <div className="font-medium">{scenario.type}</div>
            <div className="text-xs text-slate-500">{scenario.id} • {scenario.source || 'unknown source'}</div>
            <div className="mt-2 text-sm">Participants: {scenario.participants} • Transactions: {scenario.transactions}</div>
          </div>
        ))}
        {!scenarioData.scenarios.length && <div className="text-sm text-slate-500">No schemes planted in this window.</div>}
      </div>
      <div className="px-4 pb-4">
        <div className="text-sm font-medium mb-2">Prevalence</div>
        <div className="space-y-2">
          {scenarioData.prevalence.map((item) => (
            <div key={item.scenario} className="flex justify-between text-sm text-slate-600">
              <span>{item.scenario.replaceAll('_', ' ')}</span>
              <span>{item.count}</span>
            </div>
          ))}
        </div>
      </div>
      </>)}
    </div>
  )

  const renderNetworks = () => {
    const { graph, metrics, structures } = networkData
    return (
      <div className="panel">
        <div className="panel-header">
          <h2>Network Intelligence</h2>
          <span className="chip">Account transfer network</span>
        </div>
        <div className="grid gap-4 p-4 md:grid-cols-2">
          <div className="rounded border border-slate-200 p-3">
            <div className="text-sm font-medium mb-2">Focus account</div>
            <div className="text-xs text-slate-600">
              {graph?.center_account ? (
                <>
                  {graph.center_account} (highest-probability alert in the window) <br />
                  {graph.nodes.filter((n) => n.type === 'account').length - 1} counterparties • {graph.nodes.filter((n) => n.type === 'device').length} devices • {graph.edges.length} links
                </>
              ) : bankRunning ? 'No alerts in this window yet.' : emptyText(false)}
            </div>
          </div>
          <div className="rounded border border-slate-200 p-3">
            <div className="text-sm font-medium mb-2">Whole network</div>
            <div className="text-xs text-slate-600">
              {metrics ? (
                <>
                  Accounts: {(metrics.accounts ?? 0).toLocaleString()} • Transfer links: {(metrics.transfer_links ?? 0).toLocaleString()} <br />
                  Average counterparties per account: {metrics.average_counterparties} • Density: {metrics.density} <br />
                  Connected components: {metrics.connected_components} (largest: {(metrics.largest_component ?? 0).toLocaleString()} accounts)
                </>
              ) : 'Metrics unavailable.'}
            </div>
          </div>
        </div>
        <div className="px-4 pb-4">
          <div className="text-sm font-medium mb-2">Detected laundering structures</div>
          <div className="space-y-2 text-sm text-slate-600">
            {structures.map((item) => (
              <div key={item.type} className="flex justify-between rounded border border-slate-200 p-2">
                <span>{item.type} · {item.count} case{item.count === 1 ? '' : 's'}</span>
                <span className="font-medium text-rose-600">{inr.format(item.amount_at_risk)} at risk</span>
              </div>
            ))}
            {!structures.length && <div>No structures detected.</div>}
          </div>
        </div>
      </div>
    )
  }

  const pages = {
    live: <LivePage timeWindow={timeWindow} reveal={reveal} onRevealChange={setReveal} />,
    overview: <OverviewPage timeWindow={timeWindow} empty={emptyText(bankRunning)} />,
    population: <PopulationPage timeWindow={timeWindow} empty={emptyText(bankRunning)} />,
    transactions: <TransactionPage timeWindow={timeWindow} empty={emptyText(bankRunning)} focus={focus?.page === 'transactions' ? focus : null} />,
    behavior: <BehaviorPage timeWindow={timeWindow} empty={emptyText(bankRunning)} />,
    drift: renderDrift(),
    scenarios: renderScenarios(),
    networks: renderNetworks(),
    agents: <AgentIntelligencePage timeWindow={timeWindow} empty={emptyText(bankRunning)} />,
    trail: <MoneyTrailPage timeWindow={timeWindow} focus={focus?.page === 'trail' ? focus : null} />,
    cases: <CaseManagementPage timeWindow={timeWindow} focus={focus?.page === 'cases' ? focus : null} />,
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
        {loadError && ['drift', 'scenarios', 'networks'].includes(active) && (
          <div role="alert" className="mx-6 mt-4 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">Data unavailable: {loadError}</div>
        )}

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
