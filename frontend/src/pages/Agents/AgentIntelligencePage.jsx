import { useEffect, useMemo, useState } from 'react'

const AGENTS = [
  { id: 'transaction', label: 'Transaction Agent', tone: 'blue', description: 'Scores every transfer with a trained XGBoost model and explains which signals drove it (rules if no model is trained).' },
  { id: 'behavior', label: 'Behavior Agent', tone: 'purple', description: 'Finds account behavior anomalies across devices, countries, and logins.' },
  { id: 'anomaly', label: 'Anomaly Agent', tone: 'purple', description: 'Flags accounts whose peak behaviour is furthest from normal (Isolation Forest + One-Class SVM, no labels).' },
  { id: 'graph', label: 'Graph Agent', tone: 'green', description: 'Identifies connected-network hotspots from Neo4j relationships.' },
  { id: 'similarity', label: 'Similarity Agent', tone: 'orange', description: 'Detects repeated transaction patterns by account and route.' },
  { id: 'osint', label: 'OSINT Agent', tone: 'yellow', description: 'Scores simulated company and beneficiary intelligence indicators.' },
  { id: 'scenario', label: 'Scenario Agent', tone: 'teal', description: 'Detects laundering typologies (structuring, mule rings, cycles, layering, funnels, shell pass-through, dormant reactivation, cross-border routes) from transfer patterns.' },
  { id: 'decision', label: 'Decision Agent', tone: 'red', description: 'Fuses every agent with learned weights into a High / Medium / Low risk level and a recommended action.' },
]

// Drivers arrive as {feature|signal, value, contribution|z_score}; other nested values as plain maps.
function formatItem(item) {
  if (!item || typeof item !== 'object') return String(item)
  const name = item.feature ?? item.signal
  if (name !== undefined) {
    if (item.contribution !== undefined) return `${name} = ${item.value} (${item.contribution >= 0 ? '+' : ''}${item.contribution})`
    if (item.z_score !== undefined) return `${name} = ${item.value} (z ${item.z_score})`
    return `${name} = ${item.value}`
  }
  return Object.entries(item).map(([key, value]) => `${key.replaceAll('_', ' ')} ${value}`).join(', ')
}

function formatRationale(value) {
  if (value === null || value === undefined) return '—'
  if (Array.isArray(value)) return value.map(formatItem).join(', ') || '—'
  return formatItem(value)
}

