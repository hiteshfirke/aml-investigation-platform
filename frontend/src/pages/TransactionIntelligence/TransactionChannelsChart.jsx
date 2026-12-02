import React from 'react'

export default function TransactionChannelsChart({ channels }) {
  const items = (channels && channels.channels) || []
  const max = items.reduce((m, it) => Math.max(m, it.count || 0), 0) || 1
  const total = items.reduce((sum, it) => sum + (it.count || 0), 0) || 1
  return (
    <div className="p-4">
      {items.map((it) => (
        <div key={it.channel} className="flex items-center gap-2 mb-3">
          <div className="w-40 text-sm">{it.channel}</div>
          <div className="flex-1 bg-slate-100 h-3 rounded overflow-hidden">
            <div style={{ width: `${Math.round((it.count / max) * 100)}%`, height: '100%', background: '#06b6d4' }} />
          </div>
          <div className="w-20 text-sm text-right">{((it.count / total) * 100).toFixed(1)}%</div>
        </div>
      ))}
    </div>
  )
}
