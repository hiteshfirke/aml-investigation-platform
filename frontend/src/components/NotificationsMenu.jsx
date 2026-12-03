import { useEffect, useRef, useState } from 'react'

const inr = (value) => `₹${Number(value || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`

async function getJson(url) {
  const response = await fetch(url)
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(data.detail || `${response.status}`)
  return data
}

// What needs the analyst's attention in the selected simulation, built from live API data.
async function loadNotifications(simId) {
  const sim = encodeURIComponent(simId)
  const items = []
  try {
    const { runs = [] } = await getJson(`/api/agents/runs?sim_id=${sim}`)
    if (!runs.length) {
      items.push({ id: 'no-run', page: 'agents', alert: false, text: 'Agents have not been run on this simulation yet.' })
    } else {
      const latest = runs[0]
      const decisions = await getJson(`/api/agents/results?agent=decision&limit=1000&sim_id=${sim}&run_id=${encodeURIComponent(latest.run_id)}`)
      const high = (decisions.results || []).filter((row) => row.result_data?.risk_level === 'HIGH').length
      if (high) items.push({ id: 'high', page: 'agents', alert: true, text: `${high} High-risk accounts in the latest agent run` })
      items.push({ id: 'run', page: 'agents', alert: false, text: `Latest agent run: ${latest.finding_count} findings · ${new Date(latest.created_at).toLocaleString()}` })
    }
    const { cases = [] } = await getJson(`/api/agents/cases?sim_id=${sim}`)
    const waiting = cases.filter((item) => item.status === 'OPEN' || item.status === 'ESCALATED')
    if (waiting.length) {
      const escalated = waiting.filter((item) => item.status === 'ESCALATED').length
      items.push({ id: 'cases', page: 'cases', alert: true, text: `${waiting.length} cases open or escalated (${escalated} escalated)` })
    }
  } catch (error) {
    items.push({ id: 'db', page: 'agents', alert: true, text: `Agent findings and cases unavailable: ${error.message}` })
  }
  try {
    const trail = await getJson(`/api/simulations/${sim}/investigation-cases`)
    if (trail.cases?.length) {
      items.push({ id: 'trail', page: 'trail', alert: false, text: `${trail.cases.length} money-trail cases · ${inr(trail.total_amount_at_risk)} at risk` })
    }
  } catch {
    // The Money Trail page reports its own errors.
  }
  return items
}

export default function NotificationsMenu({ simId, refreshKey, onNavigate }) {
  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(false)
  const [opened, setOpened] = useState(0)
  const menu = useRef(null)

  useEffect(() => {
    if (!simId) {
      setItems([])
      return undefined
    }
    let cancelled = false
    setLoading(true)
    loadNotifications(simId)
      .then((loaded) => !cancelled && setItems(loaded))
      .finally(() => !cancelled && setLoading(false))
    return () => { cancelled = true }
  }, [simId, refreshKey, opened])

  useEffect(() => {
    const close = (event) => {
      if (menu.current?.open && !menu.current.contains(event.target)) menu.current.open = false
    }
    document.addEventListener('click', close)
    return () => document.removeEventListener('click', close)
  }, [])

  const alerts = items.filter((item) => item.alert).length

  return (
    <details ref={menu} className="notifications" onToggle={(event) => event.currentTarget.open && setOpened((n) => n + 1)}>
      <summary className="secondary-btn" aria-label={`Notifications${alerts ? `, ${alerts} need attention` : ''}`}>
        Notifications{alerts > 0 && <span className="notification-badge">{alerts}</span>}
      </summary>
      <div className="notification-panel" role="menu">
        {loading && <p className="notification-empty">Loading…</p>}
        {!loading && !items.length && <p className="notification-empty">Nothing needs attention.</p>}
        {!loading && items.map((item) => (
          <button
            key={item.id}
            type="button"
            role="menuitem"
            className={`notification-item ${item.alert ? 'alert' : ''}`}
            onClick={() => {
              menu.current.open = false
              onNavigate(item.page)
            }}
          >
            {item.text}
          </button>
        ))}
      </div>
    </details>
  )
}
