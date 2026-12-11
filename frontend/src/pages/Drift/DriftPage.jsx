import { useEffect, useState } from 'react'
import { getJSON, inr } from '../../api'

const pct = (value) => `${(value * 100).toFixed(1)}%`

const DRIFT_METRICS = [
  ['transactions', 'Transactions', (v) => v.toLocaleString()],
  ['transactions_per_day', 'Transactions / day', (v) => v.toFixed(1)],
  ['mean_amount', 'Mean amount', (v) => inr.format(v)],
  ['median_amount', 'Median amount', (v) => inr.format(v)],
  ['night_share', 'Night-time share (22:00–06:00)', pct],
  ['top_channel', 'Top channel', (v) => v],
  ['top_channel_share', 'Top channel share', pct],
  ['cross_border_share', 'Cross-border share', pct],
  ['device_sharing_fraction', 'Devices shared across customers', pct],
]

export default function DriftPage({ timeWindow, empty }) {
  const [periods, setPeriods] = useState([])
  const [selectedPeriod, setSelectedPeriod] = useState('')
  const [shiftsOnly, setShiftsOnly] = useState(false)
  const [detail, setDetail] = useState(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    setError('')
    getJSON('/drift/periods', { window: timeWindow })
      .then((data) => {
        if (cancelled) return
        const list = data.periods || []
        setPeriods(list)
        const latestActive = [...list].reverse().find((p) => p.transactions > 0) || list[list.length - 1]
        setSelectedPeriod((prev) => (list.some((p) => p.id === prev) ? prev : (latestActive?.id || '')))
      })
      .catch((err) => {
        if (!cancelled) {
          setPeriods([])
          setError(err.message)
        }
      })
    return () => { cancelled = true }
  }, [timeWindow])

  useEffect(() => {
    if (!selectedPeriod) {
      setDetail(null)
      return undefined
    }
    let cancelled = false
    setDetailLoading(true)
    const params = { window: timeWindow, period: selectedPeriod }
    Promise.all([
      getJSON('/drift/amounts', params),
      getJSON('/drift/channels', params),
      getJSON('/drift/international', params),
      getJSON('/drift/device-sharing', params),
    ])
      .then(([amounts, channels, international, deviceSharing]) => {
        if (cancelled) return
        setDetail({
          amount: amounts.amounts?.[0] || null,
          channels: channels.channels?.[0] || {},
          internationalRatio: international.international_ratio ?? 0,
          deviceSharingFraction: deviceSharing.device_sharing_fraction ?? 0,
        })
      })
      .catch((err) => !cancelled && setError(err.message))
      .finally(() => !cancelled && setDetailLoading(false))
    return () => { cancelled = true }
  }, [timeWindow, selectedPeriod])

  const hasTraffic = periods.some((period) => period.transactions)
  const visibleMetrics = shiftsOnly
    ? DRIFT_METRICS.filter(([key]) => {
        const base = periods[0]?.[key]
        return periods.some((p, i) => i > 0 && typeof p[key] === 'number' && typeof base === 'number' && base !== 0
          && Math.abs(((p[key] - base) / Math.abs(base)) * 100) >= 20)
      })
    : DRIFT_METRICS

  const channelEntries = Object.entries(detail?.channels || {})
    .filter(([k]) => k !== 'period')
    .sort((a, b) => b[1] - a[1])

  return (
    <div className="space-y-6">
      <div className="panel">
        <div className="panel-header">
          <div>
            <h2>Concept Drift</h2>
            <p className="mt-1 text-sm text-slate-500">Click any bank day column or choose a period to inspect its channel mix and tail amounts.</p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-2 text-xs font-medium text-slate-600 cursor-pointer">
              <input type="checkbox" checked={shiftsOnly} onChange={(e) => setShiftsOnly(e.target.checked)} />
              20%+ shifts only
            </label>
            {periods.length > 0 && (
              <select
                className="input"
                value={selectedPeriod}
                onChange={(e) => setSelectedPeriod(e.target.value)}
                aria-label="Inspect drift period"
              >
                {periods.map((p) => (
                  <option key={p.id} value={p.id}>Day {p.start_day}: {p.label}</option>
                ))}
              </select>
            )}
            <span className="chip">{periods.length} periods</span>
          </div>
        </div>

        {error && <div className="mx-4 mb-4 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700" role="alert">Data unavailable: {error}</div>}

        <div className="p-4 space-y-4">
          {hasTraffic ? (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-slate-500">
                    <th className="p-2">Metric</th>
                    {periods.map((period) => {
                      const active = period.id === selectedPeriod
                      return (
                        <th key={period.id} className="p-2">
                          <button
                            type="button"
                            onClick={() => setSelectedPeriod(period.id)}
                            aria-pressed={active}
                            className={`rounded-lg px-2 py-1 text-left transition cursor-pointer ${active ? 'bg-blue-50 text-blue-700 ring-1 ring-blue-200' : 'hover:bg-slate-50'}`}
                          >
                            <div className="font-medium">{period.label}</div>
                            <div className="text-xs font-normal">Bank day {period.start_day}</div>
                          </button>
                        </th>
                      )
                    })}
                  </tr>
                </thead>
                <tbody>
                  {visibleMetrics.map(([key, label, format]) => {
                    const base = periods[0]?.[key]
                    return (
                      <tr key={key} className="border-t border-slate-200">
                        <td className="p-2 text-slate-600">{label}</td>
                        {periods.map((period, index) => {
                          const value = period[key]
                          const change = index > 0 && typeof value === 'number' && typeof base === 'number' && base !== 0
                            ? Math.round(((value - base) / Math.abs(base)) * 100) : null
                          return (
                            <td key={period.id} className={`p-2 ${period.id === selectedPeriod ? 'bg-blue-50/40 font-medium' : ''}`}>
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
                  {!visibleMetrics.length && (
                    <tr><td colSpan={periods.length + 1} className="p-4 text-center text-slate-500">No metrics shifted by 20% or more across days yet.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          ) : <div className="text-slate-500">{empty}</div>}
        </div>
      </div>

      {selectedPeriod && (
        <div className="panel">
          <div className="panel-header">
            <h3>Period breakdown · {selectedPeriod}</h3>
            <span className="chip">{detailLoading ? 'Loading…' : `${(detail?.amount?.count ?? 0).toLocaleString()} transactions`}</span>
          </div>
          {detail && (
            <div className="grid gap-6 p-4 lg:grid-cols-2">
              <div className="space-y-3">
                <div className="grid gap-3 sm:grid-cols-3">
                  <div className="rounded-lg bg-slate-50 p-3">
                    <div className="text-xs text-slate-500">Mean amount</div>
                    <div className="text-base font-semibold">{inr.format(detail.amount?.mean ?? 0)}</div>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-3">
                    <div className="text-xs text-slate-500">Median amount</div>
                    <div className="text-base font-semibold">{inr.format(detail.amount?.median ?? 0)}</div>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-3">
                    <div className="text-xs text-slate-500">95th percentile</div>
                    <div className="text-base font-semibold">{inr.format(detail.amount?.p95 ?? 0)}</div>
                  </div>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="rounded-lg border border-slate-200 p-3">
                    <div className="text-xs text-slate-500">International share</div>
                    <div className="text-lg font-semibold">{pct(detail.internationalRatio)}</div>
                  </div>
                  <div className="rounded-lg border border-slate-200 p-3">
                    <div className="text-xs text-slate-500">Device sharing fraction</div>
                    <div className="text-lg font-semibold">{pct(detail.deviceSharingFraction)}</div>
                  </div>
                </div>
              </div>

              <div>
                <h4 className="mb-3 text-sm font-semibold text-slate-700">Channel mix</h4>
                {channelEntries.length ? (
                  <div className="space-y-2">
                    {channelEntries.map(([channel, share]) => (
                      <div key={channel} className="flex items-center gap-3 text-sm">
                        <span className="w-24 font-medium text-slate-700">{channel}</span>
                        <div className="h-3 flex-1 overflow-hidden rounded bg-slate-100">
                          <div className="h-full bg-blue-500" style={{ width: `${Math.round(share * 100)}%` }} />
                        </div>
                        <span className="w-16 text-right text-slate-600">{pct(share)}</span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-sm text-slate-500">No channel traffic recorded on this bank day.</p>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
