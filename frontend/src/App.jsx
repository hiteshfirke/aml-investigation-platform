import { useState, useEffect } from 'react'
import './App.css'

const navItems = [
  { id: 'overview', label: 'Overview' },
  { id: 'population', label: 'Population' },
  { id: 'transactions', label: 'Transactions' },
  { id: 'behavior', label: 'Behavior' },
  { id: 'drift', label: 'Concept Drift' },
  { id: 'scenarios', label: 'Scenarios' },
  { id: 'networks', label: 'Networks' },
  { id: 'validation', label: 'Validation' },
  { id: 'reports', label: 'Reports' },
]

const [overviewMetrics, setOverviewMetrics] = useState([
  { label: 'Customers', value: '—', delta: '', tone: 'blue' },
  { label: 'Accounts', value: '—', delta: '', tone: 'green' },
  { label: 'Transactions', value: '—', delta: '', tone: 'purple' },
  { label: 'Companies', value: '—', delta: '', tone: 'amber' },
  { label: 'Devices', value: '—', delta: '', tone: 'blue' },
  { label: 'Suspicious', value: '—', delta: '', tone: 'rose' },
])

const pipeline = ['Customers', 'Accounts', 'Companies', 'Transactions', 'Scenarios', 'Drift', 'Validation']

  // Load simulation report and sample transactions to seed the dashboard
  const [transactionRows, setTransactionRows] = useState([])

  useEffect(() => {
    // load summary JSON
    fetch('/simulation_report.json')
      .then((r) => r.json())
      .then((report) => {
        const s = report.summary || {}
        const formatNum = (v) => (typeof v === 'number' ? v.toLocaleString() : (v || '—'))
        setOverviewMetrics([
          { label: 'Customers', value: formatNum(s.customers), delta: '', tone: 'blue' },
          { label: 'Accounts', value: formatNum(s.accounts), delta: '', tone: 'green' },
          { label: 'Transactions', value: formatNum(s.transactions), delta: '', tone: 'purple' },
          { label: 'Companies', value: formatNum(s.companies), delta: '', tone: 'amber' },
          { label: 'Devices', value: formatNum(s.devices), delta: '', tone: 'blue' },
          { label: 'Suspicious', value: s.suspicious_transaction_pct != null ? `${s.suspicious_transaction_pct}%` : '—', delta: '', tone: 'rose' },
        ])
      })
      .catch(() => {})

    // load small transactions sample
    fetch('/transactions_sample.csv')
      .then((r) => r.text())
      .then((txt) => {
        const lines = txt.split(/\r?\n/).filter(Boolean)
        if (lines.length <= 1) return
        const header = lines[0].split(',').map((h) => h.trim())
        const rows = lines.slice(1, 30).map((ln) => {
          const cols = ln.split(',')
          const asObj = {}
          header.forEach((h, i) => { asObj[h] = cols[i] || '' })
          // pick fields for table: transaction_id, sender_account_id, receiver_account_id, amount, transaction_type, channel, sender_country, timestamp
          const amountStr = asObj.amount ? `₹${Number(asObj.amount).toLocaleString()}` : asObj.amount
          return [asObj.transaction_id, asObj.sender_account_id || '', asObj.receiver_account_id || '', amountStr || '', asObj.transaction_type || '', asObj.channel || '', asObj.sender_country || '', asObj.timestamp || '']
        })
        setTransactionRows(rows)
      })
      .catch(() => {})
  }, [])

const watchlist = [
  { name: 'Money mule', count: 18 },
  { name: 'Circular flow', count: 12 },
  { name: 'Dormant activation', count: 9 },
  { name: 'Shell company', count: 6 },
]


