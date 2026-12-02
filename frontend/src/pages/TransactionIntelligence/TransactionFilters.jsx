import React from 'react'

export default function TransactionFilters({ filters, options, onChange, onApply }) {
  return (
    <div className="p-3 flex items-center gap-3">
      <input
        type="text"
        placeholder="Search transactions, accounts, beneficiaries"
        className="input"
        value={filters.search}
        onChange={(event) => onChange({ search: event.target.value })}
      />
      <select className="input" value={filters.date_range} onChange={(event) => onChange({ date_range: event.target.value })} aria-label="Date range">
        <option value="">Date Range</option>
        <option value="7">Last 7 days</option>
        <option value="30">Last 30 days</option>
      </select>
      <select className="input" value={filters.country} onChange={(event) => onChange({ country: event.target.value })} aria-label="Country">
        <option value="">Country</option>
        {(options?.countries || []).map((country) => <option key={country} value={country}>{country}</option>)}
      </select>
      <select className="input" value={filters.transaction_type} onChange={(event) => onChange({ transaction_type: event.target.value })} aria-label="Transaction type">
        <option value="">Transaction Type</option>
        {(options?.transaction_types || []).map((type) => <option key={type} value={type}>{type.replaceAll('_', ' ')}</option>)}
      </select>
      <button className="btn" onClick={onApply}>Apply</button>
    </div>
  )
}
