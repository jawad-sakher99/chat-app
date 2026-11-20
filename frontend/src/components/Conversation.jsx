import { Fragment, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import { chatAvatarUser, chatTitle, useChats } from '../chats'
import { dayKey, dayLabel, timeOf } from '../time'
import Avatar, { colorFor, displayName } from './Avatar'

const PAGE_SIZE = 50 // must match the backend default

// Combine two message lists, dropping duplicates, ordered by id (= send order).
function mergeById(a, b) {
  const byId = new Map([...a, ...b].map((m) => [m.id, m]))
  return [...byId.values()].sort((x, y) => x.id - y.id)
}

export default function Conversation({ chatId }) {
  const { user } = useAuth()
  const { reload: reloadChats } = useChats()

  const [chat, setChat] = useState(null)
  const [messages, setMessages] = useState([])
  const [hasOlder, setHasOlder] = useState(false)
  const [loadingOlder, setLoadingOlder] = useState(false)
  const [error, setError] = useState('')
  const [text, setText] = useState('')
  const [sending, setSending] = useState(false)

  const scroller = useRef(null)
  const input = useRef(null)
  const stickToBottom = useRef(true) // keep the view pinned to the newest message?
  const restoreFromBottom = useRef(null) // keep position when older messages are added on top

  // Load the chat and its newest page of messages.
  useEffect(() => {
    let cancelled = false
    Promise.all([api(`/chats/${chatId}`), api(`/chats/${chatId}/messages`)])
      .then(([c, msgs]) => {
        if (cancelled) return
        setChat(c)
        setMessages(msgs)
        setHasOlder(msgs.length === PAGE_SIZE)
      })
      .catch((err) => !cancelled && setError(err.message))
    return () => {
      cancelled = true
    }
  }, [chatId])

  // Until real-time (feature 6): fetch new messages when the tab regains focus.
  const refreshLatest = useCallback(async () => {
    try {
      const latest = await api(`/chats/${chatId}/messages`)
      setMessages((prev) => mergeById(prev, latest))
    } catch {
      /* ignore; next focus retries */
    }
  }, [chatId])

  useEffect(() => {
    window.addEventListener('focus', refreshLatest)
    return () => window.removeEventListener('focus', refreshLatest)
  }, [refreshLatest])

  // After messages change: keep the scroll position sensible.
  useLayoutEffect(() => {
    const el = scroller.current
    if (!el) return
    if (restoreFromBottom.current !== null) {
      el.scrollTop = el.scrollHeight - restoreFromBottom.current
      restoreFromBottom.current = null
    } else if (stickToBottom.current) {
      el.scrollTop = el.scrollHeight
    }
  }, [messages])

  function onScroll() {
    const el = scroller.current
    stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80
  }

  async function loadOlder() {
    if (!messages.length) return
    const el = scroller.current
    setLoadingOlder(true)
    try {
      const older = await api(`/chats/${chatId}/messages?before_id=${messages[0].id}`)
      restoreFromBottom.current = el.scrollHeight - el.scrollTop
      setMessages((prev) => mergeById(older, prev))
      setHasOlder(older.length === PAGE_SIZE)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoadingOlder(false)
    }
  }

  async function send() {
    const body = text.trim()
    if (!body || sending) return
    setSending(true)
    try {
      const message = await api(`/chats/${chatId}/messages`, { method: 'POST', body: { text: body } })
      setText('')
      stickToBottom.current = true
      setMessages((prev) => mergeById(prev, [message]))
      setError('')
      reloadChats() // move this chat to the top of the list with the new preview
    } catch (err) {
      setError(err.message)
    } finally {
      setSending(false)
      input.current?.focus()
    }
  }

  function onKeyDown(e) {
    // Enter sends, Shift+Enter makes a new line (isComposing: don't send mid-IME input).
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      send()
    }
  }

  if (!chat) {
    return (
      <div className="conversation">
        <p className={error ? 'auth-error list-error' : 'search-hint'}>{error || 'Loading…'}</p>
      </div>
    )
  }

  const other = chat.other_user
  const membersById = Object.fromEntries(chat.members.map((m) => [m.id, m]))
  const subtitle = chat.is_group
    ? chat.members.map((m) => (m.id === user.id ? 'You' : displayName(m))).join(', ')
    : other && `@${other.username}`
  return (
    <div className="conversation">
      <header className="topbar conversation-header">
        <Link to="/" className="icon-btn back-btn mobile-only" aria-label="Back to chats">
          ←
        </Link>
        {chat.is_group ? (
          // Groups: tap the header to open group info.
          <Link to={`/chats/${chatId}/info`} className="conversation-head-link" title="Group info">
            <Avatar user={chatAvatarUser(chat)} size={40} />
            <div className="conversation-title">
              <strong>{chatTitle(chat)}</strong>
              <span>{subtitle}</span>
            </div>
          </Link>
        ) : (
          <div className="conversation-head-link">
            <Avatar user={chatAvatarUser(chat)} size={40} />
            <div className="conversation-title">
              <strong>{chatTitle(chat)}</strong>
              {subtitle && <span>{subtitle}</span>}
            </div>
          </div>
        )}
      </header>

      <div className="messages" ref={scroller} onScroll={onScroll}>
        {hasOlder && (
          <button type="button" className="load-older" onClick={loadOlder} disabled={loadingOlder}>
            {loadingOlder ? 'Loading…' : 'Load older messages'}
          </button>
        )}
        {messages.length === 0 && (
          <p className="day-chip">
            <span>Say hi to {chatTitle(chat)} 👋</span>
          </p>
        )}
        {messages.map((m, i) => {
          const newDay = i === 0 || dayKey(m.created_at) !== dayKey(messages[i - 1].created_at)
          const mine = m.sender_id === user.id
          // In groups, name the sender above the first bubble of each run of their messages.
          const prev = messages[i - 1]
          const showSender =
            chat.is_group && !mine && (newDay || prev.sender_id !== m.sender_id || prev.kind !== 'text')
          const sender = membersById[m.sender_id]
          return (
            <Fragment key={m.id}>
              {newDay && (
                <p className="day-chip">
                  <span>{dayLabel(m.created_at)}</span>
                </p>
              )}
              {m.kind === 'system' ? (
                <p className="day-chip system-chip">
                  <span>{m.text}</span>
                </p>
              ) : (
                <div className={`bubble-row ${mine ? 'mine' : 'theirs'}`}>
                  <div className="bubble">
                    {showSender && (
                      <span className="bubble-sender" style={{ color: colorFor(m.sender_id) }}>
                        {sender ? displayName(sender) : 'Former member'}
                      </span>
                    )}
                    <span className="bubble-text">{m.text}</span>
                    <span className="bubble-time">{timeOf(m.created_at)}</span>
                  </div>
                </div>
              )}
            </Fragment>
          )
        })}
      </div>

      {error && <p className="auth-error composer-error">{error}</p>}
      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault()
          send()
        }}
      >
        <textarea
          ref={input}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Type a message"
          aria-label="Message"
          rows={Math.min(5, text.split('\n').length)}
          maxLength={4000}
          autoFocus
        />
        <button
          type="submit"
          className="send-btn"
          disabled={!text.trim() || sending}
          aria-label="Send"
          title="Send"
        >
          ➤
        </button>
      </form>
    </div>
  )
}