function App() {
  const [active, setActive] = useState('overview')

  const renderOverview = () => (
    <div className="space-y-6">
      <div className="grid gap-4 md:grid-cols-3 xl:grid-cols-6">
        {overviewMetrics.map((metric) => (
          <div key={metric.label} className="metric-card">
            <div className="metric-header">
              <span>{metric.label}</span>
              <span className={`delta ${metric.tone}`}>{metric.delta}</span>
            </div>
            <div className="metric-value">{metric.value}</div>
            <div className="metric-footer">
              <span>Banking signal</span>
              <span>{metric.tone === 'rose' ? 'Elevated' : 'Strong'}</span>
            </div>
          </div>
        ))}
      </div>

      <div className="grid gap-6 xl:grid-cols-[0.9fr_1.8fr]">
        <div className="panel">
          <div className="panel-header">
            <h2>Simulation pipeline</h2>
            <span className="chip">Validated</span>
          </div>
          <div className="flex flex-wrap gap-2">
            {pipeline.map((item) => (
              <span key={item} className="success-pill">✓ {item}</span>
            ))}
          </div>
        </div>

        <div className="panel">
          <div className="panel-header">
            <h2>Transaction activity</h2>
            <span className="chip">Jan – Dec</span>
          </div>
          <div className="line-chart" aria-label="Activity chart">
            {[38, 52, 49, 75, 63, 82, 90, 76, 87, 95, 102, 115].map((value, index) => (
              <div key={index} className="bar-group">
                <div className="bar" style={{ height: `${value}%` }} />
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="grid gap-6 xl:grid-cols-[1.3fr_0.9fr]">
        <div className="panel">
          <div className="panel-header">
            <h2>Scenario watchlist</h2>
            <span className="chip">Behavioral triggers</span>
          </div>
          <div className="space-y-3">
            {watchlist.map((item, index) => (
              <div key={item.name} className="watch-row">
                <div>
                  <div className="watch-name">{item.name}</div>
                  <div className="watch-subtitle">{item.count} flagged patterns</div>
                </div>
                <span className={`count-badge tone-${index % 4}`}>{item.count}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="panel">
          <div className="panel-header">
            <h2>Validation notes</h2>
            <span className="chip">Operational checks</span>
          </div>
          <div className="note-list">
            <div className="note-row"><span className="note-status ok">OK</span><span>No validation issues found.</span></div>
            <div className="note-row"><span className="note-status">98.6%</span><span>Dataset quality score</span></div>
          </div>
        </div>
      </div>
    </div>
  )

  // Transaction Intelligence page is implemented as a separate component in pages/TransactionIntelligence
  // The pages map below will reference the component directly (imported at top)
  

  const [driftPeriodsList, setDriftPeriodsList] = useState([])
  const [driftProfiles, setDriftProfiles] = useState({})
  const [selectedDriftIndex, setSelectedDriftIndex] = useState(0)

  // load drift mock data
  useEffect(() => {
    fetch('/drift_mock.json')
      .then((r) => r.json())
      .then((data) => {
        setDriftPeriodsList(data.periods || [])
        setDriftProfiles(data.profiles || {})
        setSelectedDriftIndex(0)
      })
      .catch(() => {})
  }, [])

  const handleDriftIndexChange = (idx) => {
    const i = Math.max(0, Math.min((driftPeriodsList || []).length - 1, idx))
    setSelectedDriftIndex(i)
  }

  const renderDrift = () => {
    const periods = driftPeriodsList || []
    const selectedPeriod = periods[selectedDriftIndex] || null
    const profile = selectedPeriod ? driftProfiles[selectedPeriod.id] || {} : {}

    return (
      <div className="space-y-6">
        <div className="panel">
          <div className="panel-header">
            <h2>Concept Drift</h2>
            <span className="chip">Showcase page</span>
          </div>

          <div className="drift-slider-wrap">
            <label htmlFor="driftIndex">Selected period</label>
            <div className="flex items-center gap-4">
              <select
                value={selectedDriftIndex}
                onChange={(e) => handleDriftIndexChange(Number(e.target.value))}
                className="select-period"
              >
                {periods.map((p, i) => (
                  <option key={p.id} value={i}>{`${p.label} (${p.start_day}–${p.end_day})`}</option>
                ))}
              </select>

              <div className="slider-inline">
                <input
                  id="driftIndex"
                  type="range"
                  min={0}
                  max={Math.max(0, periods.length - 1)}
                  value={selectedDriftIndex}
                  onChange={(e) => handleDriftIndexChange(Number(e.target.value))}
                />
              </div>

            </div>

            <div className="slider-meta mt-2">
              <span>{periods[0] ? periods[0].label : 'Day 1'}</span>
              <strong className="mx-4">{selectedPeriod ? selectedPeriod.label : '-'}</strong>
              <span>{periods[periods.length - 1] ? periods[periods.length - 1].label : 'Day N'}</span>
            </div>
          </div>

          <div className="grid gap-4 md:grid-cols-4 mt-4">
            <div className="mini-stat-card">
              <span>Period</span>
              <strong>{selectedPeriod ? selectedPeriod.label : '–'}</strong>
            </div>
            <div className="mini-stat-card">
              <span>Mean amount</span>
              <strong>{profile.mean_amount ? `₹${Number(profile.mean_amount).toLocaleString()}` : '–'}</strong>
            </div>
            <div className="mini-stat-card">
              <span>International</span>
              <strong>{profile.international_pct != null ? `${profile.international_pct}%` : '–'}</strong>
            </div>
            <div className="mini-stat-card">
              <span>Device sharing</span>
              <strong>{profile.device_shared_fraction != null ? `${Math.round(profile.device_shared_fraction * 100)}%` : '–'}</strong>
            </div>
          </div>
        </div>

        <div className="grid gap-6 xl:grid-cols-2">
          <div className="panel">
            <div className="panel-header">
              <h2>Behavioral evolution</h2>
              <span className="chip">Mean amount by period</span>
            </div>

            <div className="line-chart" aria-label="Drift amounts chart">
              {periods.map((p, i) => {
                const pr = driftProfiles[p.id] || {}
                const val = pr.mean_amount || 0
                // normalize bar height relative to max mean_amount among periods
                return <div key={p.id} className={`bar-group ${i === selectedDriftIndex ? 'active' : ''}`}>
                  <div className="bar" style={{ height: `${Math.min(100, (val / 90000) * 100)}%` }} title={`${p.label}: ₹${val.toLocaleString()}`} />
                  <div className="bar-label">{p.label}</div>
                </div>
              })}
            </div>
          </div>

          <div className="panel">
            <div className="panel-header">
              <h2>Channel distribution</h2>
              <span className="chip">Channel weights for selected period</span>
            </div>

            <div className="space-y-3 p-4">
              {profile.channel_weights ? Object.entries(profile.channel_weights).map(([ch, w]) => (
                <div key={ch} className="channel-row">
                  <div className="channel-label flex-1">{ch}</div>
                  <div className="channel-bar flex-1">
                    <div className="channel-fill" style={{ width: `${Math.round(w * 100)}%` }} />
                  </div>
                  <div className="channel-value">{Math.round(w * 100)}%</div>
                </div>
              )) : <div className="muted">No channel data</div>}
            </div>

          </div>
        </div>

      </div>
    )
  }

  // Network Intelligence (interactive) -- loads mock JSON
  const [networkData, setNetworkData] = useState(null)
  const [networkMetrics, setNetworkMetrics] = useState(null)
  const [suspiciousStructures, setSuspiciousStructures] = useState([])
  const [filters, setFilters] = useState({ accounts: true, devices: true, beneficiaries: true, companies: true, ips: true })
  const [scenarioFilters, setScenarioFilters] = useState({ money_mule: true, structuring: true, circular: true, funnel: true, shell: true, cross_border: true })
  const [riskFilter, setRiskFilter] = useState(null)
  const [selectedNodeId, setSelectedNodeId] = useState(null)

  // pan/zoom state for SVG
  const [transform, setTransform] = useState({ scale: 1, tx: 0, ty: 0 })
  const [dragging, setDragging] = useState(false)
  const [dragStart, setDragStart] = useState(null)

  useEffect(() => {
    fetch('/network_graph.json').then((r) => r.json()).then(setNetworkData).catch(() => {})
    fetch('/network_metrics.json').then((r) => r.json()).then(setNetworkMetrics).catch(() => {})
    fetch('/suspicious_structures.json').then((r) => r.json()).then((d) => setSuspiciousStructures(d.structures || [])).catch(() => {})
  }, [])

  const toggleFilter = (key) => setFilters((s) => ({ ...s, [key]: !s[key] }))
  const toggleScenarioFilter = (key) => setScenarioFilters((s) => ({ ...s, [key]: !s[key] }))

  const onWheel = (e) => {
    e.preventDefault()
    const delta = -e.deltaY
    const factor = delta > 0 ? 1.1 : 0.9
    setTransform((t) => ({ ...t, scale: Math.max(0.2, Math.min(5, t.scale * factor)) }))
  }

  const onMouseDown = (e) => {
    setDragging(true)
    setDragStart({ x: e.clientX, y: e.clientY, tx: transform.tx, ty: transform.ty })
  }
  const onMouseMove = (e) => {
    if (!dragging || !dragStart) return
    const dx = e.clientX - dragStart.x
    const dy = e.clientY - dragStart.y
    setTransform((t) => ({ ...t, tx: dragStart.tx + dx, ty: dragStart.ty + dy }))
  }
  const onMouseUp = () => { setDragging(false); setDragStart(null) }

  const shapeForType = (type, node) => {
    switch (type) {
      case 'account': return <circle cx={node.x} cy={node.y} r={22} fill="#fff" stroke="#0f172a" />
      case 'device': return <rect x={node.x - 14} y={node.y - 14} width={28} height={28} rx={4} fill="#f1f5f9" stroke="#0f172a" />
      case 'company': return <polygon points={`${node.x},${node.y-18} ${node.x+16},${node.y-8} ${node.x+16},${node.y+8} ${node.x},${node.y+18} ${node.x-16},${node.y+8} ${node.x-16},${node.y-8}`} fill="#fff7ed" stroke="#0f172a" />
      case 'beneficiary': return <rect x={node.x - 12} y={node.y - 12} width={24} height={24} transform={`rotate(45 ${node.x} ${node.y})`} fill="#eef2ff" stroke="#0f172a" />
      case 'ip': return <polygon points={`${node.x},${node.y-16} ${node.x+14},${node.y+12} ${node.x-14},${node.y+12}`} fill="#ecfeff" stroke="#0f172a" />
      default: return <circle cx={node.x} cy={node.y} r={12} fill="#e2e8f0" />
    }
  }

  const getNodeById = (id) => (networkData && networkData.nodes ? networkData.nodes.find((n) => n.id === id) : null)

  const computeConnectedCounts = (nodeId) => {
    if (!networkData) return {}
    const edges = networkData.edges || []
    const nodes = networkData.nodes || []
    const connected = new Set()
    const connectedTypes = { account: new Set(), device: new Set(), beneficiary: new Set(), company: new Set(), ip: new Set() }
    edges.forEach((e) => {
      if (e.source === nodeId) { connected.add(e.target); const t = nodes.find(n=>n.id===e.target); if (t) connectedTypes[t.type]?.add(t.id) }
      if (e.target === nodeId) { connected.add(e.source); const t = nodes.find(n=>n.id===e.source); if (t) connectedTypes[t.type]?.add(t.id) }
    })
    return {
      total_connected: connected.size,
      connected_accounts: connectedTypes.account.size,
      connected_devices: connectedTypes.device.size,
      connected_companies: connectedTypes.company.size,
      connected_beneficiaries: connectedTypes.beneficiary.size,
      connected_ips: connectedTypes.ip.size,
    }
  }

  const renderNetworks = () => {
    const nodes = networkData?.nodes || []
    const edges = networkData?.edges || []
    const selNode = getNodeById(selectedNodeId)
    const counts = selectedNodeId ? computeConnectedCounts(selectedNodeId) : {}

    return (
      <div className="network-workspace">
        <div className="network-left" style={{ width: 280 }}>
          <div className="panel">
            <div className="panel-header"><h3>Investigation</h3><span className="chip">Filters</span></div>
            <div className="space-y-3 p-3">
              <div>
                <div className="subtitle">Entities</div>
                {Object.entries(filters).map(([k,v]) => (
                  <label key={k} className="block"><input type="checkbox" checked={v} onChange={() => toggleFilter(k)} /> <span className="ml-2">{k.charAt(0).toUpperCase() + k.slice(1)}</span></label>
                ))}
              </div>

              <div className="mt-2">
                <div className="subtitle">Scenarios</div>
                {Object.entries(scenarioFilters).map(([k,v]) => (
                  <label key={k} className="block"><input type="checkbox" checked={v} onChange={() => toggleScenarioFilter(k)} /> <span className="ml-2">{k.replace('_',' ').replace(/\b\w/g, l=>l.toUpperCase())}</span></label>
                ))}
              </div>

              <div className="mt-2">
                <div className="subtitle">Risk Score</div>
                <label className="block"><input type="radio" name="risk" onChange={() => setRiskFilter([0,25])} /> 0–25</label>
                <label className="block"><input type="radio" name="risk" onChange={() => setRiskFilter([25,50])} /> 25–50</label>
                <label className="block"><input type="radio" name="risk" onChange={() => setRiskFilter([50,75])} /> 50–75</label>
                <label className="block"><input type="radio" name="risk" onChange={() => setRiskFilter([75,100])} /> 75–100</label>
              </div>

            </div>
          </div>

          <div className="panel mt-3">
            <div className="panel-header"><h3>Suspicious Structures</h3></div>
            <div className="p-3 space-y-2">
              {suspiciousStructures.map((s) => (
                <div key={s.type} className="structure-card">
                  <div className="flex justify-between"><strong>{s.type}</strong><span className="muted">example: {s.example}</span></div>
                  <div className="text-sm text-slate-600">{s.accounts ? `${s.accounts} Accounts` : s.companies ? `${s.companies} Companies` : ''} {s.shared_devices ? `• ${s.shared_devices} Shared Devices` : ''} {s.total_transferred ? `• ₹${s.total_transferred.toLocaleString()}` : ''}</div>
                </div>
              ))}
            </div>
          </div>

        </div>

        <div className="network-center" style={{ flex: 1 }} onWheel={onWheel} onMouseDown={onMouseDown} onMouseMove={onMouseMove} onMouseUp={onMouseUp} onMouseLeave={onMouseUp}>
          <div className="panel h-full">
            <div className="panel-header"><h3>Interactive Graph</h3><span className="chip">Pan/zoom: wheel & drag</span></div>
            <div className="graph-canvas" style={{ height: 560, position: 'relative', overflow: 'hidden' }}>
              <svg width="100%" height="100%" viewBox={`0 0 900 560`} preserveAspectRatio="xMidYMid meet">
                <g transform={`translate(${transform.tx}, ${transform.ty}) scale(${transform.scale})`}>
                  {edges.map((e, i) => {
                    const src = getNodeById(e.source)
                    const dst = getNodeById(e.target)
                    if (!src || !dst) return null
                    return <line key={i} x1={src.x} y1={src.y} x2={dst.x} y2={dst.y} stroke="#cbd5e1" strokeWidth={2} />
                  })}

                  {nodes.map((n) => {
                    // apply filters
                    if (n.type === 'account' && !filters.accounts) return null
                    if (n.type === 'device' && !filters.devices) return null
                    if (n.type === 'beneficiary' && !filters.beneficiaries) return null
                    if (n.type === 'company' && !filters.companies) return null
                    if (n.type === 'ip' && !filters.ips) return null

                    const isSelected = selectedNodeId === n.id
                    const nodeFill = isSelected ? '#fde68a' : '#fff'
                    return (
                      <g key={n.id} transform={`translate(0,0)`} onClick={() => setSelectedNodeId(n.id)} style={{ cursor: 'pointer' }}>
                        <g>
                          {React.cloneElement(shapeForType(n.type, n), { fill: nodeFill, stroke: isSelected ? '#b45309' : '#0f172a' })}
                          <text x={n.x} y={n.y + 36} fontSize={12} textAnchor="middle" fill="#0f172a">{n.label}</text>
                        </g>
                      </g>
                    )
                  })}
                </g>
              </svg>
            </div>
          </div>
        </div>

        <div className="network-right" style={{ width: 320 }}>
          <div className="panel">
            <div className="panel-header"><h3>Selected Entity</h3></div>
            {selNode ? (
              <div className="p-3 space-y-2">
                <div className="text-sm muted">{selNode.type.toUpperCase()}: <strong>{selNode.label}</strong></div>
                <div className="stat-row">Risk Score: <strong>{selNode.risk_score != null ? selNode.risk_score : '—'}</strong></div>
                <div className="stat-row">Transactions: <strong>—</strong></div>
                <div className="stat-row">Connected Accounts: <strong>{counts.connected_accounts}</strong></div>
                <div className="stat-row">Connected Devices: <strong>{counts.connected_devices}</strong></div>
                <div className="stat-row">Connected Companies: <strong>{counts.connected_companies}</strong></div>
                <div className="stat-row">Connected Beneficiaries: <strong>{counts.connected_beneficiaries}</strong></div>

                <div className="mt-3">
                  <div className="subtitle">Evidence</div>
                  <ul className="list-style">
                    <li>✓ Shared device</li>
                    <li>✓ Shared beneficiary</li>
                    <li>✓ Cross-border activity</li>
                    <li>✓ Structuring detected</li>
                  </ul>
                </div>
              </div>
            ) : (
              <div className="p-3 muted">Select a node to see details and evidence.</div>
            )}
          </div>

          <div className="panel mt-3">
            <div className="panel-header"><h3>Network Metrics</h3></div>
            <div className="p-3">
              <div>Degree Centrality: <strong>{networkMetrics?.degree_centrality ?? '—'}</strong></div>
              <div>Betweenness: <strong>{networkMetrics?.betweenness ?? '—'}</strong></div>
              <div>Clustering Coefficient: <strong>{networkMetrics?.clustering_coefficient ?? '—'}</strong></div>
              <div>Connected Components: <strong>{networkMetrics?.connected_components ?? '—'}</strong></div>
            </div>
          </div>

        </div>
      </div>
    )
  }



  const renderPopulation = () => (
    <div className="panel">
      <div className="panel-header">
        <h2>Population</h2>
        <span className="chip">Customer segmentation</span>
      </div>
      <div className="donut-shell large-donut">
        <div className="donut-chart donut-chart-large"><span>Employees
        31%</span></div>
      </div>
    </div>
  )

  const renderBehavior = () => (
    <div className="panel">
      <div className="panel-header">
        <h2>Behavior</h2>
        <span className="chip">Time-of-day analysis</span>
      </div>
      <div className="heatmap-box">00:00–24:00 activity profile</div>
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

  import TransactionPage from './pages/TransactionIntelligence/TransactionPage'
import OverviewPage from './pages/Overview/OverviewPage'
import BehaviorPage from './pages/Behavior/BehaviorPage'
import PopulationPage from './pages/Population/PopulationPage'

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
