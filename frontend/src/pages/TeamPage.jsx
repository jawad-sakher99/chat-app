import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import Avatar, { displayName } from '../components/Avatar'
import { formatLap } from '../race'
import { useRealtimeEvents } from '../realtime'

// Team page (/teams/:id, P10.8): photos, description, members, published results.
// The team's own members and admins can edit it.
export default function TeamPage({ teamId }) {
  const navigate = useNavigate()
  const [team, setTeam] = useState(null)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState(null) // description draft
  const [busy, setBusy] = useState(false)
  const fileInput = useRef(null)
  const photoKind = useRef('team')

  const load = useCallback(() => {
    api(`/teams/${teamId}`).then(setTeam, (err) => setError(err.message))
  }, [teamId])
  useEffect(load, [load])
  useRealtimeEvents((e) => (e.type === 'race.changed' || e.type === 'resync') && load())

  async function run(fn) {
    setBusy(true)
    setError('')
    try {
      setTeam(await fn())
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const saveDescription = () =>
    run(async () => {
      const t = await api(`/teams/${teamId}`, { method: 'PATCH', body: { description: editing } })
      setEditing(null)
      return t
    })

  function pickPhoto(kind) {
    photoKind.current = kind
    fileInput.current.click()
  }
  function uploadPhoto(file) {
    if (!file) return
    const form = new FormData()
    form.append('file', file)
    run(() => api(`/teams/${teamId}/photos/${photoKind.current}`, { method: 'PUT', body: form }))
  }
  const removePhoto = (kind) => run(() => api(`/teams/${teamId}/photos/${kind}`, { method: 'DELETE' }))

  const back = () => (window.history.length > 1 ? navigate(-1) : navigate('/race'))

  if (!team) {
    return (
      <div className="conversation">
        <p className={error ? 'auth-error list-error' : 'search-hint'}>{error || 'Loading…'}</p>
      </div>
    )
  }

  const photo = (kind, url, label) => (
    <figure className="team-photo">
      {url ? <img src={url} alt={label} onError={load} /> : <div className="team-photo-empty">{label}</div>}
      {team.can_edit && (
        <figcaption>
          <button type="button" className="text-btn" onClick={() => pickPhoto(kind)} disabled={busy}>
            {url ? 'Change' : 'Add'} {label.toLowerCase()}
          </button>
          {url && (
            <button type="button" className="text-btn danger-text" onClick={() => removePhoto(kind)} disabled={busy}>
              Remove
            </button>
          )}
        </figcaption>
      )}
    </figure>
  )

  return (
    <div className="conversation team-page">
      <header className="topbar conversation-header">
        <button type="button" className="icon-btn back-btn" onClick={back} aria-label="Back">
          ←
        </button>
        <strong>
          #{String(team.number).padStart(2, '0')} {team.name}
        </strong>
        <span className="tier-badge">{team.tier}</span>
        {team.chat_id && (
          <Link to={`/chats/${team.chat_id}`} className="text-btn header-action">
            Team chat
          </Link>
        )}
      </header>
      <div className="admin-body">
        {error && <p className="auth-error">{error}</p>}
        <div className="team-photos">
          {photo('team', team.photo_url, 'Team photo')}
          {photo('car', team.car_photo_url, 'Car photo')}
        </div>
        <input
          ref={fileInput}
          type="file"
          accept="image/jpeg,image/png,image/webp"
          hidden
          onChange={(e) => {
            uploadPhoto(e.target.files?.[0])
            e.target.value = ''
          }}
        />

        <section className="admin-card">
          <h3>About</h3>
          {editing !== null ? (
            <>
              <textarea
                className="team-about-input"
                value={editing}
                onChange={(e) => setEditing(e.target.value)}
                maxLength={300}
                rows={4}
                aria-label="Team description"
                autoFocus
              />
              <div className="admin-actions">
                <button type="button" className="primary-btn" onClick={saveDescription} disabled={busy}>
                  Save
                </button>
                <button type="button" className="text-btn" onClick={() => setEditing(null)}>
                  Cancel
                </button>
              </div>
            </>
          ) : (
            <>
              <p className={team.description ? 'team-about' : 'muted'}>{team.description || 'No description yet.'}</p>
              {team.can_edit && (
                <button type="button" className="text-btn" onClick={() => setEditing(team.description ?? '')}>
                  Edit
                </button>
              )}
            </>
          )}
        </section>

        <section className="admin-card">
          <h3>Members ({team.members.length})</h3>
          <ul className="stat-list">
            {team.members.map((m) => (
              <li key={m.id}>
                <span className="team-member">
                  <Avatar user={m} size={28} />
                  {displayName(m)} <span className="muted">@{m.username}</span>
                </span>
                {m.role !== 'participant' && <span className="tier-badge">{m.role}</span>}
              </li>
            ))}
            {team.members.length === 0 && <li className="muted">No members yet.</li>}
          </ul>
        </section>

        <section className="admin-card">
          <h3>Results</h3>
          <ul className="stat-list">
            {team.results.map((r) => (
              <li key={r.session_id}>
                <span>{r.session_name}</span>
                <span className="stat-num">
                  {r.rank ? `P${r.rank}/${r.teams_in_session}` : r.result_status ?? '–'} · {formatLap(r.best_ms)}
                </span>
              </li>
            ))}
            {team.results.length === 0 && <li className="muted">No published results yet.</li>}
          </ul>
        </section>
      </div>
    </div>
  )
}
