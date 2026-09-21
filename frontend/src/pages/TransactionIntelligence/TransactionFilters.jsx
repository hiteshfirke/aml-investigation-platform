import React from 'react'

export default function TransactionFilters({ filters, onChange, onApply }) {
  return (
    <div className="p-3 flex items-center gap-3">
      <input
        type="text"
        placeholder="Search transactions, accounts, beneficiaries"
        className="input"
        value={filters.search}
        onChange={(event) => onChange({ search: event.target.value })}
      />
      <select className="input" value={filters.date_range} onChange={(event) => onChange({ date_range: event.target.value })}>
        <option value="">Date Range</option>
        <option value="7">Last 7 days</option>
        <option value="30">Last 30 days</option>
      </select>
      <select className="input" value={filters.country} onChange={(event) => onChange({ country: event.target.value })}>
        <option value="">Country</option>
        <option value="IN">IN</option>
        <option value="SG">SG</option>
        <option value="AE">AE</option>
        <option value="US">US</option>
        <option value="GB">GB</option>
      </select>
      <select className="input" value={filters.transaction_type} onChange={(event) => onChange({ transaction_type: event.target.value })}>
        <option value="">Transaction Type</option>
        <option value="UPI">UPI</option>
        <option value="IMPS">IMPS</option>
        <option value="NEFT">NEFT</option>
        <option value="RTGS">RTGS</option>
        <option value="WIRE">WIRE</option>
      </select>
      <button className="btn" onClick={onApply}>Apply</button>
    </div>
  )
}
