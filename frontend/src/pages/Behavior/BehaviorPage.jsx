import React, { useEffect, useState } from 'react'
import HourlyHeatmap from './HourlyHeatmap'
import DeviceDistribution from './DeviceDistribution'
import BeneficiaryGrowth from './BeneficiaryGrowth'
import CustomerComparison from './CustomerComparison'
import { getJSON } from '../../api'

export default function BehaviorPage({ timeWindow, empty: emptyMessage }) {
  const [error, setError] = useState('')
  const [hourly, setHourly] = useState(null)
  const [devices, setDevices] = useState(null)
  const [beneficiaries, setBeneficiaries] = useState(null)
  const [comparison, setComparison] = useState(null)

  useEffect(() => {
    setError('')
    const load = (path, set, params = {}) => getJSON(path, { window: timeWindow, ...params })
      .then(set).catch((err) => { set(null); setError(err.message) })
    load('/behavior/hourly', setHourly)
    load('/behavior/device-distribution', setDevices)
    load('/behavior/beneficiary-growth', setBeneficiaries)
    load('/behavior/customer-comparison', setComparison, { groupA: 'students', groupB: 'employees' })
  }, [timeWindow])

  const empty = hourly && !(hourly.hours || []).some((h) => h.count)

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
        <div className="panel-header"><h3>Customer behavior comparison</h3><span className="chip">Students vs Employees</span></div>
        <CustomerComparison comparison={comparison} />
      </div>
    </div>
  )
}
