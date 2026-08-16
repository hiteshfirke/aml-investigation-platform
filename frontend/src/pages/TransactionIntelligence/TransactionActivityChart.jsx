import React from 'react'

export default function TransactionActivityChart({ activity }) {
  const data = (activity && activity.daily) || []
  const max = data.reduce((m, d) => Math.max(m, d.count), 0) || 1
  return (
    <div className="activity-chart h-44 flex items-end gap-2 px-4">
      {data.map((d) => (
        <div key={d.day} className="flex-1 text-center">
          <div className="bar" style={{ height: `${Math.round((d.count / max) * 100)}%`, background: '#7c3aed' }} title={`${d.day}: ${d.count.toLocaleString()}`}></div>
          <div className="text-sm mt-2">{d.day}</div>
        </div>
      ))}
    </div>
  )
}
