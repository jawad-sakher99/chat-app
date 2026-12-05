import { Fragment, useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { chatTitle, useChats } from '../chats'
import { listTime } from '../time'

const DEBOUNCE_MS = 250
export const MIN_QUERY = 2 // must match the backend (min_length=2)

// Wrap each query word found in `text` in <mark>. Plain substring match, case-insensitive
// (the server also finds stemmed forms like "race" for "racing"; those just aren't marked).
export function Highlight({ text, query }) {
  const words = query.trim().split(/\s+/).filter((w) => w.length >= MIN_QUERY)
  if (!words.length) return text
  const escaped = words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  const parts = text.split(new RegExp(`(${escaped.join('|')})`, 'gi'))
  // split() with one capture group puts the matches at the odd indexes.
  return parts.map((p, i) => (i % 2 ? <mark key={i}>{p}</mark> : <Fragment key={i}>{p}</Fragment>))
}

// Start the snippet just before the first match, so it fits on the one-line row.
function snippet(text, query) {
  const first = query.trim().split(/\s+/)[0]?.toLowerCase()
  const at = first ? text.toLowerCase().indexOf(first) : -1
  return at > 20 ? `…${text.slice(at - 12)}` : text
}

// Message search results for `query`: across all my chats, or one chat (`chatId`).
// Debounced, cancels the previous request, keeps the last results on screen while
// the next search runs, 20 at a time with "More results".
//   onPick(hit)  called with { id, chat_id, ... } when a result is tapped
export default function MessageSearch({ query, chatId = null, onPick }) {
  const { chats } = useChats()
  const [hits, setHits] = useState([])
  const [nextOffset, setNextOffset] = useState(null)
  const [status, setStatus] = useState('idle') // idle | loading | done | error
  const [error, setError] = useState('')
  const [shownFor, setShownFor] = useState('') // the query the current hits belong to
  const term = query.trim()
  const ready = term.length >= MIN_QUERY
  const latest = useRef(term) // a "More results" page for an old query must not be appended
  latest.current = term

  function search(offset, signal) {
    const scope = chatId ? `&chat_id=${chatId}` : ''
    return api(`/search/messages?q=${encodeURIComponent(term)}${scope}&offset=${offset}`, { signal })
  }

  useEffect(() => {
    if (!ready) return
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      setStatus('loading')
      try {
        const page = await search(0, controller.signal)
        setHits(page.results)
        setNextOffset(page.next_offset)
        setShownFor(term)
        setStatus('done')
      } catch (err) {
        if (err.name === 'AbortError') return
        setError(err.message)
        setStatus('error')
      }
    }, DEBOUNCE_MS)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [term, chatId, ready])

  async function loadMore() {
    setStatus('loading')
    try {
      const page = await search(nextOffset)
      if (latest.current !== shownFor) return
      setHits((prev) => [...prev, ...page.results])
      setNextOffset(page.next_offset)
      setStatus('done')
    } catch (err) {
      setError(err.message)
      setStatus('error')
    }
  }

  if (!ready) return null
  const chatsById = Object.fromEntries((chats ?? []).map((c) => [c.id, c]))

  return (
    <div className="message-search" aria-live="polite">
      {status === 'loading' && <p className="search-hint search-status">Searching…</p>}
      {status === 'error' && <p className="auth-error">{error}</p>}
      {status === 'done' && hits.length === 0 && (
        <p className="search-hint">No messages found for “{term}”.</p>
      )}
      {hits.length > 0 && (
        <ul className="user-list">
          {hits.map((h) => {
            const chat = chatsById[h.chat_id]
            return (
              <li key={h.id}>
                <button type="button" className="user-row search-hit" onClick={() => onPick(h)}>
                  <div className="user-row-text">
                    <div className="chat-row-top">
                      <span className="user-row-name">
                        {chatId ? h.sender_name : chat ? chatTitle(chat) : 'Chat'}
                      </span>
                      <span className="chat-row-time">{listTime(h.created_at)}</span>
                    </div>
                    <span className="user-row-sub search-hit-text">
                      {!chatId && chat?.is_group && <>{h.sender_name}: </>}
                      {h.kind === 'image' && '📷 '}
                      <Highlight text={snippet(h.text, shownFor)} query={shownFor} />
                    </span>
                  </div>
                </button>
              </li>
            )
          })}
        </ul>
      )}
      {nextOffset !== null && status !== 'loading' && (
        <button type="button" className="load-older" onClick={loadMore}>
          More results
        </button>
      )}
    </div>
  )
}
