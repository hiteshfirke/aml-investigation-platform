import React from 'react'

const pct = (value) => `${(100 * (value || 0)).toFixed(1)}%`

export default function GeographyMap({ data }) {
  const countries = data?.countries || []
  const max = countries.reduce((m, item) => Math.max(m, item.count || 0), 1)
  return (
    <div className="space-y-3 p-3">
      {countries.map((country) => (
        <div key={country.country} className="text-sm">
          <div className="flex items-center justify-between gap-3">
            <span className="font-medium text-slate-700">{country.country}</span>
            <span className="text-slate-500">{country.count.toLocaleString()} customers · {pct(country.share)}</span>
          </div>
          <div className="mt-1 h-2 rounded bg-slate-100" role="img" aria-label={`${country.country}: ${country.count} customers`}>
            <div className="h-2 rounded bg-blue-500/80" style={{ width: `${(100 * country.count) / max}%` }} />
          </div>
          <div className="mt-1 text-xs text-slate-500">
            {(country.transactions_sent || 0).toLocaleString()} transactions sent · {pct(country.cross_border_share)} cross-border
          </div>
        </div>
      ))}
    </div>
  )
}
