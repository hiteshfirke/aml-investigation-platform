import { useEffect, useState } from 'react'
import { getJSON } from '../../api'

const REFRESH_MS = 30000
const LABELS = {
  amounts: 'Amounts',
  hourly: 'Hourly rhythm',
  channel_mix: 'Channel mix',
  out_degree: 'Counterparties per sender',
  tx_per_account_day: 'Transactions per account per day',
}

export default function RealismCard({ timeWindow }) {
  const [report, setReport] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    const load = () => getJSON('/live/realism', { window: timeWindow })
      .then((data) => { setReport(data); setError('') })
      .catch((err) => setError(err.message))
    load()
    const timer = setInterval(load, REFRESH_MS)
    return () => clearInterval(timer)
  }, [timeWindow])

  const metrics = Object.entries(report?.metrics || {})
  return (
    <div className="panel">
      <div className="panel-header">
        <h2>Realism</h2>
        <span className="chip">{report?.overall != null ? `${report.overall} / 100 overall` : 'Not scored'}</span>
      </div>
      {error && <div className="text-sm text-rose-700">{error}</div>}
      {report && report.overall == null ? (
        <div className="text-sm text-slate-500">
          {report.note === 'profiles not built'
            ? 'Reference profiles are not built yet, so realism cannot be scored.'
            : 'No generated traffic in this window yet.'}
        </div>
      ) : (
        <div className="space-y-2">
          {metrics.map(([key, m]) => (
            <div key={key} className="flex items-center justify-between gap-4 text-sm text-slate-600">
              <span>{LABELS[key] || key.replaceAll('_', ' ')}</span>
              <span className={m.score >= 70 ? 'text-emerald-700' : 'text-amber-700'}>{m.score} / 100</span>
            </div>
          ))}
        </div>
      )}
      {report?.overall != null && report.note && <p className="mt-2 text-xs text-slate-500">{report.note}</p>}
    </div>
  )
}
