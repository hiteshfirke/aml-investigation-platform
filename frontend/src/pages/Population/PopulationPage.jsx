import React, { useEffect, useState } from 'react'
import CustomerSegmentation from './CustomerSegmentation'
import IncomeHistogram from './IncomeHistogram'
import AgeDistribution from './AgeDistribution'
import GeographyMap from './GeographyMap'
import AccountDistribution from './AccountDistribution'

const API_BASE = '/api'

export default function PopulationPage({ simId = '' }){
  const [error, setError] = useState('')
  const [types, setTypes] = useState(null)
  const [income, setIncome] = useState(null)
  const [age, setAge] = useState(null)
  const [geo, setGeo] = useState(null)
  const [accounts, setAccounts] = useState(null)

  useEffect(()=>{
    setError('')
    const loadTypes = async () => {
      try {
        const res = await fetch(`${API_BASE}/population/customer-types${simId ? `?sim_id=${encodeURIComponent(simId)}` : ''}`)
        if (!res.ok) throw new Error('customer-types unavailable')
        setTypes(await res.json())
      } catch (err) {
        setTypes(null)
        setError(err.message)
      }
    }

    const loadIncome = async () => {
      try {
        const res = await fetch(`${API_BASE}/population/income-distribution${simId ? `?sim_id=${encodeURIComponent(simId)}` : ''}`)
        if (!res.ok) throw new Error('income unavailable')
        setIncome(await res.json())
      } catch (err) {
        setIncome(null)
        setError(err.message)
      }
    }

    const loadAge = async () => {
      try {
        const res = await fetch(`${API_BASE}/population/age-distribution${simId ? `?sim_id=${encodeURIComponent(simId)}` : ''}`)
        if (!res.ok) throw new Error('age unavailable')
        setAge(await res.json())
      } catch (err) {
        setAge(null)
        setError(err.message)
      }
    }

    const loadGeo = async () => {
      try {
        const res = await fetch(`${API_BASE}/population/geography${simId ? `?sim_id=${encodeURIComponent(simId)}` : ''}`)
        if (!res.ok) throw new Error('geography unavailable')
        setGeo(await res.json())
      } catch (err) {
        setGeo(null)
        setError(err.message)
      }
    }

    const loadAccounts = async () => {
      try {
        const res = await fetch(`${API_BASE}/population/customer-types${simId ? `?sim_id=${encodeURIComponent(simId)}` : ''}`)
        if (!res.ok) throw new Error('account distribution unavailable')
        const data = await res.json()
        setAccounts({ accounts: data.breakdown?.map((b) => ({ type: b.type, count: b.count })) || [] })
      } catch (err) {
        setAccounts(null)
        setError(err.message)
      }
    }

    loadTypes()
    loadIncome()
    loadAge()
    loadGeo()
    loadAccounts()
  },[simId])

  return (
    <div className="space-y-6">
      {error && <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700" role="alert">Data unavailable: {error}</div>}
      <div className="panel">
        <div className="panel-header"><h2>Population</h2><span className="chip">Validate synthetic population</span></div>
      </div>

      <div className="grid gap-6 xl:grid-cols-[0.9fr_1.1fr]">
        <div className="panel">
          <div className="panel-header"><h3>Customer segmentation</h3></div>
          <CustomerSegmentation data={types} />
        </div>

        <div className="panel">
          <div className="panel-header"><h3>Income distribution</h3></div>
          <IncomeHistogram data={income} />
        </div>
      </div>

      <div className="grid gap-6 xl:grid-cols-[0.9fr_1.1fr]">
        <div className="panel">
          <div className="panel-header"><h3>Age distribution</h3></div>
          <AgeDistribution data={age} />
        </div>

        <div className="panel">
          <div className="panel-header"><h3>Geographic distribution</h3></div>
          <GeographyMap data={geo} />
        </div>
      </div>

      <div className="panel">
        <div className="panel-header"><h3>Account distribution</h3></div>
        <AccountDistribution data={accounts} />
      </div>
    </div>
  )
}
