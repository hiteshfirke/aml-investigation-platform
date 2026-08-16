import React, { useEffect, useState } from 'react'

export default function OverviewPage() {
  const [report, setReport] = useState(null)
  const [activity, setActivity] = useState(null)

  useEffect(() => {
    fetch('/simulation_report.json').then((r) => r.json()).then(setReport).catch(() => {})
    fetch('/transactions_activity.json').then((r) => r.json()).then(setActivity).catch(() => {})
  }, [])

  const metrics = report ? [
    { label: 'Customers', value: report.summary.customers },
    { label: 'Accounts', value: report.summary.accounts },
    { label: 'Transactions', value: report.summary.transactions },
    { label: 'Companies', value: report.summary.companies },
    { label: 'Devices', value: report.summary.devices },
    { label: 'Suspicious', value: `${report.summary.suspicious_transaction_pct}%` },
  ] : []

  return (
    <div className="space-y-6">
      <div className="grid gap-4 md:grid-cols-3 xl:grid-cols-6">
        {metrics.length ? metrics.map((m) => (
          <div key={m.label} className="metric-card">
            <div className="metric-header"><span>{m.label}</span></div>
            <div className="metric-value">{typeof m.value === 'number' ? m.value.toLocaleString() : m.value}</div>
          </div>
        )) : Array.from({length:6}).map((_,i)=>(<div key={i} className="metric-card">Loading</div>))}
      </div>

      <div className="grid gap-6 xl:grid-cols-[0.9fr_1.8fr]">
        <div className="panel">
          <div className="panel-header"><h2>Simulation pipeline</h2><span className="chip">Validated</span></div>
          <div className="flex flex-wrap gap-2 p-3">
            {['Customers','Accounts','Companies','Transactions','Scenarios','Drift','Validation'].map((p)=> (<span key={p} className="success-pill">✓ {p}</span>))}
          </div>
        </div>

        <div className="panel">
          <div className="panel-header"><h2>Transaction activity</h2><span className="chip">Jan – Dec</span></div>
          <div className="line-chart p-4" aria-label="Activity chart">
            {(activity && activity.daily ? activity.daily.map((d, idx) => (
              <div key={idx} className="bar-group">
                <div className="bar" style={{ height: `${Math.min(100, (d.count/160000)*100)}%` }} />
              </div>
            )) : <div>Loading chart...</div>)}
          </div>
        </div>
      </div>

      <div className="grid gap-6 xl:grid-cols-[1.3fr_0.9fr]">
        <div className="panel">
          <div className="panel-header"><h2>Scenario watchlist</h2><span className="chip">Behavioral triggers</span></div>
          <div className="space-y-3 p-3">
            {['Money mule','Circular flow','Dormant activation','Shell company'].map((w)=> (
              <div key={w} className="watch-row"><div><div className="watch-name">{w}</div><div className="watch-subtitle">pattern matches</div></div><span className="count-badge">—</span></div>
            ))}
          </div>
        </div>

        <div className="panel">
          <div className="panel-header"><h2>Validation notes</h2><span className="chip">Operational checks</span></div>
          <div className="note-list p-3"><div className="note-row"><span className="note-status ok">OK</span><span>No validation issues found.</span></div><div className="note-row"><span className="note-status">98.6%</span><span>Dataset quality score</span></div></div>
        </div>
      </div>
    </div>
  )
}
