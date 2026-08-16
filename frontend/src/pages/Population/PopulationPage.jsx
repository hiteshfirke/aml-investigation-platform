import React, { useEffect, useState } from 'react'
import CustomerSegmentation from './CustomerSegmentation'
import IncomeHistogram from './IncomeHistogram'
import AgeDistribution from './AgeDistribution'
import GeographyMap from './GeographyMap'
import AccountDistribution from './AccountDistribution'

export default function PopulationPage(){
  const [types, setTypes] = useState(null)
  const [income, setIncome] = useState(null)
  const [age, setAge] = useState(null)
  const [geo, setGeo] = useState(null)
  const [accounts, setAccounts] = useState(null)

  useEffect(()=>{
    fetch('/population_customer_types.json').then(r=>r.json()).then(setTypes).catch(()=>{})
    fetch('/population_income_distribution.json').then(r=>r.json()).then(setIncome).catch(()=>{})
    fetch('/population_age_distribution.json').then(r=>r.json()).then(setAge).catch(()=>{})
    fetch('/population_geography.json').then(r=>r.json()).then(setGeo).catch(()=>{})
    fetch('/account_distribution.json').then(r=>r.json()).then(setAccounts).catch(()=>{})
  },[])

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
