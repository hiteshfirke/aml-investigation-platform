import React from 'react'

export default function TransactionKPIs({ summary }) {
  if (!summary) return <div className="grid grid-cols-4 gap-4">{[0,1,2,3].map(i=> <div key={i} className="kpi-card">Loading</div>)}</div>
  return (
    <div className="grid grid-cols-4 gap-4">
      <div className="kpi-card">
        <div className="kpi-label">Total Transactions</div>
        <div className="kpi-value">{summary.total_transactions.toLocaleString()}</div>
      </div>
      <div className="kpi-card">
        <div className="kpi-label">Average Amount</div>
        <div className="kpi-value">₹{Number(summary.average_amount).toLocaleString()}</div>
      </div>
      <div className="kpi-card">
        <div className="kpi-label">International</div>
        <div className="kpi-value">{(Number(summary.international_ratio || 0) * 100).toFixed(1)}%</div>
      </div>
      <div className="kpi-card">
        <div className="kpi-label">Sent by alerted accounts</div>
        <div className="kpi-value">{(Number(summary.suspicious_ratio || 0) * 100).toFixed(2)}%</div>
      </div>
    </div>
  )
}
