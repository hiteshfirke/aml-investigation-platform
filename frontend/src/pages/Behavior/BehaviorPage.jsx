import React, { useEffect, useState } from 'react'
import HourlyHeatmap from './HourlyHeatmap'
import DeviceDistribution from './DeviceDistribution'
import BeneficiaryGrowth from './BeneficiaryGrowth'
import CustomerComparison from './CustomerComparison'

export default function BehaviorPage() {
  const [hourly, setHourly] = useState(null)
  const [devices, setDevices] = useState(null)
  const [beneficiaries, setBeneficiaries] = useState(null)
  const [comparison, setComparison] = useState(null)

  useEffect(() => {
    fetch('/behavior_hourly.json').then((r) => r.json()).then(setHourly).catch(() => {})
    fetch('/behavior_device_distribution.json').then((r) => r.json()).then(setDevices).catch(() => {})
    fetch('/behavior_beneficiary_growth.json').then((r) => r.json()).then(setBeneficiaries).catch(() => {})
    fetch('/behavior_customer_comparison.json').then((r) => r.json()).then(setComparison).catch(() => {})
  }, [])

  return (
    <div className="space-y-6">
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
