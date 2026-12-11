import { useEffect, useRef, useState } from 'react'
import { getJSON, inr } from '../api'

// What needs the analyst's attention in the selected window, built from live API data.
async function loadNotifications(timeWindow) {
  const params = { window: timeWindow }
  const items = []
  try {
    const { runs = [] } = await getJSON('/agents/runs', params)
    if (!runs.length) {
      items.push({ id: 'no-run', page: 'live', alert: false, text: 'No agent findings in this window. If the bank is not started, press Start on the Live page.' })
    } else {
      const decisions = await getJSON('/agents/results', { ...params, agent: 'decision', limit: 1000, sort: 'score' })
      const high = (decisions.results || []).filter((row) => row.result_data?.risk_level === 'HIGH').length
      if (high) items.push({ id: 'high', page: 'agents', alert: true, text: `${high} High-risk accounts in this window` })
      items.push({ id: 'run', page: 'agents', alert: false, text: `${runs[0].finding_count} agent findings · latest ${new Date(runs[0].created_at).toLocaleString()} (bank time)` })
    }
    const { cases = [] } = await getJSON('/cases', params)
    const waiting = cases.filter((item) => item.status === 'OPEN' || item.status === 'ESCALATED')
    if (waiting.length) {
      const escalated = waiting.filter((item) => item.status === 'ESCALATED').length
      items.push({ id: 'cases', page: 'cases', alert: true, text: `${waiting.length} cases open or escalated (${escalated} escalated)` })
    }
  } catch (error) {
    items.push({ id: 'db', page: 'agents', alert: true, text: `Agent findings and cases unavailable: ${error.message}` })
  }
  try {
    const trail = await getJSON('/investigation-cases', params)
    if (trail.cases?.length) {
      items.push({ id: 'trail', page: 'trail', alert: false, text: `${trail.cases.length} money-trail cases · ${inr.format(trail.total_amount_at_risk)} at risk` })
    }
  } catch {
    // The Money Trail page reports its own errors.
  }
  return items
}

export default function NotificationsMenu({ timeWindow, onNavigate }) {
  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(false)
  const [opened, setOpened] = useState(0)
  const menu = useRef(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    loadNotifications(timeWindow)
      .then((loaded) => !cancelled && setItems(loaded))
      .finally(() => !cancelled && setLoading(false))
    return () => { cancelled = true }
  }, [timeWindow, opened])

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
