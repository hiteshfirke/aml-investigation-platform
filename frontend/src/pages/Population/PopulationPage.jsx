import React, { useEffect, useState } from 'react'
import CustomerSegmentation from './CustomerSegmentation'
import IncomeHistogram from './IncomeHistogram'
import AgeDistribution from './AgeDistribution'
import GeographyMap from './GeographyMap'
import AccountDistribution from './AccountDistribution'
import { BANK_EMPTY, getJSON } from '../../api'

export default function PopulationPage({ timeWindow }){
  const [error, setError] = useState('')
  const [types, setTypes] = useState(null)
  const [income, setIncome] = useState(null)
  const [age, setAge] = useState(null)
  const [geo, setGeo] = useState(null)

  // Population figures describe the whole bank; only geography's sent counts use the window.
  useEffect(()=>{
    setError('')
    const load = (path, set) => getJSON(path, { window: timeWindow }).then(set).catch((err) => { set(null); setError(err.message) })
    load('/population/customer-types', setTypes)
    load('/population/income-distribution', setIncome)
    load('/population/age-distribution', setAge)
    load('/population/geography', setGeo)
  },[timeWindow])

  const accounts = types ? { accounts: types.breakdown?.map((b) => ({ type: b.type, count: b.count })) || [] } : null

  return (
    <div className="space-y-6">
      {error && <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700" role="alert">Data unavailable: {error}</div>}
      {types && !types.total && <div className="rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-600">{BANK_EMPTY}</div>}
      <div className="panel">
        <div className="panel-header"><h2>Population</h2><span className="chip">Whole bank</span></div>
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
