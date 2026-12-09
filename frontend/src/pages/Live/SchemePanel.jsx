import { useEffect, useState } from 'react'
import { getJSON } from '../../api'

const REFRESH_MS = 30000
const when = (value) => (value ? String(value).replace('T', ' ').slice(0, 16) : '—')

// The answer key: planted schemes, each paired with the alerts raised on its accounts.
// Nothing is fetched or shown until the analyst turns the toggle on.
export default function SchemePanel({ reveal, onRevealChange }) {
  const [schemes, setSchemes] = useState([])
  const [error, setError] = useState('')

  useEffect(() => {
    setSchemes([])
    setError('')
    if (!reveal) return undefined
    let current = true  // a reply that lands after the toggle is turned off is dropped
    const load = () => getJSON('/live/schemes', { reveal: 'true' })
      .then((rows) => current && setSchemes(rows || []))
      .catch((err) => current && setError(err.message))
    load()
    const timer = setInterval(load, REFRESH_MS)
    return () => {
      current = false
      clearInterval(timer)
    }
  }, [reveal])

  return (
    <div className="panel">
      <div className="panel-header">
        <h2>Planted schemes</h2>
        <label className="flex items-center gap-2 text-sm font-medium text-slate-600">
          <input type="checkbox" checked={reveal} onChange={(event) => onRevealChange(event.target.checked)} />
          Show answer key
        </label>
      </div>
      {!reveal ? (
        <div className="text-sm text-slate-500">Hidden. The answer key shows what the AI planner planted, so turn it on only to check the agents.</div>
      ) : (
        <div className="space-y-2">
          {error && <div className="text-sm text-rose-700">{error}</div>}
          {!error && !schemes.length && <div className="text-sm text-slate-500">No schemes planted yet.</div>}
          {schemes.map((scheme) => (
            <details key={scheme.scheme_id} className="rounded border border-slate-200 p-2 text-sm">
              <summary className="flex cursor-pointer flex-wrap items-center justify-between gap-2">
                <span className="font-medium">{(scheme.typology || 'unknown').replaceAll('_', ' ')} · {scheme.scheme_id}</span>
                <span className="text-xs text-slate-500">{scheme.source} · {scheme.status} · {when(scheme.start_bank)}</span>
                <span className={`delta ${scheme.alert_ids.length ? 'green' : 'amber'}`}>
                  {scheme.alert_ids.length ? `Alerted: ${scheme.alert_ids.join(', ')}` : 'Not alerted yet'}
                </span>
              </summary>
              {scheme.plan_text && <p className="mt-2 whitespace-pre-line text-xs text-slate-600">{scheme.plan_text}</p>}
            </details>
          ))}
        </div>
      )}
    </div>
  )
}
