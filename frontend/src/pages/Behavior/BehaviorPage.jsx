import React, { useEffect, useState } from 'react'
import HourlyHeatmap from './HourlyHeatmap'
import DeviceDistribution from './DeviceDistribution'
import BeneficiaryGrowth from './BeneficiaryGrowth'
import CustomerComparison from './CustomerComparison'
import { getJSON } from '../../api'

const CUSTOMER_GROUPS = [
  ['student', 'Student'],
  ['employee', 'Employee'],
  ['business_owner', 'Business Owner'],
  ['self_employed', 'Self-Employed'],
  ['retired', 'Retired'],
  ['small_business', 'Small Business'],
  ['high_net_worth', 'High Net Worth'],
]

export default function BehaviorPage({ timeWindow, empty: emptyMessage }) {
  const [error, setError] = useState('')
  const [hourly, setHourly] = useState(null)
  const [devices, setDevices] = useState(null)
  const [beneficiaries, setBeneficiaries] = useState(null)
  const [comparison, setComparison] = useState(null)
  const [groupA, setGroupA] = useState('student')
  const [groupB, setGroupB] = useState('employee')

  useEffect(() => {
    setError('')
    const load = (path, set, params = {}) => getJSON(path, { window: timeWindow, ...params })
      .then(set).catch((err) => { set(null); setError(err.message) })
    load('/behavior/hourly', setHourly)
    load('/behavior/device-distribution', setDevices)
    load('/behavior/beneficiary-growth', setBeneficiaries)
  }, [timeWindow])

  useEffect(() => {
    let cancelled = false
    getJSON('/behavior/customer-comparison', { window: timeWindow, groupA, groupB })
      .then((data) => !cancelled && setComparison(data))
      .catch((err) => {
        if (!cancelled) {
          setComparison(null)
          setError(err.message)
        }
      })
    return () => { cancelled = true }
  }, [timeWindow, groupA, groupB])

  const empty = hourly && !(hourly.hours || []).some((h) => h.count)
  const labelOf = (id) => CUSTOMER_GROUPS.find(([k]) => k === id)?.[1] || id

  return (
    <div className="space-y-6">
      {error && <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700" role="alert">Data unavailable: {error}</div>}
      {empty && <div className="rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-600">{emptyMessage}</div>}
      <div className="panel">
        <div className="panel-header"><h2>Behavior Analytics</h2><span className="chip">Time-of-day, devices, beneficiaries</span></div>
      </div>

      <div className="grid gap-6 xl:grid-cols-[1.2fr_0.8fr]">
        <div className="panel">
          <div className="panel-header"><h3>Time-of-day activity</h3><span className="chip">Heatmap</span></div>
          <HourlyHeatmap hourly={hourly} />
        </div>

        <div className="space-y-6">
          <div className="panel">
            <div className="panel-header"><h3>Device distribution</h3></div>
            <DeviceDistribution data={devices} />
          </div>

          <div className="panel">
            <div className="panel-header"><h3>Beneficiary growth</h3></div>
            <BeneficiaryGrowth data={beneficiaries} />
          </div>
        </div>
      </div>

      <div className="panel">
        <div className="panel-header">
          <div>
            <h3>Customer behavior comparison</h3>
            <span className="chip">{labelOf(groupA)} vs {labelOf(groupB)}</span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select className="input" value={groupA} onChange={(e) => setGroupA(e.target.value)} aria-label="Comparison group A">
              {CUSTOMER_GROUPS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
            <button
              type="button"
              className="secondary-btn"
              onClick={() => { setGroupA(groupB); setGroupB(groupA) }}
              aria-label="Swap comparison groups"
            >
              Swap
            </button>
            <select className="input" value={groupB} onChange={(e) => setGroupB(e.target.value)} aria-label="Comparison group B">
              {CUSTOMER_GROUPS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </div>
        </div>
        <CustomerComparison comparison={comparison} />
      </div>
    </div>
  )
}
