import React from 'react'

export default function DeviceDistribution({ data }) {
  const items = (data && data.distribution) || []
  const total = items.reduce((s, it) => s + (it.count || 0), 0) || 1
  return (
    <div className="p-3">
      {items.map((it) => (
        <div key={it.devices} className="flex items-center gap-2 mb-2">
          <div className="w-24 text-sm">{it.devices} device{String(it.devices) === '1' ? '' : 's'}</div>
          <div className="flex-1 bg-slate-100 h-3 rounded overflow-hidden">
            <div style={{ width: `${Math.round((it.count / total) * 100)}%`, height: '100%', background: '#10b981' }} />
          </div>
          <div className="w-32 text-xs text-right text-slate-700">
            {((it.count / total) * 100).toFixed(1)}% ({(it.count || 0).toLocaleString()})
          </div>
        </div>
      ))}
    </div>
  )
}
