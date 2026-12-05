import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import { chatAvatarUser, isManaged, useChats } from '../chats'
import Avatar, { displayName } from './Avatar'
import UserPicker from './UserPicker'

// Right panel for /chats/:id/info — rename the group, see/add members, leave.
export default function GroupInfo({ chatId }) {
  const { user } = useAuth()
  const { reload } = useChats()
  const navigate = useNavigate()

  const [chat, setChat] = useState(null)
  const [name, setName] = useState('')
  const [adding, setAdding] = useState(false)
  const [busy, setBusy] = useState(null) // what's running: 'rename' | 'leave' | user id being added
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    api(`/chats/${chatId}`)
      .then((c) => {
        if (cancelled) return
        setChat(c)
        setName(c.name ?? '')
      })
      .catch((err) => !cancelled && setError(err.message))
    return () => {
      cancelled = true
    }
  }, [chatId])

  async function run(what, request) {
    setBusy(what)
    setError('')
    try {
      const updated = await request()
      if (updated) {
        setChat(updated)
        setName(updated.name ?? '')
      }
      reload()
      return true
    } catch (err) {
      setError(err.message)
      return false
    } finally {
      setBusy(null)
    }
  }

  const rename = (e) => {
    e.preventDefault()
    run('rename', () => api(`/chats/${chatId}`, { method: 'PATCH', body: { name } }))
  }

  const addMember = (u) =>
    run(u.id, () => api(`/chats/${chatId}/members`, { method: 'POST', body: { user_ids: [u.id] } }))

  async function leave() {
    if (!window.confirm(`Leave “${chat.name}”? You'll stop getting its messages.`)) return
    const ok = await run('leave', () => api(`/chats/${chatId}/members/me`, { method: 'DELETE' }))
    if (ok) navigate('/', { replace: true })
  }

  if (!chat) {
    return (
      <div className="conversation">
        <p className={error ? 'auth-error list-error' : 'search-hint'}>{error || 'Loading…'}</p>
      </div>
    )
  }

  return (
    <div className="conversation group-info">
      <header className="topbar conversation-header">
        <Link to={`/chats/${chatId}`} className="icon-btn back-btn" aria-label="Back to chat">
          ←
        </Link>
        <strong>Group info</strong>
      </header>

      <div className="group-info-body">
        <div className="group-info-top">
          <Avatar user={chatAvatarUser(chat)} size={96} />
          {isManaged(chat) ? (
            <strong className="group-fixed-name">{chat.name}</strong>
          ) : (
            <form className="group-rename" onSubmit={rename}>
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                maxLength={50}
                aria-label="Group name"
                required
              />
              <button
                type="submit"
                className="text-btn"
                disabled={busy !== null || !name.trim() || name.trim() === chat.name}
              >
                {busy === 'rename' ? 'Saving…' : 'Rename'}
              </button>
            </form>
          )}
          <span className="muted">Group · {chat.members.length} members</span>
        </div>

        {error && <p className="auth-error">{error}</p>}

        <section className="group-section">
          <div className="group-section-head">
            <h3>{chat.members.length} members</h3>
            {!isManaged(chat) && (
              <button type="button" className="text-btn" onClick={() => setAdding((a) => !a)}>
                {adding ? 'Done' : '+ Add people'}
              </button>
            )}
          </div>

          {adding && (
            <div className="group-add">
              <UserPicker
                onPick={addMember}
                excludeIds={chat.members.map((m) => m.id)}
                busyId={typeof busy === 'number' ? busy : null}
                busyText="Adding…"
              />
            </div>
          )}

          <ul className="user-list">
            {chat.members.map((m) => (
              <li key={m.id}>
                <div className="user-row">
                  <Avatar user={m} size={40} />
                  <div className="user-row-text">
                    <span className="user-row-name">
                      {m.id === user.id ? 'You' : displayName(m)}
                    </span>
                    <span className="user-row-sub">
                      @{m.username}
                      {m.bio && <> · {m.bio}</>}
                    </span>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        </section>

        {isManaged(chat) ? (
          <p className="muted">Managed by the organizers.</p>
        ) : (
          <button type="button" className="danger-btn" onClick={leave} disabled={busy !== null}>
            {busy === 'leave' ? 'Leaving…' : 'Leave group'}
          </button>
        )}
      </div>
    </div>
  )
}
