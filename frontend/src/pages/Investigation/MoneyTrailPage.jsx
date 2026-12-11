import { useEffect, useMemo, useState } from 'react'
import { getJSON, sendJSON } from '../../api'

const ROLE_STYLE = {
  ORIGIN: { label: 'Origin', fill: '#dbeafe', stroke: '#2563eb', text: 'text-blue-700 bg-blue-50 border-blue-200' },
  DISTRIBUTOR: { label: 'Distributor', fill: '#ccfbf1', stroke: '#0d9488', text: 'text-teal-700 bg-teal-50 border-teal-200' },
  INTERMEDIARY: { label: 'Intermediary', fill: '#fef3c7', stroke: '#d97706', text: 'text-amber-700 bg-amber-50 border-amber-200' },
  COLLECTOR: { label: 'Collector', fill: '#ede9fe', stroke: '#7c3aed', text: 'text-violet-700 bg-violet-50 border-violet-200' },
  EXIT: { label: 'Exit', fill: '#ffe4e6', stroke: '#e11d48', text: 'text-rose-700 bg-rose-50 border-rose-200' },
}

const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })
const money = (value) => inr.format(value || 0)
const when = (iso) => (iso ? iso.replace('T', ' ').slice(0, 16) : '—')
const shortId = (id) => (id.length > 12 ? `${id.slice(0, 8)}…${id.slice(-4)}` : id)

function RoleBadge({ role }) {
  const style = ROLE_STYLE[role] || ROLE_STYLE.INTERMEDIARY
  return <span className={`inline-block rounded-full border px-2 py-0.5 text-xs font-semibold ${style.text}`}>{style.label}</span>
}

const NODE_W = 150
const NODE_H = 52
const COL_GAP = 90
const ROW_GAP = 22
const PAD = 24

// Columns follow the order in which money reached each account: an account that
// first appears as a sender starts at column 0; a receiver sits one column right
// of the account that first paid it.
function layoutTrail(caseData) {
  const depth = {}
  for (const step of caseData.trail) {
    if (depth[step.sender] === undefined) depth[step.sender] = 0
    if (depth[step.receiver] === undefined) depth[step.receiver] = depth[step.sender] + 1
  }
  const columns = []
  Object.entries(depth).forEach(([account, column]) => {
    columns[column] = columns[column] || []
    columns[column].push(account)
  })
  const tallest = Math.max(...columns.map((column) => column.length))
  const height = PAD * 2 + tallest * NODE_H + (tallest - 1) * ROW_GAP
  const position = {}
  columns.forEach((accounts, column) => {
    const blockHeight = accounts.length * NODE_H + (accounts.length - 1) * ROW_GAP
    const top = (height - blockHeight) / 2
    accounts.forEach((account, row) => {
      position[account] = { x: PAD + column * (NODE_W + COL_GAP), y: top + row * (NODE_H + ROW_GAP) }
    })
  })
  const width = PAD * 2 + columns.length * NODE_W + (columns.length - 1) * COL_GAP

  const pairs = {}
  for (const step of caseData.trail) {
    const key = `${step.sender}->${step.receiver}`
    pairs[key] = pairs[key] || { from: step.sender, to: step.receiver, amount: 0, count: 0 }
    pairs[key].amount += step.amount
    pairs[key].count += 1
  }
  return { position, width, height, edges: Object.values(pairs) }
}

// labelNearSource: put the amount next to the sender when many arrows converge on
// the receiver (fan-in), and next to the receiver when one sender fans out.
function edgePath(from, to, labelNearSource) {
  if (to.x > from.x) {
    const x1 = from.x + NODE_W
    const y1 = from.y + NODE_H / 2
    const x2 = to.x
    const y2 = to.y + NODE_H / 2
    const mid = (x1 + x2) / 2
    const d = `M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}`
    return labelNearSource
      ? { d, lx: x1 + 6, ly: y1, anchor: 'start' }
      : { d, lx: x2 - 8, ly: y2, anchor: 'end' }
  }
  // Same column or money flowing back: arc underneath the nodes.
  const x1 = from.x + NODE_W / 2
  const y1 = from.y + NODE_H
  const x2 = to.x + NODE_W / 2
  const y2 = to.y + NODE_H
  const drop = Math.max(y1, y2) + 34
  return { d: `M ${x1} ${y1} C ${x1} ${drop}, ${x2} ${drop}, ${x2} ${y2}`, lx: (x1 + x2) / 2, ly: drop - 6, anchor: 'middle' }
}