export default function AgentIntelligencePage({ refreshKey = 0, simId = '' }) {
  const [results, setResults] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [runs, setRuns] = useState([])
  const [selectedRun, setSelectedRun] = useState('')
  const [agentFilter, setAgentFilter] = useState('all')
  const [minimumRisk, setMinimumRisk] = useState(0)
  const [investigation, setInvestigation] = useState(null)
  const [investigationLoading, setInvestigationLoading] = useState(false)
  const [caseRecord, setCaseRecord] = useState(null)
  const [caseSaving, setCaseSaving] = useState(false)
  const [caseMessage, setCaseMessage] = useState('')

  const loadResults = async (requestedRun = selectedRun) => {
    setLoading(true)
    setError('')
    try {
      const runParams = new URLSearchParams()
      if (simId) runParams.set('sim_id', simId)
      const runsResponse = await fetch(`/api/agents/runs?${runParams.toString()}`)
      if (!runsResponse.ok) throw new Error('Agent runs are unavailable')
      const runData = await runsResponse.json()
      const availableRuns = runData.runs || []
      setRuns(availableRuns)
      const runToLoad = availableRuns.some((run) => run.run_id === requestedRun)
        ? requestedRun
        : (availableRuns[0]?.run_id || '')
      setSelectedRun(runToLoad)

      const agentResults = await Promise.all(AGENTS.map(async (agent) => {
        const params = new URLSearchParams({
          agent: agent.id,
          limit: '250',
        })
        if (simId) params.set('sim_id', simId)
        if (runToLoad) params.set('run_id', runToLoad)
        const response = await fetch(`/api/agents/results?${params.toString()}`)
        if (!response.ok) throw new Error('Agent results are unavailable')
        const data = await response.json()
        return data.results || []
      }))
      setResults(agentResults.flat())
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  // A new agent run or another simulation shows the newest run, not the one selected before.
  useEffect(() => {
    loadResults('')
  }, [refreshKey, simId])

  const grouped = useMemo(() => AGENTS.reduce((acc, agent) => {
    acc[agent.id] = results.filter((result) => (
      result.agent_name === agent.id
      && Number(result.result_data?.risk_score || 0) >= minimumRisk
    ))
    return acc
  }, {}), [results, minimumRisk])

  const filteredResults = results
    .filter((result) => agentFilter === 'all' || result.agent_name === agentFilter)
    .filter((result) => Number(result.result_data?.risk_score || 0) >= minimumRisk)
  const highestRisk = filteredResults
    .map((result) => ({ ...result, data: result.result_data || {} }))
    .sort((left, right) => (right.data.risk_score || 0) - (left.data.risk_score || 0))
    .slice(0, 8)

  const openInvestigation = async (result) => {
    setInvestigationLoading(true)
    setError('')
    try {
      const params = new URLSearchParams({ sim_id: simId })
      if (result.run_id) params.set('run_id', result.run_id)
      const response = await fetch(`/api/agents/investigations/${encodeURIComponent(result.result_id)}?${params.toString()}`)
      if (!response.ok) throw new Error('Investigation evidence is unavailable')
      const detail = await response.json()
      setInvestigation(detail)
      setCaseMessage('')
      const casesResponse = await fetch(`/api/agents/cases?sim_id=${encodeURIComponent(simId)}`)
      if (casesResponse.ok) {
        const caseData = await casesResponse.json()
        setCaseRecord((caseData.cases || []).find((item) => item.result_id === result.result_id) || null)
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setInvestigationLoading(false)
    }

  }

  const saveCase = async (changes = {}) => {
    if (!investigation?.finding || !simId) return
    setCaseSaving(true)
    setCaseMessage('')
    try {
      const method = caseRecord ? 'PATCH' : 'POST'
      const url = caseRecord ? `/api/agents/cases/${caseRecord.case_id}` : '/api/agents/cases'
      const payload = caseRecord
        ? { simulation_id: simId, ...changes }
        : {
            simulation_id: simId,
            result_id: investigation.finding.result_id,
            run_id: investigation.finding.run_id,
            priority: 'MEDIUM',
            notes: '',
          }
      const response = await fetch(url, {
        method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
      if (!response.ok) throw new Error('Unable to save case')
      setCaseRecord(await response.json())
      setCaseMessage(caseRecord ? 'Case updated' : 'Case created')
    } catch (err) {
      setCaseMessage(err.message)
    } finally {
      setCaseSaving(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="panel">
        <div className="panel-header">
          <div>
            <h2>Agent Intelligence</h2>
            <p className="mt-1 text-sm text-slate-500">Live findings persisted by the AML intelligence layer.</p>
          </div>
          <button type="button" className="secondary-btn" onClick={loadResults}>Refresh findings</button>
        </div>

        {error && <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">{error}</div>}
        {loading ? (
          <div className="p-4 text-sm text-slate-500">Loading agent findings…</div>
        ) : (
          <div className="grid gap-4 md:grid-cols-3">
            {AGENTS.map((agent) => (
              <div key={agent.id} className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                <div className="flex items-center justify-between gap-3">
                  <span className={`delta ${agent.tone}`}>{agent.label}</span>
                  <strong className="text-xl text-slate-900">{grouped[agent.id]?.length || 0}</strong>
                </div>
                <p className="mt-3 text-sm leading-6 text-slate-600">{agent.description}</p>
                <div className="mt-3 text-xs font-semibold uppercase tracking-wide text-slate-400">persisted findings</div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="panel">
        <div className="panel-header">
          <h2>Highest-risk findings</h2>
          <div className="flex items-center gap-2">
            <select className="input" value={selectedRun} onChange={(event) => {
              setSelectedRun(event.target.value)
              loadResults(event.target.value)
            }} aria-label="Agent run">
              {runs.length
                ? runs.map((run) => <option key={run.run_id} value={run.run_id}>{run.run_id} ({run.finding_count})</option>)
                : <option value="">No runs</option>}
            </select>
            <select className="input" value={agentFilter} onChange={(event) => setAgentFilter(event.target.value)} aria-label="Filter by agent">
              <option value="all">All agents</option>
              {AGENTS.map((agent) => <option key={agent.id} value={agent.id}>{agent.label}</option>)}
            </select>
            <select className="input" value={minimumRisk} onChange={(event) => setMinimumRisk(Number(event.target.value))} aria-label="Minimum risk">
              <option value={0}>Any risk</option>
              <option value={50}>Risk 50+</option>
              <option value={75}>Risk 75+</option>
            </select>
            <span className="chip">{filteredResults.length} findings</span>
          </div>
        </div>
        {highestRisk.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-400">
                <tr><th className="px-3 py-3">Agent</th><th className="px-3 py-3">Entity</th><th className="px-3 py-3">Finding</th><th className="px-3 py-3 text-right">Risk</th></tr>
              </thead>
              <tbody>
                {highestRisk.map((result) => (
                  <tr key={result.result_id} className="border-b border-slate-100 last:border-0">
                    <td className="px-3 py-3 font-medium capitalize text-slate-700">{result.agent_name}</td>
                    <td className="px-3 py-3 text-slate-600">
                      <button type="button" className="font-medium text-blue-700 hover:underline" onClick={() => openInvestigation(result)}>
                        {result.entity_id}
                      </button>
                    </td>
                    <td className="px-3 py-3 text-slate-600">{result.result_type.replaceAll('_', ' ')}</td>
                    <td className="px-3 py-3 text-right font-bold text-rose-600">{result.data.risk_score ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="p-4 text-sm text-slate-500">No persisted findings yet. Run the agents from the API first.</div>
        )}
      </div>

      {(investigationLoading || investigation) && (
        <div className="panel">
          <div className="panel-header">
            <div>
              <h2>Investigation evidence</h2>
              {investigation?.finding && (
                <p className="mt-1 text-sm text-slate-500">
                  {investigation.finding.agent_name} · {investigation.finding.entity_id} · {investigation.finding.result_type.replaceAll('_', ' ')}
                </p>
              )}
            </div>
            <button type="button" className="secondary-btn" onClick={() => setInvestigation(null)}>Close</button>
          </div>
          {investigationLoading ? (
            <div className="p-4 text-sm text-slate-500">Loading evidence…</div>
          ) : investigation && (
            <div className="grid gap-4 lg:grid-cols-3">
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                <h3 className="font-semibold text-slate-800">Finding rationale</h3>
                <dl className="mt-3 space-y-2 text-sm">
                  {Object.entries(investigation.finding.result_data || {}).map(([key, value]) => (
                    <div key={key} className="flex justify-between gap-3">
                      <dt className="text-slate-500">{key.replaceAll('_', ' ')}</dt>
                      <dd className="text-right font-medium text-slate-800">{formatRationale(value)}</dd>
                    </div>
                  ))}
                </dl>
              </div>
              <div className="rounded-xl border border-slate-200 p-4 lg:col-span-2">
                <h3 className="font-semibold text-slate-800">Related activity</h3>
                <div className="mt-3 grid gap-3 sm:grid-cols-4">
                  <div className="rounded-lg bg-slate-50 p-3 text-sm"><strong>{investigation.evidence.transactions?.length || 0}</strong><span className="ml-2 text-slate-500">transactions</span></div>
                  <div className="rounded-lg bg-slate-50 p-3 text-sm"><strong>{investigation.evidence.logins?.length || 0}</strong><span className="ml-2 text-slate-500">login events</span></div>
                  <div className="rounded-lg bg-slate-50 p-3 text-sm"><strong>{investigation.evidence.graph_neighbors?.length || 0}</strong><span className="ml-2 text-slate-500">graph neighbors</span></div>
                  <div className="rounded-lg bg-slate-50 p-3 text-sm"><strong>{investigation.evidence.osint?.length || 0}</strong><span className="ml-2 text-slate-500">OSINT records</span></div>
                </div>
                <div className="mt-4 space-y-2 text-xs text-slate-600">
                  {(investigation.evidence.transactions || []).slice(0, 5).map((transaction) => (
                    <div key={transaction.transaction_id} className="flex flex-wrap justify-between gap-2 rounded-lg border border-slate-100 p-2">
                      <span>{transaction.transaction_id}</span>
                      <span>{transaction.transaction_type}</span>
                      <span>{transaction.amount} {transaction.currency}</span>
                      <span>{transaction.timestamp}</span>
                    </div>
                  ))}
                  {(investigation.evidence.graph_neighbors || []).map((neighbor, index) => (
                    <div key={`${neighbor.entity_id}-${index}`} className="flex justify-between rounded-lg border border-slate-100 p-2">
                      <span>{neighbor.relationship}</span><span>{neighbor.entity_type}: {neighbor.entity_id}</span>
                    </div>
                  ))}
                  {(investigation.evidence.osint || []).map((record) => (
                    <div key={record.company_id || record.beneficiary_id} className="flex flex-wrap justify-between gap-2 rounded-lg border border-slate-100 p-2">
                      <span>{record.company_id || record.beneficiary_id}</span>
                      <span>{record.risk_profile}</span>
                      <span>{record.industry || record.beneficiary_type}</span>
                      <span>{record.country}</span>
                    </div>
                  ))}
                </div>
                <div className="rounded-xl border border-slate-200 bg-amber-50 p-4 lg:col-span-3">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <h3 className="font-semibold text-slate-800">Investigation case</h3>
                      <p className="mt-1 text-sm text-slate-600">
                        {caseRecord ? `${caseRecord.case_id} · ${caseRecord.status}` : 'No case created for this finding'}
                      </p>
                    </div>
                    {!caseRecord ? (
                      <button type="button" className="primary-btn" disabled={caseSaving} onClick={() => saveCase()}>
                        {caseSaving ? 'Creating…' : 'Create case'}
                      </button>
                    ) : (
                      <div className="flex flex-wrap items-center gap-2">
                        <select className="input" value={caseRecord.status} disabled={caseSaving} onChange={(event) => saveCase({ status: event.target.value })} aria-label="Case status">
                          <option value="OPEN">Open</option>
                          <option value="INVESTIGATING">Investigating</option>
                          <option value="ESCALATED">Escalated</option>
                          <option value="CLOSED">Closed</option>
                        </select>
                        <select className="input" value={caseRecord.disposition} disabled={caseSaving} onChange={(event) => saveCase({ disposition: event.target.value })} aria-label="Case disposition">
                          <option value="NONE">No disposition</option>
                          <option value="SUSPICIOUS">Suspicious</option>
                          <option value="NOT_SUSPICIOUS">Not suspicious</option>
                          <option value="INSUFFICIENT_EVIDENCE">Insufficient evidence</option>
                        </select>
                      </div>
                    )}
                  </div>
                  {caseRecord && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      <input className="input min-w-64 flex-1" defaultValue={caseRecord.notes} placeholder="Investigator notes" id="case-notes" />
                      <button type="button" className="secondary-btn" disabled={caseSaving} onClick={() => saveCase({ notes: document.getElementById('case-notes')?.value || '' })}>Save notes</button>
                    </div>
                  )}
                  {caseMessage && <div className="mt-2 text-sm text-slate-600">{caseMessage}</div>}
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
