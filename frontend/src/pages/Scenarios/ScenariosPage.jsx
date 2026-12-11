import { useEffect, useMemo, useState } from 'react'
import { getJSON, inr } from '../../api'

const when = (iso) => (iso ? String(iso).replace('T', ' ').slice(0, 19) : '—')

export default function ScenariosPage({ timeWindow, reveal, onRevealChange, onOpenTrail }) {
  const [scenarios, setScenarios] = useState([])
  const [prevalence, setPrevalence] = useState([])
  const [sourceFilter, setSourceFilter] = useState('ALL')
  const [typologyFilter, setTypologyFilter] = useState('ALL')
  const [selectedId, setSelectedId] = useState('')
  const [schemeDetail, setSchemeDetail] = useState(null)
  const [stages, setStages] = useState([])
  const [detailLoading, setDetailLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    setScenarios([])
    setPrevalence([])
    setSelectedId('')
    setSchemeDetail(null)
    setStages([])
    if (!reveal) return undefined
    let cancelled = false
    setError('')
    const params = { window: timeWindow, reveal: 'true' }
    Promise.all([getJSON('/scenarios', params), getJSON('/scenarios/prevalence', params)])
      .then(([summary, prev]) => {
        if (cancelled) return
        const list = summary.scenarios || []
        setScenarios(list)
        setPrevalence(prev.prevalence || [])
        setSelectedId((cur) => (list.some((s) => s.id === cur) ? cur : (list[0]?.id || '')))
      })
      .catch((err) => !cancelled && setError(err.message))
    return () => { cancelled = true }
  }, [timeWindow, reveal])

  useEffect(() => {
    if (!reveal || !selectedId) {
      setSchemeDetail(null)
      setStages([])
      return undefined
    }
    let cancelled = false
    setDetailLoading(true)
    Promise.all([
      getJSON(`/scenarios/multi-stage`, { id: selectedId, window: timeWindow, reveal: 'true' }),
      getJSON(`/live/schemes/${encodeURIComponent(selectedId)}`, { reveal: 'true' }),
    ])
      .then(([multi, detail]) => {
        if (cancelled) return
        setStages(multi.stages || [])
        setSchemeDetail(detail)
      })
      .catch((err) => !cancelled && setError(err.message))
      .finally(() => !cancelled && setDetailLoading(false))
    return () => { cancelled = true }
  }, [reveal, selectedId, timeWindow])

  const filtered = useMemo(() => scenarios.filter((s) => (
    (sourceFilter === 'ALL' || s.source === sourceFilter)
    && (typologyFilter === 'ALL' || s.type.toUpperCase() === typologyFilter.replaceAll('_', ' ').toUpperCase())
  )), [scenarios, sourceFilter, typologyFilter])

  return (
    <div className="space-y-6">
      <div className="panel">
        <div className="panel-header">
          <div>
            <h2>Scenarios</h2>
            <p className="mt-1 text-sm text-slate-500">Planted schemes from the hidden answer key; click any scheme to inspect its transfer stages.</p>
          </div>
          <label className="flex items-center gap-2 text-xs font-semibold text-slate-600 cursor-pointer">
            <input type="checkbox" checked={reveal} onChange={(e) => onRevealChange(e.target.checked)} />
            Show answer key
          </label>
        </div>

        {error && <div className="mx-4 mb-4 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700" role="alert">{error}</div>}

        {!reveal ? (
          <div className="p-4 text-sm text-slate-500">
            The answer key is hidden. Turn on “Show answer key” above (or on the Live Bank page) to see planted schemes.
          </div>
        ) : (
          <div className="p-4 space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <select className="input" value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)} aria-label="Filter scenarios by source">
                  <option value="ALL">All sources</option>
                  <option value="llm">LLM planner</option>
                  <option value="template">Template</option>
                </select>
                <select className="input" value={typologyFilter} onChange={(e) => setTypologyFilter(e.target.value)} aria-label="Filter scenarios by typology">
                  <option value="ALL">All typologies</option>
                  {prevalence.map((p) => (
                    <option key={p.scenario} value={p.scenario}>{p.scenario.replaceAll('_', ' ')}</option>
                  ))}
                </select>
                {(sourceFilter !== 'ALL' || typologyFilter !== 'ALL') && (
                  <button type="button" className="secondary-btn" onClick={() => { setSourceFilter('ALL'); setTypologyFilter('ALL') }}>
                    Clear
                  </button>
                )}
              </div>
              <span className="chip">{filtered.length} of {scenarios.length} schemes</span>
            </div>

            {prevalence.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {prevalence.map((item) => {
                  const active = typologyFilter === item.scenario
                  return (
                    <button
                      key={item.scenario}
                      type="button"
                      onClick={() => setTypologyFilter(active ? 'ALL' : item.scenario)}
                      aria-pressed={active}
                      className={`rounded-full border px-3 py-1 text-xs font-medium cursor-pointer transition ${active ? 'border-blue-500 bg-blue-50 text-blue-700' : 'border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100'}`}
                    >
                      {item.scenario.replaceAll('_', ' ')} · {item.count}
                    </button>
                  )
                })}
              </div>
            )}

            <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
              {filtered.map((scenario) => {
                const active = selectedId === scenario.id
                return (
                  <button
                    key={scenario.id}
                    type="button"
                    onClick={() => setSelectedId(scenario.id)}
                    aria-pressed={active}
                    className={`rounded-lg border p-3 text-left transition cursor-pointer ${active ? 'border-blue-500 bg-blue-50/70' : 'border-slate-200 bg-slate-50 hover:bg-slate-100'}`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-slate-900">{scenario.type}</span>
                      <span className="chip">{scenario.source || 'unknown'}</span>
                    </div>
                    <div className="mt-1 font-mono text-xs text-slate-500">{scenario.id}</div>
                    <div className="mt-2 text-xs text-slate-600">
                      Participants: {scenario.participants} · Emitted tx: {scenario.transactions}
                    </div>
                  </button>
                )
              })}
              {!filtered.length && <div className="text-sm text-slate-500">No schemes match the current filter in this window.</div>}
            </div>
          </div>
        )}
      </div>

      {reveal && selectedId && (
        <div className="panel">
          <div className="panel-header">
            <div>
              <h3>Scheme stages · {selectedId}</h3>
              {schemeDetail && (
                <p className="mt-1 text-xs text-slate-500">
                  {schemeDetail.typology} · {schemeDetail.source} · {schemeDetail.status} · started {when(schemeDetail.start_bank)}
                </p>
              )}
            </div>
            <div className="flex flex-wrap gap-2">
              {schemeDetail?.alert_ids?.length ? schemeDetail.alert_ids.map((aid) => (
                <button key={aid} type="button" className="secondary-btn" onClick={() => onOpenTrail(aid)}>
                  Trail {aid}
                </button>
              )) : <span className="chip">No alert linked yet</span>}
            </div>
          </div>
          {detailLoading ? (
            <div className="p-4 text-sm text-slate-500">Loading scheme steps…</div>
          ) : (
            <div className="p-4 space-y-4">
              {schemeDetail?.plan_text && (
                <p className="rounded-lg bg-slate-50 p-3 text-sm text-slate-700">{schemeDetail.plan_text}</p>
              )}
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="border-b border-slate-200 text-left text-xs uppercase text-slate-500">
                    <tr>
                      <th className="py-2 pr-3">#</th>
                      <th className="py-2 pr-3">Due bank time</th>
                      <th className="py-2 pr-3">From → To</th>
                      <th className="py-2 pr-3">Channel</th>
                      <th className="py-2 pr-3 text-right">Amount</th>
                      <th className="py-2">Status / Transaction</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {stages.map((st) => (
                      <tr key={st.stage}>
                        <td className="py-2 pr-3 text-slate-500">{st.stage + 1}</td>
                        <td className="py-2 pr-3 text-xs text-slate-600">{when(st.due_bank)}</td>
                        <td className="py-2 pr-3 font-mono text-xs">{st.from_account} → {st.to_account}</td>
                        <td className="py-2 pr-3">{st.channel}</td>
                        <td className="py-2 pr-3 text-right font-medium">{inr.format(st.amount)}</td>
                        <td className="py-2 text-xs">
                          {st.emitted ? (
                            <span className="font-mono text-emerald-700">Emitted · {st.transaction_id}</span>
                          ) : (
                            <span className="text-amber-700">Scheduled</span>
                          )}
                        </td>
                      </tr>
                    ))}
                    {!stages.length && (
                      <tr><td colSpan={6} className="py-4 text-center text-slate-500">No steps recorded.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