function TrailDiagram({ caseData, selectedAccount = '', onSelectAccount = null }) {
  const { position, width, height, edges } = useMemo(() => layoutTrail(caseData), [caseData])
  const extra = edges.some((edge) => position[edge.to].x <= position[edge.from].x) ? 40 : 0
  const inCount = {}
  const outCount = {}
  edges.forEach((edge) => {
    inCount[edge.to] = (inCount[edge.to] || 0) + 1
    outCount[edge.from] = (outCount[edge.from] || 0) + 1
  })
  const summary = `${caseData.typology_label}: ${caseData.trail.length} transfers between ${caseData.accounts.length} accounts; ${money(caseData.amount_at_risk)} at risk.`
  return (
    <div className="overflow-x-auto rounded-xl border border-slate-200 bg-slate-50">
      <svg width={width} height={height + extra} role="img" aria-label={summary} className="block">
        <defs>
          <marker id="trail-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M 0 0 L 10 5 L 0 10 z" fill="#64748b" />
          </marker>
        </defs>
        {edges.map((edge) => {
          const { d, lx, ly, anchor } = edgePath(position[edge.from], position[edge.to], inCount[edge.to] >= outCount[edge.from])
          const highlighted = !selectedAccount || edge.from === selectedAccount || edge.to === selectedAccount
          return (
            <g key={`${edge.from}-${edge.to}`} opacity={highlighted ? 1 : 0.25}>
              <path d={d} fill="none" stroke={highlighted && selectedAccount ? '#2563eb' : '#94a3b8'} strokeWidth={1.5 + Math.min(3, edge.count)} markerEnd="url(#trail-arrow)" />
              <text x={lx} y={ly - 5} textAnchor={anchor} fontSize="11" fill="#334155" paintOrder="stroke" stroke="#f8fafc" strokeWidth="4">
                {money(edge.amount)}{edge.count > 1 ? ` · ${edge.count}×` : ''}
              </text>
            </g>
          )
        })}
        {caseData.accounts.map((account) => {
          const { x, y } = position[account.account_id]
          const style = ROLE_STYLE[account.role] || ROLE_STYLE.INTERMEDIARY
          const active = selectedAccount === account.account_id
          return (
            <g
              key={account.account_id}
              onClick={() => onSelectAccount?.(active ? '' : account.account_id)}
              style={{ cursor: onSelectAccount ? 'pointer' : 'default' }}
            >
              <title>{`${account.account_id} · ${style.label} · received ${money(account.amount_in)} · sent ${money(account.amount_out)} · holds ${money(account.amount_held)} (click to filter timeline)`}</title>
              <rect
                x={x} y={y} width={NODE_W} height={NODE_H} rx="10"
                fill={style.fill}
                stroke={active ? '#0f172a' : style.stroke}
                strokeWidth={active ? '3' : '1.5'}
              />
              <text x={x + 10} y={y + 19} fontSize="12" fontWeight="600" fill="#0f172a">{shortId(account.account_id)}</text>
              <text x={x + 10} y={y + 37} fontSize="11" fill="#475569">
                {style.label}{account.amount_held > 0 ? ` · holds ${money(account.amount_held)}` : ''}
              </text>
            </g>
          )
        })}
      </svg>
    </div>
  )
}

