import { useEffect, useState } from 'react'
import { getJSON } from '../../api'

const REFRESH_MS = 30000

export default function Scorecard({ timeWindow }) {
  const [card, setCard] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    const load = () => getJSON('/live/scorecard', { window: timeWindow })
      .then((data) => { setCard(data); setError('') })
      .catch((err) => setError(err.message))
    load()
    const timer = setInterval(load, REFRESH_MS)
    return () => clearInterval(timer)
  }, [timeWindow])

  const agents = Object.entries(card?.agents || {})
  const reasons = card?.decision_recall_by_reason || {}
  const recall = (key, label) => reasons[key] ? `${label} ${reasons[key].caught}/${reasons[key].positives}` : null
  const byReason = [recall('scheme_account', 'scheme accounts'), recall('sanctions_exposure', 'sanctions exposures')].filter(Boolean)
  return (
    <div className="panel">
      <div className="panel-header">
        <h2>Detection scorecard</h2>
        <span className="chip">{card ? `Caught ${card.schemes.caught} of ${card.schemes.planned} schemes` : '—'}</span>
      </div>
      {error && <div className="text-sm text-rose-700">{error}</div>}
      {card && !card.accounts ? <div className="text-sm text-slate-500">No scored accounts in this window yet.</div> : (
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-slate-500"><th className="p-2">Agent</th><th className="p-2">Precision</th><th className="p-2">Recall</th><th className="p-2">F1</th></tr>
          </thead>
          <tbody>
            {agents.map(([name, m]) => (
              <tr key={name} className="border-t border-slate-200">
                <td className="p-2 capitalize">{name}</td>
                <td className="p-2">{m.precision.toFixed(3)}</td>
                <td className="p-2">{m.recall.toFixed(3)}</td>
                <td className="p-2 font-medium">{m.f1.toFixed(3)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {card && byReason.length > 0 && <p className="mt-2 text-sm">Decision alerts: {byReason.join(' · ')}</p>}
      {card && <p className="mt-2 text-xs text-slate-500">{card.positives.toLocaleString()} labelled of {card.accounts.toLocaleString()} active accounts; a scheme counts as caught when one of its accounts reaches High after the scheme started.</p>}
    </div>
  )
}
