import React, { useState } from 'react'

// Payees used for the first time each week; the label under each bar is the running total.
export default function BeneficiaryGrowth({ data }) {
  const [selectedWeek, setSelectedWeek] = useState(null)
  const weeks = data?.weeks || []
  const max = weeks.reduce((m, item) => Math.max(m, item.new_beneficiaries || 0), 1)
  const activeWeek = weeks.find((w) => w.week === selectedWeek) || weeks[weeks.length - 1]

  return (
    <div className="p-3">
      <div className="flex h-28 items-end gap-2">
        {weeks.map((item) => {
          const active = activeWeek?.week === item.week
          return (
            <button
              key={item.week}
              type="button"
              onClick={() => setSelectedWeek(item.week)}
              aria-pressed={active}
              className={`flex h-full flex-1 cursor-pointer flex-col items-center justify-end gap-1 rounded p-1 transition ${active ? 'bg-blue-50/70' : 'hover:bg-slate-50'}`}
              title={`Week ${item.week} (from ${item.start}): ${item.new_beneficiaries} new, ${item.total_beneficiaries} in total`}
            >
              <span className="text-[10px] font-medium text-slate-700">+{item.new_beneficiaries}</span>
              <div className={`w-full rounded-t ${active ? 'bg-blue-600' : 'bg-blue-500/80'}`} style={{ height: `${Math.max(4, ((item.new_beneficiaries || 0) / max) * 100)}%` }} />
              <span className="text-[10px] text-slate-500">Wk {item.week}</span>
            </button>
          )
        })}
      </div>
      {activeWeek && (
        <p className="mt-2 text-xs text-slate-500">
          Week {activeWeek.week} (from {activeWeek.start}): <strong className="text-slate-700">+{activeWeek.new_beneficiaries.toLocaleString()}</strong> new · <strong className="text-slate-700">{activeWeek.total_beneficiaries.toLocaleString()}</strong> cumulative payees
        </p>
      )}
    </div>
  )
}
