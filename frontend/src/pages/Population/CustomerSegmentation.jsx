import React from 'react'

export default function CustomerSegmentation({ data }) {
  const breakdown = data?.breakdown || []
  const total = data?.total || breakdown.reduce((sum, item) => sum + (item.count || 0), 0) || 1

  return (
    <div className="p-3 space-y-3">
      {breakdown.map((item) => (
        <div key={item.type}>
          <div className="mb-1 flex items-center justify-between text-sm">
            <span className="capitalize">{item.type}</span>
            <span className="text-slate-500">{item.count.toLocaleString()}</span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-slate-200">
            <div className="h-full rounded-full bg-blue-500" style={{ width: `${((item.count || 0) / total) * 100}%` }} />
          </div>
        </div>
      ))}
    </div>
  )
}
