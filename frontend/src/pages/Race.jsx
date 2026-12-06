import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import { isOrganizer } from '../chats'
import { FLAGS, useRaceSessions, useTrackFlag } from '../race'
import RaceGrid, { MySlot } from '../components/RaceGrid'
import Leaderboard from '../components/Leaderboard'
import Bracket from '../components/Bracket'
import { useRealtimeEvents } from '../realtime'
import { timeOf } from '../time'

// Race tab (/race): track flag, call to grid, leaderboard.
export default function Race() {
  const { user } = useAuth()
  const organizer = isOrganizer(user)
  const { sessions, error } = useRaceSessions()
  const [teams, setTeams] = useState(null)
  const [tier, setTier] = useState(null) // null = all tiers
  useEffect(() => {
    api('/race/teams').then((list) => {
      setTeams(list)
      // Participants start on their own tier.
      const mine = list.find((t) => t.id === user.team_id)
      if (mine) setTier(mine.tier)
    }, () => {})
  }, [user.team_id])

  return (
    <div className="conversation race-page">
      <header className="topbar conversation-header">
        <Link to="/" className="icon-btn back-btn mobile-only" aria-label="Back to chats">
          ←
        </Link>
        <strong>Race</strong>
      </header>
      <div className="admin-body">
        <TrackFlagCard organizer={organizer} />
        <MySlot sessions={sessions} teamId={user.team_id} />
        <div className="tier-tabs" role="group" aria-label="Tier">
          {[null, 'COCKPIT', 'AUTONOMA'].map((t) => (
            <button key={t ?? 'all'} type="button" className={tier === t ? 'active' : ''} aria-pressed={tier === t} onClick={() => setTier(t)}>
              {t ?? 'All'}
            </button>
          ))}
        </div>
        {error && <p className="auth-error">{error}</p>}
        <RaceGrid sessions={sessions} organizer={organizer} tier={tier} teams={teams} />
        <Leaderboard sessions={sessions?.filter((s) => !tier || s.tier === tier)} organizer={organizer} />
        <Bracket tier={tier} myTeamId={user.team_id} />
      </div>
    </div>
  )
}

function TrackFlagCard({ organizer }) {
  const flag = useTrackFlag()
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [history, setHistory] = useState([])

  const loadHistory = useCallback(() => {
    if (organizer) api('/race/flag/history').then(setHistory, () => {})
  }, [organizer])
  useEffect(loadHistory, [loadHistory])
  useRealtimeEvents((e) => e.type === 'flag' && loadHistory())

  async function setFlag(value) {
    if (!window.confirm(`Show ${FLAGS[value].label} to everyone and notify them?`)) return
    setBusy(true)
    setError('')
    try {
      await api('/race/flag', { method: 'POST', body: { flag: value, message: message || null } })
      setMessage('')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  if (!flag) return <p className="search-hint">Loading…</p>
  const f = FLAGS[flag.flag]
  return (
    <section className="admin-card">
      <h3>Track status</h3>
      <div className={`flag-card flag-${flag.flag}`}>
        <span className="flag-icon" aria-hidden="true">{f.icon}</span>
        <div>
          <strong>{f.label}</strong>
          <span>{flag.message || f.text}</span>
          {flag.created_at && (
            <span className="muted">
              {timeOf(flag.created_at)}
              {flag.set_by_name && ` · ${flag.set_by_name}`}
            </span>
          )}
        </div>
      </div>
      {organizer && (
        <>
          <input
            className="flag-message"
            placeholder="Short message (optional), e.g. debris in turn 3"
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            maxLength={140}
          />
          <div className="flag-buttons">
            {Object.entries(FLAGS).map(([value, x]) => (
              <button
                key={value}
                type="button"
                className={`flag-btn flag-${value}`}
                onClick={() => setFlag(value)}
                disabled={busy}
              >
                {x.icon} {value}
              </button>
            ))}
          </div>
          {error && <p className="auth-error">{error}</p>}
          {history.length > 0 && (
            <details className="flag-history">
              <summary>History</summary>
              <ul className="stat-list">
                {history.map((h, i) => (
                  <li key={i}>
                    <span>
                      {FLAGS[h.flag].icon} {h.flag}
                      {h.message && <span className="muted"> · {h.message}</span>}
                    </span>
                    <span className="muted">
                      {new Date(h.created_at).toLocaleString('en', { weekday: 'short', hour: '2-digit', minute: '2-digit' })}
                      {h.set_by_name && ` · ${h.set_by_name}`}
                    </span>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </section>
  )
}
