import React from 'react'

export default function BeneficiaryGrowth({ data }) {
  const months = data?.months || []
  const max = months.reduce((m, item) => Math.max(m, item.total_beneficiaries || 0), 1)

  return (
    <div className="p-3">
      <div className="flex h-28 items-end gap-2">
        {months.map((item, index) => (
          <div key={`${item.month}-${index}`} className="flex flex-1 flex-col items-center gap-2">
            <div className="w-full rounded-t bg-blue-500/80" style={{ height: `${Math.max(18, ((item.total_beneficiaries || 0) / max) * 100)}%` }} />
            <span className="text-[10px] text-slate-500">{item.month.slice(5)}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
