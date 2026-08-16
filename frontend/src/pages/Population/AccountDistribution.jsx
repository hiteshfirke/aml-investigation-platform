import React from 'react'

export default function AccountDistribution({ data }) {
  const accounts = data?.accounts || []
  const total = accounts.reduce((sum, item) => sum + (item.count || 0), 0) || 1

  return (
    <div className="space-y-3 p-3">
      {accounts.map((item) => (
        <div key={item.type}>
          <div className="mb-1 flex items-center justify-between text-sm">
            <span>{item.type}</span>
            <span className="text-slate-500">{((item.count || 0) / total * 100).toFixed(1)}%</span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-slate-200">
            <div className="h-full rounded-full bg-violet-500" style={{ width: `${((item.count || 0) / total) * 100}%` }} />
          </div>
        </div>
      ))}
    </div>
  )
}
