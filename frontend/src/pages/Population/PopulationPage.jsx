import React, { useEffect, useState } from 'react'
import CustomerSegmentation from './CustomerSegmentation'
import IncomeHistogram from './IncomeHistogram'
import AgeDistribution from './AgeDistribution'
import GeographyMap from './GeographyMap'
import AccountDistribution from './AccountDistribution'

const API_BASE = '/api'

export default function PopulationPage({ simId = '' }){
  const [types, setTypes] = useState(null)
  const [income, setIncome] = useState(null)
  const [age, setAge] = useState(null)
  const [geo, setGeo] = useState(null)
  const [accounts, setAccounts] = useState(null)

  useEffect(()=>{
    const loadTypes = async () => {
      try {
        const res = await fetch(`${API_BASE}/population/customer-types${simId ? `?sim_id=${encodeURIComponent(simId)}` : ''}`)
        if (!res.ok) throw new Error('customer-types unavailable')
        setTypes(await res.json())
      } catch {
        const fallback = await fetch('/population_customer_types.json').then((r) => r.json())
        setTypes(fallback)
      }
    }

    const loadIncome = async () => {
      try {
        const res = await fetch(`${API_BASE}/population/income-distribution${simId ? `?sim_id=${encodeURIComponent(simId)}` : ''}`)
        if (!res.ok) throw new Error('income unavailable')
        setIncome(await res.json())
      } catch {
        const fallback = await fetch('/population_income_distribution.json').then((r) => r.json())
        setIncome(fallback)
      }
    }

    const loadAge = async () => {
      try {
        const res = await fetch(`${API_BASE}/population/age-distribution${simId ? `?sim_id=${encodeURIComponent(simId)}` : ''}`)
        if (!res.ok) throw new Error('age unavailable')
        setAge(await res.json())
      } catch {
        const fallback = await fetch('/population_age_distribution.json').then((r) => r.json())
        setAge(fallback)
      }
    }

    const loadGeo = async () => {
      try {
        const res = await fetch(`${API_BASE}/population/geography${simId ? `?sim_id=${encodeURIComponent(simId)}` : ''}`)
        if (!res.ok) throw new Error('geography unavailable')
        setGeo(await res.json())
      } catch {
        const fallback = await fetch('/population_geography.json').then((r) => r.json())
        setGeo(fallback)
      }
    }

    const loadAccounts = async () => {
      try {
        const res = await fetch(`${API_BASE}/population/customer-types${simId ? `?sim_id=${encodeURIComponent(simId)}` : ''}`)
        if (!res.ok) throw new Error('account distribution unavailable')
        const data = await res.json()
        setAccounts({ accounts: data.breakdown?.map((b) => ({ type: b.type, count: b.count })) || [] })
      } catch {
        const fallback = await fetch('/account_distribution.json').then((r) => r.json())
        setAccounts(fallback)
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
