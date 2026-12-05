import { useEffect, useState } from 'react'
import { api } from '../api'
import Avatar, { displayName } from './Avatar'

const DEBOUNCE_MS = 250

// Search box + results list, shared by "New chat", "New group" and "Add members".
//   onPick(user)    called when a result is tapped
//   selectedIds     shows a ✓ on these users (multi-select screens)
//   excludeIds      hides these users (e.g. people already in the group)
//   busyId          shows "busy text" on this user while an action runs
export default function UserPicker({
  onPick,
  selectedIds = [],
  excludeIds = [],
  busyId = null,
  busyText = 'Please wait…',
  autoFocus = true,
}) {
  const [query, setQuery] = useState('')
  const [found, setFound] = useState([])
  const [fetchStatus, setFetchStatus] = useState('loading') // loading | done | error
  const [error, setError] = useState('')

  const term = query.trim().replace(/^@/, '')
  // With an empty box we show the hint, whatever an earlier search left behind.
  const status = term ? fetchStatus : 'idle'
  const results = term ? found.filter((u) => !excludeIds.includes(u.id)) : []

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
    <>
      <div className="search-box">
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search by name, username or team"
          aria-label="Search people by name, username or team"
          autoFocus={autoFocus}
          autoComplete="off"
          spellCheck="false"
        />
      </div>

      <div className="search-results" aria-live="polite">
        {status === 'idle' && <p className="search-hint">Type a name, username or team.</p>}
        {status === 'loading' && <p className="search-hint search-status">Searching…</p>}
        {status === 'error' && <p className="auth-error">{error}</p>}
        {status === 'done' && results.length === 0 && (
          <p className="search-hint">No people found for “{term}”.</p>
        )}

        {results.length > 0 && (
          <ul className="user-list">
            {results.map((u) => {
              const selected = selectedIds.includes(u.id)
              return (
                <li key={u.id}>
                  <button
                    type="button"
                    className="user-row"
                    onClick={() => onPick(u)}
                    disabled={busyId !== null}
                    aria-pressed={selectedIds.length ? selected : undefined}
                  >
                    <Avatar user={u} size={48} />
                    <div className="user-row-text">
                      <span className="user-row-name">{displayName(u)}</span>
                      <span className="user-row-sub">
                        {busyId === u.id ? (
                          busyText
                        ) : (
                          <>
                            @{u.username}
                            {u.team_name && <> · {u.team_name}</>}
                            {u.role !== 'participant' && <span className="role-tag">{u.role}</span>}
                          </>
                        )}
                      </span>
                    </div>
                    {selected && <span className="picked-check">✓</span>}
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </>
  )
}
