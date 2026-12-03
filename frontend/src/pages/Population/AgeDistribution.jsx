import React from 'react'

export default function AgeDistribution({ data }) {
  const buckets = data?.buckets || []
  const max = buckets.reduce((m, b) => Math.max(m, b.count || 0), 1)

  return (
    <div className="flex h-40 items-end gap-2 p-3">
      {buckets.map((bucket, index) => (
        <div key={`${bucket.age_range}-${index}`} className="flex h-full flex-1 flex-col items-center justify-end gap-1">
          <span className="text-[10px] text-slate-600">{(bucket.count || 0).toLocaleString()}</span>
          <div className="w-full rounded-t bg-amber-400" style={{ height: `${Math.max(12, ((bucket.count || 0) / max) * 75)}%` }} />
          <span className="text-[10px] text-slate-500">{bucket.age_range}</span>
        </div>
      ))}
    </div>
  )
}
