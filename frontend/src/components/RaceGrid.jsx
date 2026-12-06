import { useState } from 'react'
import { api } from '../api'
import { SLOT_LABELS, teamLabel } from '../race'
import { fromLocalInput, timeOf, toLocalInput } from '../time'

// Call to Grid (P10.3): run order per session. Organizers create sessions, edit the order,
// call / delay / skip teams; a team sees its next slot on top.
const TIERS = ['COCKPIT', 'AUTONOMA']
const ACTIVE = ['waiting', 'called', 'on_track']

const when = (e) =>
  e.planned_at
    ? `${new Date(e.planned_at).toLocaleDateString('en', { weekday: 'short' })} ${timeOf(e.planned_at)}`
    : 'no time'

export function MySlot({ sessions, teamId }) {
  if (!teamId || !sessions) return null
  const mine = sessions
    .flatMap((s) => s.entries.filter((e) => e.team_id === teamId && ACTIVE.includes(e.status)).map((e) => ({ ...e, session: s })))
    .sort((a, b) => (a.planned_at ?? '9').localeCompare(b.planned_at ?? '9'))
  const next = mine[0]
  return (
    <section className={`admin-card my-slot ${next?.status === 'called' ? 'is-called' : ''}`}>
      <h3>Your next slot</h3>
      {next ? (
        <>
          <strong className="my-slot-session">{next.session.name}</strong>
          <span>
            {when(next)} · position {next.position + 1} · <span className={`slot-status st-${next.status}`}>{SLOT_LABELS[next.status]}</span>
          </span>
          {next.status === 'called' && <span className="my-slot-go">Go to the grid now.</span>}
        </>
      ) : (
        <span className="muted">Nothing planned for your team yet.</span>
      )}
    </section>
  )
}

