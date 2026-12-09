import React, { useEffect, useState } from 'react'
import { BANK_EMPTY, getJSON } from '../../api'

const WATCHLIST = [
  { label: 'Money mule rings', typology: 'money_mule' },
  { label: 'Circular transfers', typology: 'circular_transfer' },
  { label: 'Dormant account reactivation', typology: 'dormant_account_activation' },
  { label: 'Shell company pass-through', typology: 'shell_company' },
]

export default function OverviewPage({ timeWindow }) {
  const [error, setError] = useState('')
  const [summary, setSummary] = useState(null)
  const [activity, setActivity] = useState(null)
  const [cases, setCases] = useState(null)
  const [realism, setRealism] = useState(null)

  useEffect(() => {
    setError('')
    const params = { window: timeWindow }
    const load = (path, set) => getJSON(path, params).then(set).catch((err) => { set(null); setError(err.message) })
    load('/overview/summary', setSummary)
    load('/transactions/activity', setActivity)
    load('/investigation-cases', setCases)
    load('/live/realism', setRealism)
  }, [timeWindow])

  const s = summary || {}
  const metrics = [
    { label: 'Customers', value: s.customers },
    { label: 'Accounts', value: s.accounts },
    { label: 'Transactions', value: s.transactions },
    { label: 'Alerts', value: s.scenarios },
    { label: 'Devices', value: s.devices },
    { label: 'Sent by alerted accounts', value: s.suspicious_transaction_pct != null ? `${s.suspicious_transaction_pct}%` : null },
  ]
  const daily = activity?.daily || []
  const busiest = daily.reduce((max, d) => Math.max(max, d.count), 0) || 1
  const caseCount = (typology) => (cases ? cases.cases.filter((c) => c.typology === typology).length : null)
  const live = Boolean(s.transactions)

  return (
    <div className="space-y-6">
      {error && <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700" role="alert">Data unavailable: {error}</div>}
      {summary && !live && <div className="rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-600">{BANK_EMPTY}</div>}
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
            <h2>Live pipeline</h2>
            <span className="chip">{live ? 'Traffic in window' : 'No traffic'}</span>
          </div>
          <div className="flex flex-wrap gap-2 p-3">
            {[['Customers', s.customers], ['Accounts', s.accounts], ['Transactions', s.transactions], ['Alerts', s.scenarios], ['Cases', cases?.cases?.length]].map(([p, n]) => (
              <span key={p} className={n ? 'success-pill' : 'chip'}>{n ? '✓ ' : ''}{p}</span>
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
          <div className="panel-header"><h2>Realism notes</h2><span className="chip">Against reference profiles</span></div>
          <div className="note-list p-3">
            {realism?.overall != null ? (
              <>
                <div className="note-row">
                  <span className={`note-status ${realism.overall >= 70 ? 'ok' : ''}`}>{realism.overall}</span>
                  <span>Overall realism score out of 100 for the window.</span>
                </div>
                {realism.note && <div className="note-row"><span>{realism.note}</span></div>}
              </>
            ) : (
              <div className="note-row">
                <span>{realism?.note === 'profiles not built' ? 'Reference profiles are not built yet, so realism cannot be scored.' : 'No traffic in this window to score.'}</span>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
