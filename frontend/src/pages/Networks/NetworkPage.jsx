import { useEffect, useState } from 'react'
import { getJSON, inr } from '../../api'

function EgoGraphSvg({ graph, onSelectAccount }) {
  const accounts = graph.nodes.filter((n) => n.type === 'account' && n.id !== graph.center_account)
  const devices = graph.nodes.filter((n) => n.type === 'device')
  const ring = [...accounts, ...devices]
  const width = 560
  const height = 340
  const cx = width / 2
  const cy = height / 2
  const radius = Math.min(130, 75 + ring.length * 4)
  const pos = { [graph.center_account]: { x: cx, y: cy } }
  ring.forEach((node, i) => {
    const angle = (2 * Math.PI * i) / Math.max(1, ring.length) - Math.PI / 2
    pos[node.id] = { x: cx + Math.cos(angle) * radius, y: cy + Math.sin(angle) * radius }
  })

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="w-full max-h-80 rounded-lg border border-slate-200 bg-slate-50" role="img" aria-label={`Transfer network around ${graph.center_account}`}>
      {graph.edges.map((edge, idx) => {
        const a = pos[edge.source]
        const b = pos[edge.target]
        if (!a || !b) return null
        const isDevice = edge.type === 'USES_DEVICE'
        return (
          <g key={`${edge.source}-${edge.target}-${idx}`}>
            <line
              x1={a.x} y1={a.y} x2={b.x} y2={b.y}
              stroke={isDevice ? '#10b981' : '#64748b'}
              strokeDasharray={isDevice ? '4 3' : undefined}
              strokeWidth={isDevice ? 1.2 : Math.min(4, 1.2 + Math.log10(1 + (edge.count || 1)) * 1.5)}
              opacity="0.7"
            />
          </g>
        )
      })}
      {graph.nodes.map((node) => {
        const p = pos[node.id]
        if (!p) return null
        const isCenter = node.id === graph.center_account
        const isDevice = node.type === 'device'
        return (
          <g
            key={node.id}
            onClick={() => !isDevice && !isCenter && onSelectAccount(node.id)}
            style={{ cursor: !isDevice && !isCenter ? 'pointer' : 'default' }}
          >
            <title>{isCenter ? `${node.id} (focus)` : isDevice ? `${node.id} (device)` : `${node.id} — click to inspect`}</title>
            <circle
              cx={p.x} cy={p.y}
              r={isCenter ? 18 : isDevice ? 9 : 12}
              fill={isCenter ? '#e11d48' : isDevice ? '#10b981' : '#2563eb'}
              stroke="#ffffff"
              strokeWidth="2"
            />
            <text x={p.x} y={p.y + (isCenter ? 30 : 22)} textAnchor="middle" fontSize="9" fill="#334155">
              {node.id}
            </text>
          </g>
        )
      })}
    </svg>
  )
}

