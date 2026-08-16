import React from 'react'

export default function HourlyHeatmap({ hourly }) {
  const hours = (hourly && hourly.hours) || []
  const max = hours.reduce((m, h) => Math.max(m, h.count), 1)
  return (
    <div className="heatmap p-4">
      <div className="grid grid-cols-24 gap-1">
        {Array.from({length:24}).map((_,i) => {
          const h = hours.find(x=>x.hour===i)
          const v = h ? h.count : 0
          const intensity = Math.round((v / max) * 100)
          return (
            <div key={i} className="heat-cell" style={{ height: 40, background: `rgba(124,58,237,${0.15 + intensity/150})`, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>{i}</div>
          )
        })}
      </div>
      <div className="mt-2 text-sm muted">Hours (0–23)</div>
    </div>
  )
}
