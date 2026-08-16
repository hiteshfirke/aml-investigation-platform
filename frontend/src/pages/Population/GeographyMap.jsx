import React from 'react'

export default function GeographyMap({ data }) {
  const countries = data?.countries || []
  return (
    <div className="space-y-3 p-3">
      {countries.map((country) => (
        <div key={country.country} className="flex items-center justify-between text-sm">
          <span>{country.country}</span>
          <span className="text-slate-500">{country.count.toLocaleString()}</span>
        </div>
      ))}
      <div className="mt-3 rounded border border-dashed border-slate-300 p-2 text-xs text-slate-500">
        Region map placeholder for country-level geographic view.
      </div>
    </div>
  )
}