export default function NetworkPage({ timeWindow, empty, onOpenTrail }) {
  const [centerInput, setCenterInput] = useState('')
  const [centerAccount, setCenterAccount] = useState('')
  const [graph, setGraph] = useState(null)
  const [metrics, setMetrics] = useState(null)
  const [structures, setStructures] = useState([])
  const [expandedType, setExpandedType] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError('')
    const params = { window: timeWindow }
    const graphParams = centerAccount ? { ...params, center_account: centerAccount } : params
    const fetchGraph = getJSON('/networks/graph', graphParams).catch((err) => {
      if (err.status === 404) {
        if (centerAccount) setError(`Account ${centerAccount} has no transfers in this window.`)
        return null
      }
      throw err
    })
    Promise.all([
      fetchGraph,
      getJSON('/networks/metrics', params),
      getJSON('/networks/suspicious-structures', params),
    ])
      .then(([g, m, s]) => {
        if (cancelled) return
        setGraph(g)
        setMetrics(m)
        setStructures(s.structures || [])
        if (g?.center_account && !centerAccount) setCenterInput(g.center_account)
      })
      .catch((err) => !cancelled && setError(err.message))
      .finally(() => !cancelled && setLoading(false))
    return () => { cancelled = true }
  }, [timeWindow, centerAccount])

  const inspectAccount = (accountId) => {
    const clean = accountId.trim()
    setCenterInput(clean)
    setCenterAccount(clean)
  }

  const transferEdges = (graph?.edges || []).filter((e) => e.type === 'TRANSFER')

  return (
    <div className="space-y-6">
      <div className="panel">
        <div className="panel-header">
          <div>
            <h2>Network Intelligence</h2>
            <p className="mt-1 text-sm text-slate-500">Explore any account’s transfer neighborhood or drill from detected laundering structures into Money Trail.</p>
          </div>
          <form
            className="flex flex-wrap items-center gap-2"
            onSubmit={(e) => { e.preventDefault(); inspectAccount(centerInput) }}
          >
            <input
              className="input"
              value={centerInput}
              onChange={(e) => setCenterInput(e.target.value)}
              placeholder="Account ID (e.g. ACC_0062268)"
              aria-label="Focus account ID"
            />
            <button type="submit" className="secondary-btn">Inspect account</button>
            {centerAccount && (
              <button type="button" className="secondary-btn" onClick={() => { setCenterAccount(''); setCenterInput('') }}>
                Top alert
              </button>
            )}
          </form>
        </div>

        {error && <div className="mx-4 mb-4 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700" role="alert">{error}</div>}

        <div className="grid gap-4 p-4 lg:grid-cols-2">
          <div className="rounded-lg border border-slate-200 p-4 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold text-slate-800">Focus account</span>
              {graph?.center_account && <span className="chip font-mono">{graph.center_account}</span>}
            </div>
            {loading ? (
              <div className="text-sm text-slate-500">Loading network…</div>
            ) : graph?.center_account ? (
              <>
                <div className="text-xs text-slate-600">
                  {centerAccount ? 'Selected account' : 'Highest-probability alert in the window'} ·{' '}
                  {graph.nodes.filter((n) => n.type === 'account').length - 1} counterparties ·{' '}
                  {graph.nodes.filter((n) => n.type === 'device').length} devices · {graph.edges.length} links
                  {' '}(click any blue counterparty node to re-center)
                </div>
                <EgoGraphSvg graph={graph} onSelectAccount={inspectAccount} />
              </>
            ) : (
              <div className="text-sm text-slate-500">{empty}</div>
            )}
          </div>

          <div className="space-y-4">
            <div className="rounded-lg border border-slate-200 p-4">
              <div className="text-sm font-semibold text-slate-800 mb-2">Whole network</div>
              {metrics ? (
                <div className="grid gap-3 sm:grid-cols-3 text-xs text-slate-600">
                  <div className="rounded bg-slate-50 p-2.5"><div>Accounts</div><strong className="text-sm text-slate-900">{(metrics.accounts ?? 0).toLocaleString()}</strong></div>
                  <div className="rounded bg-slate-50 p-2.5"><div>Transfer links</div><strong className="text-sm text-slate-900">{(metrics.transfer_links ?? 0).toLocaleString()}</strong></div>
                  <div className="rounded bg-slate-50 p-2.5"><div>Avg counterparties</div><strong className="text-sm text-slate-900">{metrics.average_counterparties}</strong></div>
                  <div className="rounded bg-slate-50 p-2.5"><div>Components</div><strong className="text-sm text-slate-900">{(metrics.connected_components ?? 0).toLocaleString()}</strong></div>
                  <div className="rounded bg-slate-50 p-2.5"><div>Largest component</div><strong className="text-sm text-slate-900">{(metrics.largest_component ?? 0).toLocaleString()}</strong></div>
                  <div className="rounded bg-slate-50 p-2.5"><div>Density</div><strong className="text-sm text-slate-900">{metrics.density}</strong></div>
                </div>
              ) : <div className="text-sm text-slate-500">Metrics unavailable.</div>}
            </div>

            {transferEdges.length > 0 && (
              <div className="rounded-lg border border-slate-200 p-4">
                <div className="text-sm font-semibold text-slate-800 mb-2">Top counterparty links (click to pivot)</div>
                <div className="max-h-44 overflow-y-auto divide-y divide-slate-100 text-xs">
                  {transferEdges.slice(0, 10).map((edge, i) => {
                    const other = edge.source === graph.center_account ? edge.target : edge.source
                    return (
                      <div key={i} className="flex items-center justify-between py-1.5 gap-2">
                        <button type="button" className="font-mono text-blue-700 hover:underline cursor-pointer" onClick={() => inspectAccount(other)}>
                          {edge.source} → {edge.target}
                        </button>
                        <span className="text-slate-600">{edge.count}× · {inr.format(edge.amount)}</span>
                      </div>
                    )
                  })}
                </div>
              </div>
            )}
          </div>
        </div>

        <div className="px-4 pb-4">
          <div className="text-sm font-semibold text-slate-800 mb-2">Detected laundering structures (click to view cases)</div>
          <div className="space-y-2 text-sm text-slate-600">
            {structures.map((item) => {
              const open = expandedType === item.type
              return (
                <div key={item.type} className="rounded-lg border border-slate-200 overflow-hidden">
                  <button
                    type="button"
                    onClick={() => setExpandedType(open ? '' : item.type)}
                    aria-expanded={open}
                    className="flex w-full items-center justify-between p-3 text-left hover:bg-slate-50 cursor-pointer"
                  >
                    <span className="font-medium text-slate-800">{item.type} · {item.count} case{item.count === 1 ? '' : 's'}</span>
                    <span className="font-medium text-rose-600">{inr.format(item.amount_at_risk)} at risk</span>
                  </button>
                  {open && item.examples?.length > 0 && (
                    <div className="border-t border-slate-200 bg-slate-50 px-3 py-2 flex flex-wrap gap-2">
                      {item.examples.map((ex) => (
                        <button
                          key={ex.case_id}
                          type="button"
                          onClick={() => onOpenTrail(ex.case_id)}
                          className="rounded border border-slate-200 bg-white px-2.5 py-1 text-xs hover:border-blue-400 cursor-pointer"
                        >
                          <strong className="text-blue-700">{ex.case_id}</strong> · {ex.accounts} accts · {inr.format(ex.amount_at_risk)}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )
            })}
            {!structures.length && <div>No structures detected.</div>}
          </div>
        </div>
      </div>
    </div>
  )
}
