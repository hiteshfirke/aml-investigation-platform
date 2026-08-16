import React from 'react'

export default function TransactionFilters() {
  return (
    <div className="p-3 flex items-center gap-3">
      <input type="text" placeholder="Search transactions, accounts, beneficiaries" className="input" />
      <select className="input"><option>Date Range</option><option>Last 7 days</option><option>Last 30 days</option></select>
      <select className="input"><option>Country</option><option>IN</option><option>SG</option></select>
      <select className="input"><option>Transaction Type</option><option>UPI</option><option>IMPS</option></select>
      <button className="btn">Apply</button>
    </div>
  )
}
