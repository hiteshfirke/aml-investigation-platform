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

const API_BASE = '/api'

const navItems = [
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
  { id: 'validation', label: 'Validation' },
  { id: 'reports', label: 'Reports' },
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
  const [active, setActive] = useState('overview')
  const [driftPeriods, setDriftPeriods] = useState([])
  const [scenarioData, setScenarioData] = useState({ scenarios: [], prevalence: [] })
  const [networkData, setNetworkData] = useState({ graph: null, metrics: null, structures: [] })
  const [validationData, setValidationData] = useState({ summary: null, checklist: [] })
  const [reportData, setReportData] = useState(null)
  const [loadError, setLoadError] = useState('')
  const [simulations, setSimulations] = useState([])
  const [selectedSimulation, setSelectedSimulation] = useState('')
  const [runningAgents, setRunningAgents] = useState(false)
  const [generatingSimulation, setGeneratingSimulation] = useState(false)
  const [status, setStatus] = useState(null)
  const [agentRefreshKey, setAgentRefreshKey] = useState(0)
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
    // CASE_0004: a money-trail case; CASE_<12 hex>: an analyst case; anything else: an id or text in the transactions.
    const page = /^CASE_\d+$/i.test(query) ? 'trail' : /^CASE_[0-9a-f]{12}$/i.test(query) ? 'cases' : 'transactions'
    // Ids are written CASE_0004 and CASE_<lowercase hex>, whatever case was typed.
    const normalized = page === 'transactions' ? query : `CASE_${query.slice(5).toLowerCase()}`
    setFocus({ page, query: normalized, at: Date.now() })
    setActive(page)
  }

  useEffect(() => {
    fetch(`${API_BASE}/simulations`)
      .then((response) => response.json())
      .then((data) => {
        const available = data.simulations || []
        setSimulations(available)
        setSelectedSimulation(available[available.length - 1] || '')
      })
      .catch(() => setStatus({ ok: false, text: 'The API is not reachable. Start the backend on port 8000.' }))
  }, [])

  useEffect(() => {
    setLoadError('')
    if (!selectedSimulation) return
    const getJson = async (path) => {
      const response = await fetch(`${API_BASE}${path}${path.includes('?') ? '&' : '?'}sim_id=${encodeURIComponent(selectedSimulation)}`)
      if (!response.ok) throw new Error(`${path.split('?')[0]} returned ${response.status}`)
      return response.json()
    }
    const fail = (error) => setLoadError(error.message)

    getJson('/drift/periods').then((data) => setDriftPeriods(data.periods || [])).catch((error) => { setDriftPeriods([]); fail(error) })
    Promise.all([getJson('/scenarios'), getJson('/scenarios/prevalence')])
      .then(([summary, prevalence]) => setScenarioData({ scenarios: summary.scenarios || [], prevalence: prevalence.prevalence || [] }))
      .catch((error) => { setScenarioData({ scenarios: [], prevalence: [] }); fail(error) })
    Promise.all([getJson('/networks/graph'), getJson('/networks/metrics'), getJson('/networks/suspicious-structures')])
      .then(([graph, metrics, structures]) => setNetworkData({ graph, metrics, structures: structures.structures || [] }))
      .catch((error) => { setNetworkData({ graph: null, metrics: null, structures: [] }); fail(error) })
    Promise.all([getJson('/validation/summary'), getJson('/validation/checklist')])
      .then(([summary, checklist]) => setValidationData({ summary, checklist: checklist.checklist || [] }))
      .catch((error) => { setValidationData({ summary: null, checklist: [] }); fail(error) })
    getJson('/reports/simulation').then(setReportData).catch((error) => { setReportData(null); fail(error) })
  }, [selectedSimulation])

  const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })

  const renderDrift = () => (
    <div className="panel">
      <div className="panel-header">
        <h2>Concept Drift</h2>
        <span className="chip">{driftPeriods.length} periods</span>
      </div>
      <div className="p-4 space-y-4">
        {driftPeriods.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-slate-500">
                  <th className="p-2">Metric</th>
                  {driftPeriods.map((period) => (
                    <th key={period.id} className="p-2">
                      <div className="font-medium text-slate-700">{period.label}</div>
                      <div className="text-xs font-normal">Days {period.start_day}–{period.end_day ?? 'end'}{period.profile ? ` · ${period.profile}` : ''}</div>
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
        ) : <div className="text-slate-500">No drift periods for this simulation.</div>}
        <div className="rounded border border-slate-200 p-3 text-sm text-slate-600">
          Each period applies its own profile (amount, channel mix, timing, velocity, device sharing). Percentages are the
          change against the first period; changes of 20% or more are highlighted. A model trained on one period can miss
          fraud in another, so these shifts are what the agents must stay robust to.
        </div>
      </div>
    </div>
  )

  const renderScenarios = () => (
    <div className="panel">
      <div className="panel-header">
        <h2>Scenarios</h2>
        <span className="chip">Injected by the simulator (answer key)</span>
      </div>
      <div className="grid gap-4 p-4 md:grid-cols-2">
        {scenarioData.scenarios.map((scenario) => (
          <div key={scenario.id} className="rounded border border-slate-200 bg-slate-50 p-3">
            <div className="font-medium">{scenario.type}</div>
            <div className="text-xs text-slate-500">{scenario.id} • {scenario.difficulty}</div>
            <div className="mt-2 text-sm">Participants: {scenario.participants} • Transactions: {scenario.transactions}</div>
          </div>
        ))}
        {!scenarioData.scenarios.length && <div className="text-sm text-slate-500">No scenarios in this simulation.</div>}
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
                  {graph.center_account} (largest holder in the top investigation case) <br />
                  {graph.nodes.filter((n) => n.type === 'account').length - 1} counterparties • {graph.nodes.filter((n) => n.type === 'device').length} devices • {graph.edges.length} links
                </>
              ) : 'No focus account.'}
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

  const renderValidation = () => {
    const summary = validationData.summary
    const quality = summary?.data_quality
    return (
      <div className="panel">
        <div className="panel-header">
          <h2>Validation</h2>
          <span className="chip">{summary ? `${summary.passed}/${summary.total} checks passed` : '—'}</span>
        </div>
        <div className="p-4 space-y-4">
          <div className="score-ring" style={{ background: `conic-gradient(#2563eb 0 ${summary?.validation_score ?? 0}%, #e2e8f0 0 100%)` }}>
            <span>{summary ? `${summary.validation_score}%` : '—'}</span>
          </div>
          <div className="space-y-2">
            {validationData.checklist.map((item) => (
              <div key={item.name} className="flex justify-between gap-4 text-sm text-slate-600">
                <span>{item.name}</span>
                <span className={item.ok ? 'text-emerald-700' : 'text-amber-700'}>{item.ok ? 'OK' : 'WARN'} · {item.detail}</span>
              </div>
            ))}
          </div>
          {quality && (
            <div className="text-sm text-slate-600">
              {quality.tables ?? '—'} tables • {(quality.rows ?? 0).toLocaleString()} rows • Missing required values: {quality.missing_values_pct ?? '—'}% • Duplicate keys: {quality.duplicate_rows ?? '—'} • Invalid references: {quality.invalid_references ?? '—'}
            </div>
          )}
        </div>
      </div>
    )
  }

  const renderReports = () => (
    <div className="panel">
      <div className="panel-header">
        <h2>Reports</h2>
        <span className="chip">Downloads for {reportData?.simulation_id || '—'}</span>
      </div>
      <div className="report-grid p-4">
        {(reportData?.files || []).map((file) => (
          <a key={file.name} className="report-card block hover:bg-slate-50" href={file.url} download>
            <div>{file.label}</div>
            <div className="mt-2 text-[10px] text-slate-500">{file.name}</div>
          </a>
        ))}
        {!reportData?.files?.length && <div className="text-sm text-slate-500">No files available.</div>}
      </div>
    </div>
  )

  const runAgents = async () => {
    if (!selectedSimulation || runningAgents) return
    setRunningAgents(true)
    setStatus(null)
    try {
      const response = await fetch(`${API_BASE}/simulations/${encodeURIComponent(selectedSimulation)}/agents/run`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: '{}',
      })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Agent execution failed')
      setAgentRefreshKey((value) => value + 1)
      setActive('agents')
      setStatus({ ok: true, text: `Agents completed: ${data.count ?? 0} findings for ${selectedSimulation}` })
    } catch (error) {
      setStatus({ ok: false, text: `Agent execution failed: ${error.message}` })
    } finally {
      setRunningAgents(false)
    }
  }

  const generateSimulation = async () => {
      if (generatingSimulation || runningAgents) return
      setGeneratingSimulation(true)
      setStatus(null)
      try {
        const response = await fetch(`${API_BASE}/simulations/generate`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })
        const data = await response.json()
        if (!response.ok) throw new Error(data.detail || 'Simulation generation failed')
        const simulationsResponse = await fetch(`${API_BASE}/simulations`)
        const simulationsData = await simulationsResponse.json()
        const available = simulationsData.simulations || []
        setSimulations(available)
        setSelectedSimulation(data.simulation_id)
        setStatus(data.warning
          ? { ok: false, text: `Generated ${data.simulation_id}. Files are ready; database export was skipped: ${data.warning}` }
          : { ok: true, text: `New transactions generated: ${data.simulation_id}` })
      } catch (error) {
        setStatus({ ok: false, text: `Transaction generation failed: ${error.message}` })
      } finally {
        setGeneratingSimulation(false)
      }
  }

  const pages = {
    overview: <OverviewPage simId={selectedSimulation} />,
    population: <PopulationPage simId={selectedSimulation} />,
    transactions: <TransactionPage simId={selectedSimulation} focus={focus?.page === 'transactions' ? focus : null} />,
    behavior: <BehaviorPage simId={selectedSimulation} />,
    drift: renderDrift(),
    scenarios: renderScenarios(),
    networks: renderNetworks(),
    agents: <AgentIntelligencePage refreshKey={agentRefreshKey} simId={selectedSimulation} />,
    trail: <MoneyTrailPage simId={selectedSimulation} focus={focus?.page === 'trail' ? focus : null} />,
    cases: <CaseManagementPage simId={selectedSimulation} focus={focus?.page === 'cases' ? focus : null} />,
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
              placeholder="Account, transaction, case, company, device or IP id, then Enter"
              disabled={!selectedSimulation}
            />
          </form>

          <div className="header-actions">
            <label className="header-pill">
              Simulation:{' '}
              <select
                value={selectedSimulation}
                onChange={(event) => setSelectedSimulation(event.target.value)}
                disabled={!simulations.length}
                aria-label="Select simulation"
              >
                {!simulations.length && <option value="">No simulations</option>}
                {simulations.map((simulation) => (
                  <option key={simulation} value={simulation}>{simulation}</option>
                ))}
              </select>
            </label>
            <span className={`header-pill ${generatingSimulation || runningAgents ? '' : 'success'}`}>
              Status: {generatingSimulation ? 'Generating…' : runningAgents ? 'Running agents…' : 'Ready'}
            </span>
            <button type="button" className="secondary-btn" onClick={generateSimulation} disabled={generatingSimulation || runningAgents}>
              {generatingSimulation ? 'Generating…' : 'Generate Transactions'}
            </button>
            <button type="button" className="secondary-btn" onClick={runAgents} disabled={!selectedSimulation || runningAgents || generatingSimulation}>
              {runningAgents ? 'Running agents…' : 'Run Agents'}
            </button>
            <NotificationsMenu simId={selectedSimulation} refreshKey={agentRefreshKey} onNavigate={navigate} />
          </div>
        </header>
        {status && (
          <div role="status" className={`mx-6 mt-4 rounded-lg border p-3 text-sm ${status.ok ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : 'border-rose-200 bg-rose-50 text-rose-700'}`}>
            {status.text}
          </div>
        )}
        {loadError && ['drift', 'scenarios', 'networks', 'validation', 'reports'].includes(active) && (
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
