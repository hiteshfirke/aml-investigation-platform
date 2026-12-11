import React, { useState } from 'react'

export default function HourlyHeatmap({ hourly }) {
  const [selectedHour, setSelectedHour] = useState(null)
  const hours = (hourly && hourly.hours) || []
  const total = hours.reduce((s, h) => s + (h.count || 0), 0)
  const max = hours.reduce((m, h) => Math.max(m, h.count), 1)
  const peak = hours.reduce((best, h) => (!best || h.count > best.count ? h : best), null)
  const chosen = selectedHour !== null ? hours.find((h) => h.hour === selectedHour) : peak

  return (
    <div className="heatmap p-4">
      <div className="grid grid-cols-24 gap-1">
        {Array.from({ length: 24 }).map((_, i) => {
          const h = hours.find((x) => x.hour === i)
          const v = h ? h.count : 0
          const intensity = Math.round((v / max) * 100)
          const active = selectedHour === i
          return (
            <button
              key={i}
              type="button"
              onClick={() => setSelectedHour(active ? null : i)}
              aria-pressed={active}
              title={`Hour ${String(i).padStart(2, '0')}:00 — ${v.toLocaleString()} transactions`}
              className={`heat-cell cursor-pointer rounded border transition ${active ? 'border-slate-900 ring-2 ring-violet-500 font-semibold' : 'border-transparent hover:border-violet-400'}`}
              style={{ height: 40, background: `rgba(124,58,237,${0.15 + intensity / 150})`, display: 'flex', alignItems: 'center', justifyContent: 'center' }}
            >
              {i}
            </button>
          )
        })}
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
        <span>Hours (0–23) · click a cell to inspect</span>
        {chosen && total > 0 && (
          <span className="font-medium text-slate-800">
            {selectedHour !== null ? 'Selected' : 'Peak'} hour {String(chosen.hour).padStart(2, '0')}:00 — {(chosen.count || 0).toLocaleString()} tx ({(((chosen.count || 0) / total) * 100).toFixed(1)}%)
          </span>
        )}
      </div>
    </div>
  )
}
