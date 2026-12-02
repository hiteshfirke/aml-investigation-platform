import React from 'react'

// One bar per day; every ~7th day is labelled so a month stays readable.
export default function TransactionActivityChart({ activity }) {
  const data = (activity && activity.daily) || []
  if (!data.length) return <div className="h-44 px-4 text-sm text-slate-500">No activity data.</div>
  const max = data.reduce((m, d) => Math.max(m, d.count), 0) || 1
  const labelEvery = Math.max(1, Math.ceil(data.length / 6))
  return (
    <div className="px-4 pb-2" role="img" aria-label={`Daily transactions from ${data[0].day} to ${data[data.length - 1].day}; busiest day ${max.toLocaleString()}`}>
      <div className="flex h-40 items-end gap-1">
        {data.map((d) => (
          <div
            key={d.day}
            className="flex-1 rounded-t"
            style={{ height: `${Math.max(2, Math.round((d.count / max) * 100))}%`, background: '#7c3aed' }}
            title={`${d.day}: ${d.count.toLocaleString()} transactions`}
          />
        ))}
      </div>
      <div className="mt-2 flex gap-1 text-[10px] text-slate-500">
        {data.map((d, index) => (
          <div key={d.day} className="flex-1 text-center">{index % labelEvery === 0 ? d.day.slice(5) : ''}</div>
        ))}
      </div>
    </div>
  )
}
