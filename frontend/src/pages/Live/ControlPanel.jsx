import { useEffect, useState } from 'react'

// How much suspicious activity the AI planner plants in the bank's traffic.
const LEVELS = [
  ['off', 'Off'],
  ['low', 'Low'],
  ['normal', 'Normal'],
  ['high', 'High'],
  ['crime_wave', 'Crime wave'],
]

export default function ControlPanel({ control, onChange }) {
  const [speed, setSpeed] = useState(10)

  useEffect(() => {
    if (control) setSpeed(control.compression)
  }, [control])

  // Send the speed once the slider has been still for 400 ms.
  useEffect(() => {
    if (!control || speed === control.compression) return undefined
    const timer = setTimeout(() => onChange({ compression: speed }), 400)
    return () => clearTimeout(timer)
  }, [speed, control, onChange])

  return (
    <div className="panel">
      <div className="panel-header">
        <h2>Bank controls</h2>
        <span className="chip">{control ? `Level ${control.level.replaceAll('_', ' ')} · ${control.compression}×` : '—'}</span>
      </div>
      <div className="flex flex-wrap items-center gap-6">
        <button type="button" className="secondary-btn" disabled={!control} onClick={() => onChange({ running: !control.running })}>
          {control?.running ? 'Pause bank' : 'Start bank'}
        </button>
        <div>
          <div className="mb-1 text-xs font-semibold text-slate-500">Suspicious activity level</div>
          <div className="level-group" role="group" aria-label="Suspicious activity level">
            {LEVELS.map(([id, label]) => (
              <button
                key={id}
                type="button"
                className={`level-btn ${control?.level === id ? 'active' : ''}`}
                aria-pressed={control?.level === id}
                disabled={!control}
                onClick={() => onChange({ level: id })}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
        <label className="text-xs font-semibold text-slate-500">
          Speed {speed}× (1 real minute = {speed} bank minutes)
          <input
            className="mt-1 block w-56"
            type="range"
            min={1}
            max={60}
            step={1}
            value={speed}
            disabled={!control}
            onChange={(event) => setSpeed(Number(event.target.value))}
          />
        </label>
      </div>
      <p className="mt-3 text-xs text-slate-500">
        Raise the level to make the AI planner plant more laundering schemes in the traffic (more flagged data);
        lower it, or turn it off, for mostly normal banking.
      </p>
    </div>
  )
}