function NarrativePanel({ caseId }) {
  const [narrative, setNarrative] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const url = `/api/investigation-cases/${encodeURIComponent(caseId)}/narrative`

  useEffect(() => {
    let cancelled = false
    setNarrative(null)
    setError('')
    fetch(url)
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => !cancelled && setNarrative(data))
      .catch(() => {})
    return () => { cancelled = true }
  }, [url])

  const generate = async () => {
    setBusy(true)
    setError('')
    try {
      const response = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Narrative generation failed')
      setNarrative(data)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const check = narrative?.verification
  return (
    <section className="rounded-xl border border-slate-200 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h4 className="text-sm font-semibold text-slate-700">Investigator narrative</h4>
          {narrative && (
            <p className="mt-1 text-xs text-slate-500">
              {narrative.source === 'llm'
                ? `Written by ${narrative.model} from this case's data only`
                : `Template write-up (${narrative.reason})`}
              {' · '}{narrative.generated_at?.replace('T', ' ').slice(0, 16)}
            </p>
          )}
        </div>
        <button type="button" className="secondary-btn" onClick={generate} disabled={busy}>
          {busy ? 'Writing…' : narrative ? 'Regenerate' : 'Generate narrative'}
        </button>
      </div>
      {error && <div className="mt-3 rounded-lg border border-rose-200 bg-rose-50 p-2 text-sm text-rose-700" role="alert">{error}</div>}
      {!narrative && !busy && <p className="mt-3 text-sm text-slate-500">No narrative yet. Generating one asks the configured LLM (a free local model through Ollama by default) and checks its answer against the case data.</p>}
      {narrative && (
        <div className="mt-3 space-y-3 text-sm text-slate-700">
          {check && (
            <div className={`rounded-lg p-2 text-xs ${check.grounded && !check.unmatched_amounts.length ? 'bg-emerald-50 text-emerald-800' : 'bg-amber-50 text-amber-800'}`}>
              {check.grounded ? `Verified: ${check.ids_checked} ids found in the case data` : `Rejected: ${check.unknown_ids.length} ids not in the case`}
              {check.unmatched_amounts.length ? ` · amounts not found in the data, check before use: ${check.unmatched_amounts.join(', ')}` : ` · ${check.amounts_checked} amounts match the data`}
            </div>
          )}
          <p className="font-medium">{narrative.summary}</p>
          <p className="whitespace-pre-line text-slate-600">{narrative.narrative}</p>
          <div>
            <div className="mb-1 font-semibold">Key findings</div>
            <ul className="space-y-2">
              {narrative.key_findings.map((finding, index) => (
                <li key={index}>
                  {finding.statement}
                  <div className="mt-1 flex flex-wrap gap-1">
                    {finding.evidence.slice(0, 8).map((id) => <span key={id} className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">{id}</span>)}
                    {finding.evidence.length > 8 && <span className="text-[10px] text-slate-500">+{finding.evidence.length - 8} more</span>}
                  </div>
                </li>
              ))}
            </ul>
          </div>
          <div className="rounded-lg bg-slate-50 p-2"><span className="font-semibold">Recommended action:</span> {narrative.recommended_action}</div>
          {narrative.gaps?.length > 0 && (
            <div><span className="font-semibold">Still needed:</span> {narrative.gaps.join('; ')}</div>
          )}
        </div>
      )}
    </section>
  )
}

export default function MoneyTrailPage({ timeWindow, focus = null, onOpenCases = null, onOpenTransactions = null }) {
  const [summary, setSummary] = useState({ cases: [], total_amount_at_risk: 0 })
  const [typology, setTypology] = useState('ALL')
  const [queueSearch, setQueueSearch] = useState('')
  const [sortBy, setSortBy] = useState('risk_amount')
  const [selectedId, setSelectedId] = useState('')
  const [selectedAccount, setSelectedAccount] = useState('')
  const [caseData, setCaseData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [caseBusy, setCaseBusy] = useState(false)
  const [error, setError] = useState('')
  const [notFound, setNotFound] = useState('')

  // A header search for a case id that is already loaded selects it.
  useEffect(() => {
    if (!focus || !summary.cases.length) return
    const searched = summary.cases.find((item) => item.case_id === focus.query)
    if (searched) {
      setTypology('ALL')
      setQueueSearch('')
      setSelectedId(searched.case_id)
    }
    setNotFound(searched ? '' : focus.query)
  }, [focus])

  useEffect(() => {
    setNotFound('')
    setCaseData(null)
    setSelectedId('')
    setSelectedAccount('')
    setTypology('ALL')
    let cancelled = false
    setLoading(true)
    setError('')
    getJSON('/investigation-cases', { window: timeWindow })
      .then((data) => {
        if (cancelled) return
        setSummary(data)
        const searched = focus && data.cases.find((item) => item.case_id === focus.query)
        setSelectedId(searched?.case_id || data.cases[0]?.case_id || '')
        if (focus && !searched) setNotFound(focus.query)
      })
      .catch((err) => !cancelled && setError(err.message))
      .finally(() => !cancelled && setLoading(false))
    return () => { cancelled = true }
  }, [timeWindow])

  useEffect(() => {
    if (!selectedId) return
    setSelectedAccount('')
    let cancelled = false
    getJSON(`/investigation-cases/${encodeURIComponent(selectedId)}`)
      .then((data) => !cancelled && setCaseData(data))
      .catch((err) => !cancelled && setError(err.message))
    return () => { cancelled = true }
  }, [selectedId])

  const openAnalystCase = async () => {
    if (!caseData || !onOpenCases) return
    setCaseBusy(true)
    setError('')
    try {
      const created = await sendJSON('POST', '/cases', {
        alert_id: caseData.case_id,
        priority: caseData.risk_score >= 75 ? 'HIGH' : 'MEDIUM',
        notes: `${caseData.typology_label} (${money(caseData.amount_at_risk)} at risk)`,
      })
      onOpenCases(created.case_id)
    } catch (err) {
      setError(err.message)
    } finally {
      setCaseBusy(false)
    }
  }

  const typologies = useMemo(() => [...new Set(summary.cases.map((c) => c.typology_label))].sort(), [summary])
  const visibleCases = useMemo(() => {
    const q = queueSearch.trim().toLowerCase()
    const list = summary.cases.filter((c) => (
      (typology === 'ALL' || c.typology_label === typology)
      && (!q || c.case_id.toLowerCase().includes(q) || c.typology_label.toLowerCase().includes(q))
    ))
    if (sortBy === 'risk_score') return [...list].sort((a, b) => (b.risk_score || 0) - (a.risk_score || 0))
    if (sortBy === 'recent') return [...list].sort((a, b) => String(b.end_time || '').localeCompare(String(a.end_time || '')))
    return list
  }, [summary, typology, queueSearch, sortBy])
  const largest = summary.cases[0]
  const visibleTrail = useMemo(() => (
    !caseData ? [] : selectedAccount
      ? caseData.trail.filter((s) => s.sender === selectedAccount || s.receiver === selectedAccount)
      : caseData.trail
  ), [caseData, selectedAccount])

  return (
    <div className="space-y-6">
      <div className="panel">
        <div className="panel-header">
          <div>
            <h2>Money Trail Investigations</h2>
            <p className="mt-1 text-sm text-slate-500">Each case reconstructs where the money entered, which accounts moved it, and where it ended up.</p>
          </div>
          <span className="chip">Ordered by money at risk</span>
        </div>
        {error && <div className="mx-4 mb-4 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">{error}</div>}
        {notFound && <div role="status" className="mx-4 mb-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">No money-trail case {notFound} in this window.</div>}
        <div className="grid gap-3 p-4 md:grid-cols-3">
          <div className="metric-card"><div className="metric-header"><span>Cases</span></div><div className="metric-value">{summary.cases.length}</div></div>
          <div className="metric-card"><div className="metric-header"><span>Total money at risk</span></div><div className="metric-value">{money(summary.total_amount_at_risk)}</div></div>
          <div className="metric-card"><div className="metric-header"><span>Largest case</span></div><div className="metric-value">{largest ? money(largest.amount_at_risk) : '—'}</div></div>
        </div>
      </div>

      <div className="grid gap-6 xl:grid-cols-[0.42fr_1fr]">
        <div className="panel">
          <div className="panel-header flex-wrap gap-2">
            <h3 className="whitespace-nowrap">Case queue</h3>
            <div className="flex flex-wrap gap-2">
              <input
                className="input"
                placeholder="Search case"
                value={queueSearch}
                onChange={(e) => setQueueSearch(e.target.value)}
                aria-label="Search money trail cases"
              />
              <select className="input" value={typology} onChange={(event) => setTypology(event.target.value)} aria-label="Filter cases by typology">
                <option value="ALL">All typologies</option>
                {typologies.map((label) => <option key={label} value={label}>{label}</option>)}
              </select>
              <select className="input" value={sortBy} onChange={(event) => setSortBy(event.target.value)} aria-label="Sort cases">
                <option value="risk_amount">Sort: Amount at risk</option>
                <option value="risk_score">Sort: Risk score</option>
                <option value="recent">Sort: Most recent</option>
              </select>
            </div>
          </div>
          {loading ? <div className="p-4 text-sm text-slate-500">Reconstructing cases…</div> : visibleCases.length === 0 ? (
            <div className="p-8 text-center text-sm text-slate-500">{summary.cases.length ? 'No cases match the filter.' : 'No alert cases in this window yet. If the bank is not started, press Start on the Live page.'}</div>
          ) : (
            <div className="max-h-[720px] divide-y divide-slate-100 overflow-y-auto">
              {visibleCases.map((item) => (
                <button
                  type="button"
                  key={item.case_id}
                  onClick={() => setSelectedId(item.case_id)}
                  aria-pressed={selectedId === item.case_id}
                  className={`w-full p-4 text-left transition hover:bg-slate-50 ${selectedId === item.case_id ? 'bg-blue-50/60' : ''}`}
                >
                  <div className="flex items-center justify-between gap-3">
                    <strong className="text-sm text-slate-900">{item.case_id}</strong>
                    <span className="text-sm font-semibold text-rose-600">{money(item.amount_at_risk)}</span>
                  </div>
                  <div className="mt-1 text-sm text-slate-700">{item.typology_label}</div>
                  <div className="mt-1 flex flex-wrap gap-3 text-xs text-slate-500">
                    <span>{item.account_count} accounts</span>
                    <span>{item.transfer_count} transfers</span>
                    <span>Risk {item.risk_score}</span>
                    <span>{when(item.start_time)}</span>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="panel">
          {!caseData ? <div className="p-6 text-sm text-slate-500">{loading ? '' : 'Select a case to see its money trail.'}</div> : (
            <>
              <div className="panel-header">
                <div>
                  <h3>{caseData.case_id} · {caseData.typology_label}</h3>
                  <p className="mt-1 text-sm text-slate-500">{when(caseData.start_time)} → {when(caseData.end_time)} · risk {caseData.risk_score}/100</p>
                </div>
                <div className="flex flex-wrap gap-2">
                  {onOpenCases && (
                    <button type="button" className="secondary-btn" disabled={caseBusy} onClick={openAnalystCase}>
                      {caseBusy ? 'Opening…' : 'Manage Analyst Case'}
                    </button>
                  )}
                  <a
                    className="secondary-btn"
                    href={`/api/investigation-cases/${encodeURIComponent(caseData.case_id)}/str`}
                    download
                  >
                    Download STR draft
                  </a>
                </div>
              </div>
              <div className="space-y-6 p-4">
                <div className="grid gap-3 md:grid-cols-4">
                  <div className="rounded-lg bg-slate-50 p-3"><div className="text-xs text-slate-500">Money entered</div><div className="text-lg font-semibold">{money(caseData.amount_entered)}</div></div>
                  <div className="rounded-lg bg-rose-50 p-3"><div className="text-xs text-rose-600">Still at risk</div><div className="text-lg font-semibold text-rose-700">{money(caseData.amount_at_risk)}</div></div>
                  <div className="rounded-lg bg-slate-50 p-3"><div className="text-xs text-slate-500">Accounts</div><div className="text-lg font-semibold">{caseData.accounts.length}</div></div>
                  <div className="rounded-lg bg-slate-50 p-3"><div className="text-xs text-slate-500">Transfers</div><div className="text-lg font-semibold">{caseData.trail.length}</div></div>
                </div>

                <section>
                  <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                    <h4 className="text-sm font-semibold text-slate-700">Money flow (click any account to filter timeline)</h4>
                    {selectedAccount && (
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        <span className="chip font-mono">Focused: {selectedAccount}</span>
                        {onOpenTransactions && (
                          <button type="button" className="secondary-btn" onClick={() => onOpenTransactions(selectedAccount)}>
                            View transactions
                          </button>
                        )}
                        <button type="button" className="secondary-btn" onClick={() => setSelectedAccount('')}>Clear</button>
                      </div>
                    )}
                  </div>
                  <TrailDiagram caseData={caseData} selectedAccount={selectedAccount} onSelectAccount={setSelectedAccount} />
                  <div className="mt-2 flex flex-wrap gap-2">{Object.keys(ROLE_STYLE).map((role) => <RoleBadge key={role} role={role} />)}</div>
                </section>

                <section>
                  <h4 className="mb-2 text-sm font-semibold text-slate-700">Accounts and roles</h4>
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead className="text-left text-xs uppercase text-slate-500">
                        <tr><th className="py-2 pr-3">Account</th><th className="py-2 pr-3">Role</th><th className="py-2 pr-3 text-right">Received</th><th className="py-2 pr-3 text-right">Sent</th><th className="py-2 text-right">Holds at end</th></tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {caseData.accounts.map((account) => {
                          const active = selectedAccount === account.account_id
                          return (
                            <tr key={account.account_id} className={active ? 'bg-blue-50/60' : ''}>
                              <td className="py-2 pr-3 font-mono text-xs">
                                <button
                                  type="button"
                                  className="text-blue-700 hover:underline cursor-pointer"
                                  onClick={() => setSelectedAccount(active ? '' : account.account_id)}
                                >
                                  {account.account_id}
                                </button>
                              </td>
                              <td className="py-2 pr-3"><RoleBadge role={account.role} /></td>
                              <td className="py-2 pr-3 text-right">{money(account.amount_in)}</td>
                              <td className="py-2 pr-3 text-right">{money(account.amount_out)}</td>
                              <td className="py-2 text-right font-semibold">{money(account.amount_held)}</td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>
                </section>

                <section>
                  <h4 className="mb-2 text-sm font-semibold text-slate-700">
                    Timeline {selectedAccount ? `(${visibleTrail.length} of ${caseData.trail.length} involving ${selectedAccount})` : ''}
                  </h4>
                  <ol className="space-y-2 border-l-2 border-slate-200 pl-4 text-sm">
                    {visibleTrail.map((step) => (
                      <li key={step.transaction_id}>
                        <div className="text-xs text-slate-500">{when(step.timestamp)} · {step.transaction_id}{step.sender_country !== step.receiver_country ? ` · ${step.sender_country} → ${step.receiver_country}` : ''}</div>
                        <div><span className="font-mono text-xs">{shortId(step.sender)}</span> → <span className="font-mono text-xs">{shortId(step.receiver)}</span> <strong className="ml-1">{money(step.amount)}</strong></div>
                      </li>
                    ))}
                  </ol>
                </section>

                <NarrativePanel caseId={caseData.case_id} />

                <section className="grid gap-3 md:grid-cols-3">
                  <div className="rounded-lg border border-slate-200 p-3 text-sm">
                    <div className="mb-1 font-semibold text-slate-700">Detection signals</div>
                    <ul className="list-disc pl-4 text-slate-600">{caseData.signals.map((signal) => <li key={signal}>{signal.replaceAll('_', ' ')}</li>)}</ul>
                  </div>
                  <div className="rounded-lg border border-slate-200 p-3 text-sm">
                    <div className="mb-1 font-semibold text-slate-700">Companies referenced</div>
                    <div className="text-slate-600">{caseData.companies.length ? caseData.companies.join(', ') : 'None'}</div>
                  </div>
                  <div className="rounded-lg border border-slate-200 p-3 text-sm">
                    <div className="mb-1 font-semibold text-slate-700">Devices shared by case accounts</div>
                    <div className="text-slate-600">
                      {Object.keys(caseData.shared_devices).length
                        ? Object.entries(caseData.shared_devices).map(([device, users]) => <div key={device}>{device}: {users.length} accounts</div>)
                        : 'None'}
                    </div>
                  </div>
                </section>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
