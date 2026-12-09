const API_BASE = '/api'

export const WINDOWS = ['1h', '24h', '7d', 'all']
export const BANK_EMPTY = 'No data yet. Bank not started — press Start on the Live page.'
export const WINDOW_EMPTY = 'No data in this window yet.'
// Empty-state text: "Bank not started" only while the bank is stopped; a running bank just has nothing here yet.
export const emptyText = (bankRunning) => (bankRunning ? WINDOW_EMPTY : BANK_EMPTY)

export const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })

async function request(path, init) {
  const response = await fetch(`${API_BASE}${path}`, init)
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = data?.detail
    const error = new Error(typeof detail === 'string' ? detail : `${path.split('?')[0]} returned ${response.status}`)
    error.status = response.status
    throw error
  }
  return data
}

// GET /api<path>; every param (window included) is added to the query string, empty values skipped.
export function getJSON(path, params = {}) {
  const query = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') query.set(key, String(value))
  })
  const qs = query.toString()
  return request(qs ? `${path}${path.includes('?') ? '&' : '?'}${qs}` : path)
}

// State-changing routes require Content-Type: application/json (backend/guards.py).
export function sendJSON(method, path, body = {}) {
  return request(path, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
}

export const putJSON = (path, body) => sendJSON('PUT', path, body)

// Subscribes to /api/live/stream. Reconnects 3 s after an error (one pending timer at most).
// Returns a function that closes the stream for good.
export function openLiveStream(onTick, onAlert) {
  let source = null
  let timer = null
  let closed = false
  const connect = () => {
    timer = null
    source = new EventSource(`${API_BASE}/live/stream`)
    source.addEventListener('tick', (event) => onTick(JSON.parse(event.data)))
    source.addEventListener('alert', (event) => onAlert(JSON.parse(event.data)))
    source.onerror = () => {
      source.close()
      if (!closed && !timer) timer = setTimeout(connect, 3000)
    }
  }
  connect()
  return () => {
    closed = true
    clearTimeout(timer)
    source?.close()
  }
}
