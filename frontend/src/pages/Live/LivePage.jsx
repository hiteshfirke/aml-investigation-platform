import { useCallback, useEffect, useState } from 'react'
import { getJSON, openLiveStream, putJSON } from '../../api'
import ControlPanel from './ControlPanel'
import LiveFeed from './LiveFeed'
import AlertStream from './AlertStream'
import Scorecard from './Scorecard'
import RealismCard from './RealismCard'
import SchemePanel from './SchemePanel'

const MAX_ALERTS = 50
const when = (value) => (value ? String(value).replace('T', ' ').slice(0, 19) : '—')

export default function LivePage({ timeWindow, reveal, onRevealChange }) {
  const [control, setControl] = useState(null)
  const [tick, setTick] = useState(null)
  const [alerts, setAlerts] = useState([])
  const [error, setError] = useState('')

  useEffect(() => {
    getJSON('/live/control').then(setControl).catch((err) => setError(err.message))
    getJSON('/live/alerts', { limit: MAX_ALERTS }).then((rows) => setAlerts(rows || [])).catch(() => setAlerts([]))
    return openLiveStream(setTick, (alert) => setAlerts((rows) => [alert, ...rows.filter((row) => row.alert_id !== alert.alert_id)].slice(0, MAX_ALERTS)))
  }, [])

  const update = useCallback(async (changes) => {
    setError('')
    try {
      setControl(await putJSON('/live/control', changes))
    } catch (err) {
      setError(err.message)
    }
  }, [])

  const status = tick?.bank_status || control?.status || {}
  const paused = !control?.running || status.state === 'paused'
  const lag = tick?.worker_lag_s
  const planner = tick?.planner || status.planner

  return (
    <div className="space-y-6">
      {error && <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">Live bank unavailable: {error}</div>}
      <div className="live-status">
        <span className={`header-pill ${paused ? '' : 'success'}`}>{control?.running ? (status.state === 'paused' ? 'Paused' : 'Running') : 'Stopped'}</span>
        {status.paused_reason && <span className="header-pill warn">Paused: {status.paused_reason.replaceAll('_', ' ')}</span>}
        <span className="header-pill">Bank time {when(tick?.bank_time || control?.bank_time)}</span>
        <span className="header-pill">{tick ? `${tick.tps.toLocaleString()} tx/s` : '— tx/s'}</span>
        <span className="header-pill">Worker lag {lag == null ? '—' : `${Math.round(lag)} s`}</span>
        <span className={`header-pill ${planner === 'online' ? 'success' : ''}`}>AI planner {planner || 'unknown'}</span>
      </div>

      <ControlPanel control={control} onChange={update} />

      <div className="grid gap-6 xl:grid-cols-[1.4fr_1fr]">
        <LiveFeed tick={tick} running={Boolean(control?.running)} />
        <AlertStream alerts={alerts} />
      </div>

      <div className="grid gap-6 xl:grid-cols-2">
        <Scorecard timeWindow={timeWindow} />
        <RealismCard timeWindow={timeWindow} />
      </div>

      <SchemePanel reveal={reveal} onRevealChange={onRevealChange} />
    </div>
  )
}
