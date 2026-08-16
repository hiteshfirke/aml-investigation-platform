import React from 'react'

export default function CustomerComparison({ comparison }) {
  if (!comparison) return <div className="p-4">Loading comparison...</div>
  return (
    <div className="p-4 grid grid-cols-3 gap-4">
      <div>
        <div className="muted">Group A</div>
        <div className="font-bold">{comparison.groupA.name}</div>
        <div className="text-sm">Avg tx / month: {comparison.groupA.avg_tx_per_month}</div>
        <div className="text-sm">Avg amount: ₹{comparison.groupA.avg_amount}</div>
      </div>
      <div>
        <div className="muted">Group B</div>
        <div className="font-bold">{comparison.groupB.name}</div>
        <div className="text-sm">Avg tx / month: {comparison.groupB.avg_tx_per_month}</div>
        <div className="text-sm">Avg amount: ₹{comparison.groupB.avg_amount}</div>
      </div>
      <div>
        <div className="muted">Comparison</div>
        <div className="text-sm">Delta tx / month: {comparison.comparison.diff_tx_per_month}</div>
        <div className="text-sm">Delta avg amount: ₹{comparison.comparison.diff_avg_amount}</div>
      </div>
    </div>
  )
}
