import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import Avatar, { displayName } from '../components/Avatar'

const DEBOUNCE_MS = 300

// "New chat" screen: find friends by username.
export default function Search() {
  const [query, setQuery] = useState('')
  const [found, setFound] = useState([])
  const [fetchStatus, setFetchStatus] = useState('loading') // loading | done | error
  const [error, setError] = useState('')
  const [opening, setOpening] = useState(null) // id of the user whose chat is opening
  const navigate = useNavigate()

  // Tap a person: get (or create) the 1-to-1 chat with them, then open it.
  async function openChat(other) {
    setOpening(other.id)
    try {
      const chat = await api('/chats/direct', { method: 'POST', body: { user_id: other.id } })
      navigate(`/chats/${chat.id}`)
    } catch (err) {
      setError(err.message)
      setFetchStatus('error')
      setOpening(null)
    }
  }

  const term = query.trim().replace(/^@/, '')
  // With an empty box we show the hint, whatever an earlier search left behind.
  const status = term ? fetchStatus : 'idle'
  const results = term ? found : []

  useEffect(() => {
    if (!term) return
    // Wait until typing pauses, and cancel the previous request when the query changes,
    // so an older slow response can never overwrite newer results.
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      setFetchStatus('loading')
      try {
        const users = await api(`/users/search?q=${encodeURIComponent(term)}`, {
          signal: controller.signal,
        })
        setFound(users)
        setFetchStatus('done')
      } catch (err) {
        if (err.name === 'AbortError') return
        setError(err.message)
        setFetchStatus('error')
      }
    }, DEBOUNCE_MS)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [term])

  return (
    <div className="side-screen">
      <header className="side-header">
        <Link to="/" className="icon-btn back-btn" aria-label="Back to chats">
          ←
        </Link>
        <h1>New chat</h1>
      </header>

      <div className="search-box">
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search by username"
          aria-label="Search by username"
          autoFocus
          autoComplete="off"
          spellCheck="false"
        />
      </div>

      <div className="search-results" aria-live="polite">
        {status === 'idle' && <p className="search-hint">Type a username to find friends.</p>}
        {status === 'loading' && results.length === 0 && <p className="search-hint">Searching…</p>}
        {status === 'error' && <p className="auth-error">{error}</p>}
        {status === 'done' && results.length === 0 && (
          <p className="search-hint">No users found for “{term}”.</p>
        )}

        {results.length > 0 && (
          <ul className="user-list">
            {results.map((u) => (
              <li key={u.id}>
                <button
                  type="button"
                  className="user-row"
                  onClick={() => openChat(u)}
                  disabled={opening !== null}
                >
                  <Avatar user={u} size={48} />
                  <div className="user-row-text">
                    <span className="user-row-name">{displayName(u)}</span>
                    <span className="user-row-sub">
                      {opening === u.id ? 'Opening chat…' : <>@{u.username}{u.bio && <> · {u.bio}</>}</>}
                    </span>
                  </div>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}
