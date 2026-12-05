import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import { useRealtimeEvents } from '../realtime'
import { dayKey, timeOf } from '../time'

// Schedule (/schedule): events grouped by day, the one happening now highlighted.
// The server only sends events for my audience (all / my tier / organizers).
// Admins add, edit and delete events here.
const AUDIENCES = { all: 'Everyone', COCKPIT: 'COCKPIT', AUTONOMA: 'AUTONOMA', organizers: 'Organizers' }
const DEFAULT_MINUTES = 60 // an event without an end time counts as "now" for an hour
const EMPTY = { title: '', starts_at: '', ends_at: '', location: '', audience: 'all' }

// <input type="datetime-local"> works in local time without a timezone: convert both ways.
const pad = (n) => String(n).padStart(2, '0')
function toLocalInput(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}
const fromLocalInput = (v) => (v ? new Date(v).toISOString() : null)

const endOf = (e) =>
  new Date(e.ends_at ?? new Date(e.starts_at).getTime() + DEFAULT_MINUTES * 60_000)

function dayTitle(iso) {
  const label = new Date(iso).toLocaleDateString('en', { weekday: 'long', day: 'numeric', month: 'long' })
  return dayKey(iso) === dayKey(new Date().toISOString()) ? `Today · ${label}` : label
}

export default function Schedule() {
  const { user } = useAuth()
  const isAdmin = user.role === 'admin'
  const [events, setEvents] = useState(null)
  const [error, setError] = useState('')
  const [now, setNow] = useState(() => Date.now())
  const [form, setForm] = useState(null) // null = closed; {id?, ...fields} = adding/editing
  const [busy, setBusy] = useState(false)
  const scrolled = useRef(false)

  const load = useCallback(async () => {
    try {
      setEvents(await api('/schedule'))
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }, [])
  useEffect(() => {
    load()
  }, [load])
  useRealtimeEvents((event) => {
    if (event.type === 'schedule.changed' || event.type === 'resync') load()
  })
  // Re-check "now" every 30 s so the highlight moves on its own.
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 30_000)
    return () => clearInterval(t)
  }, [])

  const isNow = (e) => new Date(e.starts_at) <= now && now < endOf(e)
  const next = events?.find((e) => new Date(e.starts_at) > now)

  // On first load, scroll to what's happening now (or next).
  const focusRef = useCallback((el) => {
    if (el && !scrolled.current) {
      scrolled.current = true
      el.scrollIntoView({ block: 'center' })
    }
  }, [])

  async function save(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const body = {
        title: form.title,
        starts_at: fromLocalInput(form.starts_at),
        ends_at: fromLocalInput(form.ends_at),
        location: form.location,
        audience: form.audience,
      }
      if (form.id) await api(`/schedule/${form.id}`, { method: 'PUT', body })
      else await api('/schedule', { method: 'POST', body })
      setForm(null)
      await load()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function remove(ev) {
    if (!window.confirm(`Delete “${ev.title}”?`)) return
    try {
      await api(`/schedule/${ev.id}`, { method: 'DELETE' })
      await load()
    } catch (err) {
      setError(err.message)
    }
  }

  const edit = (ev) =>
    setForm({
      id: ev.id,
      title: ev.title,
      starts_at: toLocalInput(ev.starts_at),
      ends_at: toLocalInput(ev.ends_at),
      location: ev.location ?? '',
      audience: ev.audience,
    })

  // Group by local day (events come sorted by start time).
  const days = []
  for (const ev of events ?? []) {
    const k = dayKey(ev.starts_at)
    if (days.at(-1)?.key !== k) days.push({ key: k, iso: ev.starts_at, items: [] })
    days.at(-1).items.push(ev)
  }

  return (
    <div className="conversation schedule-page">
      <header className="topbar conversation-header">
        <Link to="/" className="icon-btn back-btn mobile-only" aria-label="Back to chats">
          ←
        </Link>
        <strong>Schedule</strong>
        {isAdmin && !form && (
          <button type="button" className="text-btn header-action" onClick={() => setForm({ ...EMPTY })}>
            + Add event
          </button>
        )}
      </header>

      <div className="admin-body">
        {error && <p className="auth-error">{error}</p>}

        {form && (
          <form className="admin-card schedule-form" onSubmit={save}>
            <h3>{form.id ? 'Edit event' : 'New event'}</h3>
            <input
              placeholder="Title"
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })}
              maxLength={100}
              required
            />
            <label>
              Starts
              <input
                type="datetime-local"
                value={form.starts_at}
                onChange={(e) => setForm({ ...form, starts_at: e.target.value })}
                required
              />
            </label>
            <label>
              Ends (optional)
              <input
                type="datetime-local"
                value={form.ends_at}
                min={form.starts_at}
                onChange={(e) => setForm({ ...form, ends_at: e.target.value })}
              />
            </label>
            <input
              placeholder="Location (optional)"
              value={form.location}
              onChange={(e) => setForm({ ...form, location: e.target.value })}
              maxLength={100}
            />
            <label>
              Who sees it
              <select value={form.audience} onChange={(e) => setForm({ ...form, audience: e.target.value })}>
                {Object.entries(AUDIENCES).map(([v, label]) => (
                  <option key={v} value={v}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <div className="admin-actions">
              <button type="submit" className="primary-btn" disabled={busy}>
                {busy ? 'Saving…' : 'Save'}
              </button>
              <button type="button" className="text-btn" onClick={() => setForm(null)}>
                Cancel
              </button>
            </div>
          </form>
        )}

        {events === null && !error && <p className="search-hint">Loading…</p>}
        {events?.length === 0 && <p className="search-hint">Nothing on the schedule yet.</p>}

        {days.map((day) => (
          <section key={day.key} className="schedule-day">
            <h3 className="schedule-day-title">{dayTitle(day.iso)}</h3>
            <ul className="schedule-list">
              {day.items.map((ev) => {
                const live = isNow(ev)
                const upNext = !live && ev === next
                const past = !live && endOf(ev) <= now
                return (
                  <li
                    key={ev.id}
                    ref={live || upNext ? focusRef : undefined}
                    className={`schedule-item ${live ? 'is-now' : ''} ${upNext ? 'is-next' : ''} ${past ? 'is-past' : ''}`}
                  >
                    <div className="schedule-time">
                      <span>{timeOf(ev.starts_at)}</span>
                      {ev.ends_at && <span className="muted">{timeOf(ev.ends_at)}</span>}
                    </div>
                    <div className="schedule-main">
                      <div className="admin-row-head">
                        <strong>{ev.title}</strong>
                        {live && <span className="live-badge">NOW</span>}
                        {upNext && <span className="tier-badge">NEXT</span>}
                        {ev.audience !== 'all' && <span className="tier-badge">{AUDIENCES[ev.audience]}</span>}
                      </div>
                      {ev.location && <span className="muted">📍 {ev.location}</span>}
                      {isAdmin && (
                        <div className="admin-actions">
                          <button type="button" className="text-btn" onClick={() => edit(ev)}>
                            Edit
                          </button>
                          <button type="button" className="text-btn danger-text" onClick={() => remove(ev)}>
                            Delete
                          </button>
                        </div>
                      )}
                    </div>
                  </li>
                )
              })}
            </ul>
          </section>
        ))}
      </div>
    </div>
  )
}
