import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { formatLap } from '../race'
import { useRealtimeEvents } from '../realtime'

// Live Leaderboard (P10.4): one session at a time. Organizers enter lap times and
// DNF/DSQ/DNS; results stay a draft (organizers only) until they press Publish.

export default function Leaderboard({ sessions, organizer }) {
  const [sessionId, setSessionId] = useState(null)
  // Default to the newest session in the list (the list is already filtered by tier).
  const current = sessions?.find((s) => s.id === sessionId) ?? sessions?.at(-1)
  return (
    <section className="race-section">
      <div className="race-section-head">
        <h3>Leaderboard</h3>
        {sessions?.length > 1 && (
          <select
            className="admin-search"
            value={current?.id ?? ''}
            onChange={(e) => setSessionId(Number(e.target.value))}
            aria-label="Session"
          >
            {sessions.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} · {s.tier}
              </option>
            ))}
          </select>
        )}
      </div>
      {sessions && !current && <p className="search-hint">No sessions yet.</p>}
      {current && <Results key={current.id} sessionId={current.id} organizer={organizer && !current.from_paddock} />}
    </section>
  )
}

function Results({ sessionId, organizer }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [laps, setLaps] = useState({}) // entry id -> lap time being typed

  const load = useCallback(() => {
    api(`/race/sessions/${sessionId}/results`).then(setData, (err) => setError(err.message))
  }, [sessionId])
  useEffect(load, [load])
  useRealtimeEvents((e) => (e.type === 'race.changed' || e.type === 'resync') && load())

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

  const addLap = (row) =>
    run(async () => {
      await api(`/race/entries/${row.entry_id}/laps`, { method: 'POST', body: { time: laps[row.entry_id] ?? '' } })
      setLaps({ ...laps, [row.entry_id]: '' })
    })
  const removeLap = (lap) => run(() => api(`/race/laps/${lap.id}`, { method: 'DELETE' }))
  const setResult = (row, value) =>
    run(() => api(`/race/entries/${row.entry_id}/result`, { method: 'PUT', body: { result_status: value || null } }))
  const publish = (on) => {
    if (on && !window.confirm('Publish these results to everyone? (Everyone gets one notification.)')) return
    run(() => api(`/race/sessions/${sessionId}/${on ? 'publish' : 'unpublish'}`, { method: 'POST' }))
  }

  if (!data) return error ? <p className="auth-error">{error}</p> : <p className="search-hint">Loading…</p>
  const draft = !data.published_at
  return (
    <article className="admin-card">
      <div className="admin-row-head">
        <strong>{data.name}</strong>
        <span className="tier-badge">{data.tier}</span>
        {draft ? <span className="slot-status">Draft</span> : <span className="slot-status st-on_track">Published</span>}
      </div>
      {error && <p className="auth-error">{error}</p>}
      {draft && !organizer ? (
        <p className="muted">Results will appear here when the organizers publish them.</p>
      ) : data.rows.length === 0 ? (
        <p className="muted">No teams in this session yet.</p>
      ) : (
        <ol className="lb-list">
          {data.rows.map((r) => (
            <li key={r.entry_id} className={r.rank === 1 ? 'lb-p1' : ''}>
              <div className="lb-main">
                <span className="lb-rank">{r.rank ? `P${r.rank}` : r.result_status ?? '–'}</span>
                <Link to={`/teams/${r.team_id}`} className="lb-team">
                  #{String(r.team_number).padStart(2, '0')} {r.team_name}
                </Link>
                <span className="lb-best">{formatLap(r.best_ms)}</span>
                <span className="lb-gap">{r.rank > 1 ? `+${(r.gap_ms / 1000).toFixed(3)}` : ''}</span>
              </div>
              {organizer && (
                <div className="lb-edit">
                  {r.laps.map((lap) => (
                    <span key={lap.id} className="lap-chip">
                      {formatLap(lap.ms)}
                      <button type="button" onClick={() => removeLap(lap)} disabled={busy} aria-label={`Delete lap ${formatLap(lap.ms)}`}>
                        ✕
                      </button>
                    </span>
                  ))}
                  <form
                    className="lap-form"
                    onSubmit={(e) => {
                      e.preventDefault()
                      addLap(r)
                    }}
                  >
                    <input
                      value={laps[r.entry_id] ?? ''}
                      onChange={(e) => setLaps({ ...laps, [r.entry_id]: e.target.value })}
                      placeholder="1:23.456"
                      inputMode="decimal"
                      aria-label={`New lap time for ${r.team_name}`}
                    />
                    <button type="submit" className="text-btn" disabled={busy || !laps[r.entry_id]}>
                      + Lap
                    </button>
                  </form>
                  <select
                    value={r.result_status ?? ''}
                    onChange={(e) => setResult(r, e.target.value)}
                    disabled={busy}
                    aria-label={`Status of ${r.team_name}`}
                  >
                    <option value="">Running</option>
                    <option>DNF</option>
                    <option>DNS</option>
                    <option>DSQ</option>
                  </select>
                </div>
              )}
            </li>
          ))}
        </ol>
      )}
      {organizer && (
        <div className="admin-actions">
          {draft ? (
            <button type="button" className="primary-btn" onClick={() => publish(true)} disabled={busy}>
              Publish results
            </button>
          ) : (
            <button type="button" className="text-btn" onClick={() => publish(false)} disabled={busy}>
              Back to draft
            </button>
          )}
        </div>
      )}
    </article>
  )
}
