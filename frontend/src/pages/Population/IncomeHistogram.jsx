import React from 'react'

export default function IncomeHistogram({ data }) {
  const bins = data?.bins || []
  const max = bins.reduce((m, b) => Math.max(m, b.count || 0), 1)

  return (
    <div className="flex h-40 items-end gap-2 p-3">
      {bins.map((bin, index) => (
        <div key={`${bin.min}-${bin.max}-${index}`} className="flex h-full flex-1 flex-col items-center justify-end gap-1">
          <span className="text-[10px] text-slate-600">{(bin.count || 0).toLocaleString()}</span>
          <div className="w-full rounded-t bg-emerald-500" style={{ height: `${Math.max(12, ((bin.count || 0) / max) * 75)}%` }} />
          <span className="text-[10px] text-slate-500">{bin.min.toLocaleString('en-IN')}–{bin.max.toLocaleString('en-IN')}</span>
        </div>
      ))}
    </div>
  )
}
