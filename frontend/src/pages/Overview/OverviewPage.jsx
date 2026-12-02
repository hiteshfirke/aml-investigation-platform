import React, { useEffect, useState } from 'react'

const API_BASE = '/api'

const WATCHLIST = [
  { label: 'Money mule rings', typology: 'money_mule' },
  { label: 'Circular transfers', typology: 'circular_transfer' },
  { label: 'Dormant account reactivation', typology: 'dormant_account_activation' },
  { label: 'Shell company pass-through', typology: 'shell_company' },
]

async function getJson(url) {
  const res = await fetch(url)
  if (!res.ok) throw new Error(`${url.split('?')[0]} returned ${res.status}`)
  return res.json()
}

export default function OverviewPage({ simId = '' }) {
  const [error, setError] = useState('')
  const [summary, setSummary] = useState(null)
  const [activity, setActivity] = useState(null)
  const [cases, setCases] = useState(null)
  const [validation, setValidation] = useState(null)

  useEffect(() => {
    setError('')
    if (!simId) return
    const query = `?sim_id=${encodeURIComponent(simId)}`
    const load = (url, set) => getJson(url).then(set).catch((err) => { set(null); setError(err.message) })
    load(`${API_BASE}/overview/summary${query}`, setSummary)
    load(`${API_BASE}/transactions/activity${query}`, setActivity)
    load(`${API_BASE}/simulations/${encodeURIComponent(simId)}/investigation-cases`, setCases)
    load(`${API_BASE}/validation/summary${query}`, setValidation)
  }, [simId])

  const s = summary || {}
  const metrics = [
    { label: 'Customers', value: s.customers },
    { label: 'Accounts', value: s.accounts },
    { label: 'Transactions', value: s.transactions },
    { label: 'Companies', value: s.companies },
    { label: 'Devices', value: s.devices },
    { label: 'Injected suspicious', value: s.suspicious_transaction_pct != null ? `${s.suspicious_transaction_pct}%` : null },
  ]
  const daily = activity?.daily || []
  const busiest = daily.reduce((max, d) => Math.max(max, d.count), 0) || 1
  const caseCount = (typology) => (cases ? cases.cases.filter((c) => c.typology === typology).length : null)
  const failed = (validation?.total ?? 0) - (validation?.passed ?? 0)

  return (
    <div className="space-y-6">
      {error && <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700" role="alert">Data unavailable: {error}</div>}
      {!simId && <div className="rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-600">No simulation selected. Use “Generate Transactions” to create one.</div>}
      <div className="grid gap-4 md:grid-cols-3 xl:grid-cols-6">
        {metrics.map((m) => (
          <div key={m.label} className="metric-card">
            <div className="metric-header"><span>{m.label}</span></div>
            <div className="metric-value">{m.value == null ? '—' : typeof m.value === 'number' ? m.value.toLocaleString() : m.value}</div>
          </div>
        ))}
      </div>

      <div className="grid gap-6 xl:grid-cols-[0.9fr_1.8fr]">
        <div className="panel">
          <div className="panel-header">
            <h2>Simulation pipeline</h2>
            <span className="chip">{validation ? (validation.checks_passed ? 'Validated' : `${failed} check(s) failing`) : '—'}</span>
          </div>
          <div className="flex flex-wrap gap-2 p-3">
            {['Customers', 'Accounts', 'Companies', 'Transactions', 'Scenarios', 'Drift', 'Validation'].map((p) => (
              <span key={p} className={summary ? 'success-pill' : 'chip'}>{summary ? '✓ ' : ''}{p}</span>
            ))}
          </div>
        </div>

        <div className="panel">
          <div className="panel-header"><h2>Transaction activity</h2><span className="chip">{daily.length ? `${daily.length} days` : 'Daily volume'}</span></div>
          <div className="line-chart p-4" role="img" aria-label={daily.length ? `Daily transactions from ${daily[0].day} to ${daily[daily.length - 1].day}, busiest day ${busiest.toLocaleString()}` : 'No activity data'}>
            {daily.map((d) => (
              <div key={d.day} className="bar-group" title={`${d.day}: ${d.count.toLocaleString()} transactions`}>
                <div className="bar" style={{ height: `${Math.round((d.count / busiest) * 100)}%` }} />
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="grid gap-6 xl:grid-cols-[1.3fr_0.9fr]">
        <div className="panel">
          <div className="panel-header"><h2>Detected patterns</h2><span className="chip">Investigation cases</span></div>
          <div className="space-y-3 p-3">
            {WATCHLIST.map((w) => (
              <div key={w.typology} className="watch-row">
                <div><div className="watch-name">{w.label}</div><div className="watch-subtitle">cases detected</div></div>
                <span className="count-badge">{caseCount(w.typology) ?? '—'}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="panel">
          <div className="panel-header"><h2>Validation notes</h2><span className="chip">Operational checks</span></div>
          <div className="note-list p-3">
            {validation ? (
              <>
                <div className="note-row">
                  <span className={`note-status ${validation.checks_passed ? 'ok' : ''}`}>{validation.checks_passed ? 'OK' : 'WARN'}</span>
                  <span>{validation.passed} of {validation.total} validation checks passed.</span>
                </div>
                <div className="note-row">
                  <span className="note-status">{validation.validation_score}%</span>
                  <span>Checks passed · {validation.data_quality.missing_values_pct}% required values missing · {validation.data_quality.duplicate_rows} duplicate keys</span>
                </div>
              </>
            ) : <div className="note-row"><span>Validation results unavailable.</span></div>}
          </div>
        </div>
      </div>
    </div>
  )
}
