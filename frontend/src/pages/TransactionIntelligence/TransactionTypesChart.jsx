import React from 'react'

export default function TransactionTypesChart({ types }) {
  const items = (types && types.types) || []
  const total = items.reduce((s, it) => s + (it.count || 0), 0) || 1
  return (
    <div className="types-donut p-4 flex items-center justify-center">
      <svg width="160" height="160" viewBox="0 0 32 32">
        <g transform="translate(16,16)">
          {/* simple donut by stacking arcs isn't necessary here; render legend and a center number */}
          <circle r="12" fill="#f8fafc" stroke="#e2e8f0"/>
          <text x="0" y="4" textAnchor="middle" fontSize="5" fill="#0f172a">{(total).toLocaleString()}</text>
        </g>
      </svg>
      <div className="ml-4">
        {items.map((it) => (
          <div key={it.type} className="flex items-center gap-2"><span className="w-3 h-3 rounded-full" style={{background:'#7c3aed'}}></span><div className="text-sm">{it.type} <span className="muted">{((it.count/total)*100).toFixed(1)}%</span></div></div>
        ))}
      </div>
    </div>
  )
}
