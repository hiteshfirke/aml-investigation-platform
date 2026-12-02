import React, { useEffect, useState } from 'react'
import HourlyHeatmap from './HourlyHeatmap'
import DeviceDistribution from './DeviceDistribution'
import BeneficiaryGrowth from './BeneficiaryGrowth'
import CustomerComparison from './CustomerComparison'

const API_BASE = '/api'

export default function BehaviorPage({ simId = '' }) {
  const [error, setError] = useState('')
  const [hourly, setHourly] = useState(null)
  const [devices, setDevices] = useState(null)
  const [beneficiaries, setBeneficiaries] = useState(null)
  const [comparison, setComparison] = useState(null)

  useEffect(() => {
    setError('')
    const loadHourly = async () => {
      try {
        const res = await fetch(`${API_BASE}/behavior/hourly${simId ? `?sim_id=${encodeURIComponent(simId)}` : ''}`)
        if (!res.ok) throw new Error('hourly api unavailable')
        setHourly(await res.json())
      } catch (err) {
        setHourly(null)
        setError(err.message)
      }
    }

    const loadDevices = async () => {
      try {
        const res = await fetch(`${API_BASE}/behavior/device-distribution${simId ? `?sim_id=${encodeURIComponent(simId)}` : ''}`)
        if (!res.ok) throw new Error('device api unavailable')
        setDevices(await res.json())
      } catch (err) {
        setDevices(null)
        setError(err.message)
      }
    }

    const loadBeneficiaries = async () => {
      try {
        const res = await fetch(`${API_BASE}/behavior/beneficiary-growth${simId ? `?sim_id=${encodeURIComponent(simId)}` : ''}`)
        if (!res.ok) throw new Error('beneficiary api unavailable')
        setBeneficiaries(await res.json())
      } catch (err) {
        setBeneficiaries(null)
        setError(err.message)
      }
    }

    const loadComparison = async () => {
      try {
        const res = await fetch(`${API_BASE}/behavior/customer-comparison?groupA=students&groupB=employees${simId ? `&sim_id=${encodeURIComponent(simId)}` : ''}`)
        if (!res.ok) throw new Error('comparison api unavailable')
        setComparison(await res.json())
      } catch (err) {
        setComparison(null)
        setError(err.message)
      }
    }

    loadHourly()
    loadDevices()
    loadBeneficiaries()
    loadComparison()
  }, [simId])

  return (
    <div className="space-y-6">
      {error && <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700" role="alert">Data unavailable: {error}</div>}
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