export default function RaceGrid({ sessions, organizer, tier, teams }) {
  const [form, setForm] = useState(null) // new session { name, tier }
  const [error, setError] = useState('')
  const shown = (sessions ?? []).filter((s) => !tier || s.tier === tier)

  async function create(e) {
    e.preventDefault()
    try {
      await api('/race/sessions', { method: 'POST', body: form })
      setForm(null)
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <section className="race-section">
      <div className="race-section-head">
        <h3>Call to grid</h3>
        {organizer && !form && (
          <button type="button" className="text-btn" onClick={() => setForm({ name: '', tier: tier || 'COCKPIT' })}>
            + Session
          </button>
        )}
      </div>
      {error && <p className="auth-error">{error}</p>}
      {form && (
        <form className="admin-card admin-form" onSubmit={create}>
          <input
            placeholder="Session name, e.g. Qualifying"
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
            maxLength={60}
            required
            autoFocus
          />
          <select value={form.tier} onChange={(e) => setForm({ ...form, tier: e.target.value })} aria-label="Tier">
            {TIERS.map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>
          <button type="submit" className="primary-btn">
            Create
          </button>
          <button type="button" className="text-btn" onClick={() => setForm(null)}>
            Cancel
          </button>
        </form>
      )}
      {sessions && shown.length === 0 && <p className="search-hint">No sessions yet.</p>}
      {shown.map((s) => (
        <SessionCard key={s.id} session={s} organizer={organizer && !s.from_paddock} teams={teams} />
      ))}
    </section>
  )
}

function SessionCard({ session, organizer, teams }) {
  const [editing, setEditing] = useState(null) // [{team_id, team_name, team_number, planned}] while editing
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function run(fn) {
    setBusy(true)
    setError('')
    try {
      await fn()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const setStatus = (e, status) => run(() => api(`/race/entries/${e.id}/status`, { method: 'POST', body: { status } }))
  const delay = (minutes) => run(() => api(`/race/sessions/${session.id}/delay`, { method: 'POST', body: { minutes } }))
  const remove = () =>
    window.confirm(`Delete “${session.name}” and its run order?`) &&
    run(() => api(`/race/sessions/${session.id}`, { method: 'DELETE' }))

  function startEdit() {
    setEditing(session.entries.map((e) => ({ ...e, planned: toLocalInput(e.planned_at) })))
  }
  function move(i, d) {
    const next = [...editing]
    ;[next[i], next[i + d]] = [next[i + d], next[i]]
    setEditing(next)
  }
  const save = () =>
    run(async () => {
      await api(`/race/sessions/${session.id}/entries`, {
        method: 'PUT',
        body: { entries: editing.map((e) => ({ team_id: e.team_id, planned_at: fromLocalInput(e.planned) })) },
      })
      setEditing(null)
    })

  const free = (teams ?? []).filter((t) => t.tier === session.tier && !editing?.some((e) => e.team_id === t.id))

  return (
    <article className="admin-card session-card">
      <div className="admin-row-head">
        <strong>{session.name}</strong>
        <span className="tier-badge">{session.tier}</span>
        {session.from_paddock && <span className="tier-badge paddock-badge" title="Run order, times and results come from JAGP Paddock">PADDOCK</span>}
      </div>
      {session.from_paddock && <p className="muted paddock-note">From JAGP Paddock: organizers change the run order and times there.</p>}
      {error && <p className="auth-error">{error}</p>}

      {editing ? (
        <>
          <ol className="grid-edit">
            {editing.map((e, i) => (
              <li key={e.team_id}>
                <span className="grid-pos">{i + 1}</span>
                <span className="grid-team">{teamLabel(e)}</span>
                <input
                  type="datetime-local"
                  value={e.planned}
                  aria-label={`Planned time for ${e.team_name}`}
                  onChange={(ev) => setEditing(editing.map((x, j) => (j === i ? { ...x, planned: ev.target.value } : x)))}
                />
                <button type="button" className="icon-btn" onClick={() => move(i, -1)} disabled={i === 0} aria-label="Move up">
                  ↑
                </button>
                <button type="button" className="icon-btn" onClick={() => move(i, 1)} disabled={i === editing.length - 1} aria-label="Move down">
                  ↓
                </button>
                <button type="button" className="icon-btn" onClick={() => setEditing(editing.filter((_, j) => j !== i))} aria-label={`Remove ${e.team_name}`}>
                  ✕
                </button>
              </li>
            ))}
          </ol>
          {free.length > 0 && (
            <select
              className="admin-search"
              value=""
              aria-label="Add a team"
              onChange={(ev) => {
                const t = free.find((x) => x.id === Number(ev.target.value))
                const last = editing.at(-1)?.planned
                setEditing([...editing, { team_id: t.id, team_name: t.name, team_number: t.number, planned: last ?? '' }])
              }}
            >
              <option value="">+ Add team…</option>
              {free.map((t) => (
                <option key={t.id} value={t.id}>
                  #{String(t.number).padStart(2, '0')} {t.name}
                </option>
              ))}
            </select>
          )}
          <div className="admin-actions">
            <button type="button" className="primary-btn" onClick={save} disabled={busy}>
              Save order
            </button>
            <button type="button" className="text-btn" onClick={() => setEditing(null)}>
              Cancel
            </button>
          </div>
        </>
      ) : (
        <>
          {session.entries.length === 0 && <p className="muted">No teams in this session yet.</p>}
          <ol className="grid-list">
            {session.entries.map((e) => (
              <li key={e.id} className={`st-row-${e.status}`}>
                <span className="grid-pos">{e.position + 1}</span>
                <span className="grid-team">{teamLabel(e)}</span>
                <span className="grid-time">{when(e)}</span>
                <span className={`slot-status st-${e.status}`}>{SLOT_LABELS[e.status]}</span>
                {organizer && (
                  <span className="grid-actions">
                    {e.status === 'waiting' && (
                      <button type="button" className="text-btn" onClick={() => setStatus(e, 'called')} disabled={busy} title="Push to this team now">
                        📣 Call
                      </button>
                    )}
                    {e.status === 'called' && (
                      <button type="button" className="text-btn" onClick={() => setStatus(e, 'on_track')} disabled={busy}>
                        On track
                      </button>
                    )}
                    {e.status === 'on_track' && (
                      <button type="button" className="text-btn" onClick={() => setStatus(e, 'done')} disabled={busy}>
                        Done
                      </button>
                    )}
                    {ACTIVE.includes(e.status) ? (
                      <button type="button" className="text-btn danger-text" onClick={() => setStatus(e, 'skipped')} disabled={busy}>
                        Skip
                      </button>
                    ) : (
                      <button type="button" className="text-btn" onClick={() => setStatus(e, 'waiting')} disabled={busy}>
                        Reset
                      </button>
                    )}
                  </span>
                )}
              </li>
            ))}
          </ol>
          {organizer && (
            <div className="admin-actions">
              <button type="button" className="text-btn" onClick={startEdit}>
                Edit order
              </button>
              <button type="button" className="text-btn" onClick={() => delay(5)} disabled={busy} title="Shift every slot that hasn't run by 5 minutes">
                Delay +5 min
              </button>
              <button type="button" className="text-btn danger-text" onClick={remove} disabled={busy}>
                Delete
              </button>
            </div>
          )}
        </>
      )}
    </article>
  )
}
