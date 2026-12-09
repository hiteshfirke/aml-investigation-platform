const tone = { HIGH: 'rose', MEDIUM: 'amber', LOW: 'blue' }

export default function AlertStream({ alerts }) {
  return (
    <div className="panel">
      <div className="panel-header">
        <h2>Alerts</h2>
        <span className="chip">{alerts.length} recent</span>
      </div>
      {alerts.length ? (
        <div className="live-list space-y-2">
          {alerts.map((alert) => (
            <div key={alert.alert_id} className="flex items-center justify-between gap-3 rounded border border-slate-200 p-2 text-sm">
              <div>
                <div className="font-medium">{alert.account_id}</div>
                <div className="text-xs text-slate-500">{alert.alert_id} · first seen {String(alert.first_seen_bank).replace('T', ' ').slice(0, 16)}</div>
              </div>
              <span className={`delta ${tone[alert.risk_level] || 'blue'}`}>
                {alert.risk_level} {alert.probability != null ? `${Math.round(alert.probability * 100)}%` : ''}
              </span>
            </div>
          ))}
        </div>
      ) : <div className="text-sm text-slate-500">No open alerts yet. Raise the level to plant more schemes.</div>}
    </div>
  )
}
