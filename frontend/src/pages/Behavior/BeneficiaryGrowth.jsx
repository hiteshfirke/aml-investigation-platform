import React from 'react'

// Payees used for the first time each week; the label under each bar is the running total.
export default function BeneficiaryGrowth({ data }) {
  const weeks = data?.weeks || []
  const max = weeks.reduce((m, item) => Math.max(m, item.new_beneficiaries || 0), 1)

  return (
    <div className="p-3">
      <div className="flex h-28 items-end gap-2">
        {weeks.map((item) => (
          <div key={item.week} className="flex h-full flex-1 flex-col items-center justify-end gap-1" title={`Week ${item.week} (from ${item.start}): ${item.new_beneficiaries} new, ${item.total_beneficiaries} in total`}>
            <span className="text-[10px] font-medium text-slate-700">+{item.new_beneficiaries}</span>
            <div className="w-full rounded-t bg-blue-500/80" style={{ height: `${Math.max(4, ((item.new_beneficiaries || 0) / max) * 100)}%` }} />
            <span className="text-[10px] text-slate-500">Wk {item.week}</span>
          </div>
        ))}
      </div>
      {weeks.length > 0 && (
        <p className="mt-2 text-xs text-slate-500">Payees used for the first time each week (week 1 includes payees set up before the simulation) · {weeks[weeks.length - 1].total_beneficiaries.toLocaleString()} payees used in total</p>
      )}
    </div>
  )
}
