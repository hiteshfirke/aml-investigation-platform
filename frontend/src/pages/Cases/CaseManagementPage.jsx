import { useEffect, useMemo, useState } from 'react'
import { getJSON, sendJSON } from '../../api'

const STATUSES = ['OPEN', 'INVESTIGATING', 'ESCALATED', 'CLOSED']
const PRIORITIES = ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL']
const DISPOSITIONS = ['NONE', 'SUSPICIOUS', 'NOT_SUSPICIOUS', 'INSUFFICIENT_EVIDENCE']

export default function CaseManagementPage({ timeWindow, focus = null, onOpenTrail = null }) {
  const [cases, setCases] = useState([])
  const [openAlerts, setOpenAlerts] = useState([])
  const [newAlertId, setNewAlertId] = useState('')
  const [newPriority, setNewPriority] = useState('HIGH')
  const [statusFilter, setStatusFilter] = useState('ALL')
  const [priorityFilter, setPriorityFilter] = useState('ALL')
  const [search, setSearch] = useState('')

  useEffect(() => {
    if (focus) setSearch(focus.query)
  }, [focus])
  const [selectedCase, setSelectedCase] = useState(null)
  const [draft, setDraft] = useState(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  const loadCases = async () => {
    setLoading(true)
    setError('')
    try {
      const [caseRes, alertsRes] = await Promise.all([
        getJSON('/cases', { window: timeWindow }),
        getJSON('/live/alerts', { status: 'open', limit: 200 }),
      ])
      setCases(caseRes.cases || [])
      const uncased = (alertsRes || []).filter((a) => !a.case_id)
      setOpenAlerts(uncased)
      setNewAlertId((cur) => (uncased.some((a) => a.alert_id === cur) ? cur : (uncased[0]?.alert_id || '')))
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    setSelectedCase(null)
    setDraft(null)
    loadCases()
  }, [timeWindow])

  const filteredCases = useMemo(() => cases.filter((item) => {
    const query = search.trim().toLowerCase()
    return (statusFilter === 'ALL' || item.status === statusFilter)
      && (priorityFilter === 'ALL' || item.priority === priorityFilter)
      && (!query || [item.case_id, item.alert_id, item.assignee, item.disposition]
        .filter(Boolean).some((value) => String(value).toLowerCase().includes(query)))
  }), [cases, statusFilter, priorityFilter, search])

  const selectCase = (item) => {
    setSelectedCase(item)
    setDraft({
      status: item.status || 'OPEN',
      priority: item.priority || 'MEDIUM',
      disposition: item.disposition || 'NONE',
      assignee: item.assignee || '',
      notes: item.notes || '',
    })
    setMessage('')
  }

  const createFromAlert = async () => {
    if (!newAlertId) return
    setSaving(true)
    setError('')
    setMessage('')
    try {
      const created = await sendJSON('POST', '/cases', { alert_id: newAlertId, priority: newPriority, notes: '' })
      await loadCases()
      selectCase(created)
      setMessage(`Opened ${created.case_id}`)
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const saveCase = async () => {
    if (!selectedCase || !draft) return
    setSaving(true)
    setError('')
    setMessage('')
    try {
      const updated = await sendJSON('PATCH', `/cases/${encodeURIComponent(selectedCase.case_id)}`, draft)
      setCases((items) => items.map((item) => item.case_id === updated.case_id ? updated : item))
      setSelectedCase(updated)
      setMessage('Case updated successfully')
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const counts = STATUSES.reduce((acc, status) => {
    acc[status] = cases.filter((item) => item.status === status).length
    return acc
  }, {})

  return (
    <div className="space-y-6">
      <div className="panel">
        <div className="panel-header">
          <div>
            <h2>Case Management</h2>
            <p className="mt-1 text-sm text-slate-500">Investigate and disposition alerts seen in the selected window, or open a new case from an open alert.</p>
          </div>
          <button type="button" className="secondary-btn" onClick={loadCases}>Refresh cases</button>
        </div>
        {error && <div className="mx-4 mb-4 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">{error}</div>}
        <div className="grid gap-3 p-4 md:grid-cols-4">
          <div className="metric-card"><div className="metric-header"><span>Total cases</span></div><div className="metric-value">{cases.length}</div></div>
          {STATUSES.slice(0, 3).map((status) => (
            <div className="metric-card" key={status}><div className="metric-header"><span>{status}</span></div><div className="metric-value">{counts[status]}</div></div>
          ))}
        </div>
        {openAlerts.length > 0 && (
          <div className="mx-4 mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-xs font-medium text-slate-700">
              Open case from un-assigned alert ({openAlerts.length} waiting):
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <select className="input" value={newAlertId} onChange={(e) => setNewAlertId(e.target.value)} aria-label="Select alert to open case">
                {openAlerts.slice(0, 50).map((a) => (
                  <option key={a.alert_id} value={a.alert_id}>
                    {a.alert_id} · {a.account_id} ({Math.round((a.probability || 0) * 100)}%)
                  </option>
                ))}
              </select>
              <select className="input" value={newPriority} onChange={(e) => setNewPriority(e.target.value)} aria-label="New case priority">
                {PRIORITIES.map((p) => <option key={p} value={p}>{p}</option>)}
              </select>
              <button type="button" className="secondary-btn" disabled={saving || !newAlertId} onClick={createFromAlert}>
                Open case
              </button>
            </div>
          </div>
        )}
      </div>

      <div className="grid gap-6 xl:grid-cols-[1.35fr_0.65fr]">
        <div className="panel">
          <div className="panel-header">
            <h3>Investigation queue</h3>
            <div className="flex flex-wrap gap-2">
              <input className="input" placeholder="Search cases" value={search} onChange={(event) => setSearch(event.target.value)} />
              <select className="input" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)} aria-label="Filter cases by status">
                <option value="ALL">All statuses</option>
                {STATUSES.map((status) => <option key={status} value={status}>{status}</option>)}
              </select>
              <select className="input" value={priorityFilter} onChange={(event) => setPriorityFilter(event.target.value)} aria-label="Filter cases by priority">
                <option value="ALL">All priorities</option>
                {PRIORITIES.map((priority) => <option key={priority} value={priority}>{priority}</option>)}
              </select>
              {(search || statusFilter !== 'ALL' || priorityFilter !== 'ALL') && (
                <button type="button" className="secondary-btn" onClick={() => { setSearch(''); setStatusFilter('ALL'); setPriorityFilter('ALL') }}>
                  Clear
                </button>
              )}
            </div>
          </div>
          {loading ? <div className="p-4 text-sm text-slate-500">Loading cases…</div> : filteredCases.length === 0 ? (
            <div className="p-8 text-center text-sm text-slate-500">{cases.length ? 'No cases match the current filters.' : 'No cases in this window yet. Open one from an alert above or from Agent Intelligence.'}</div>
          ) : (
            <div className="divide-y divide-slate-100">
              {filteredCases.map((item) => (
                <button type="button" key={item.case_id} onClick={() => selectCase(item)} className={`w-full p-4 text-left transition hover:bg-slate-50 ${selectedCase?.case_id === item.case_id ? 'bg-slate-50' : ''}`}>
                  <div className="flex items-center justify-between gap-3">
                    <strong className="text-sm text-slate-900">{item.case_id}</strong>
                    <span className="chip">{item.priority}</span>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-3 text-xs text-slate-500">
                    <span>{item.status}</span><span>{item.disposition}</span><span>Alert: {item.alert_id}</span><span>{item.assignee || 'Unassigned'}</span>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="panel">
          <div className="panel-header">
            <h3>Case details</h3>
            {selectedCase && onOpenTrail && (
              <button type="button" className="secondary-btn" onClick={() => onOpenTrail(selectedCase.alert_id)}>
                View Money Trail
              </button>
            )}
          </div>
          {!draft ? <div className="p-6 text-sm text-slate-500">Select a case to review and update it.</div> : (
            <div className="space-y-4 p-4">
              <div className="text-xs text-slate-500">
                Case {selectedCase.case_id} · Alert {selectedCase.alert_id}
                {selectedCase.updated_at && ` · updated ${String(selectedCase.updated_at).replace('T', ' ').slice(0, 16)}`}
              </div>
              <label className="block text-sm text-slate-600">Status<select className="input mt-1 w-full" value={draft.status} onChange={(event) => setDraft({ ...draft, status: event.target.value })}>{STATUSES.map((value) => <option key={value}>{value}</option>)}</select></label>
              <label className="block text-sm text-slate-600">Priority<select className="input mt-1 w-full" value={draft.priority} onChange={(event) => setDraft({ ...draft, priority: event.target.value })}>{PRIORITIES.map((value) => <option key={value}>{value}</option>)}</select></label>
              <label className="block text-sm text-slate-600">Disposition<select className="input mt-1 w-full" value={draft.disposition} onChange={(event) => setDraft({ ...draft, disposition: event.target.value })}>{DISPOSITIONS.map((value) => <option key={value}>{value}</option>)}</select></label>
              <label className="block text-sm text-slate-600">Assignee<input className="input mt-1 w-full" value={draft.assignee} onChange={(event) => setDraft({ ...draft, assignee: event.target.value })} placeholder="Investigator name" /></label>
              <label className="block text-sm text-slate-600">Investigator notes<textarea className="input mt-1 min-h-32 w-full" value={draft.notes} onChange={(event) => setDraft({ ...draft, notes: event.target.value })} /></label>
              <button type="button" className="secondary-btn w-full" onClick={saveCase} disabled={saving}>{saving ? 'Saving…' : 'Save case'}</button>
              {message && <div className="text-sm text-emerald-700">{message}</div>}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
