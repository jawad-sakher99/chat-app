import { Fragment, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import { chatAvatarUser, chatTitle, typingLabel, useChats } from '../chats'
import { useRealtime, useRealtimeEvents } from '../realtime'
import { dayKey, dayLabel, timeOf } from '../time'
import Avatar, { colorFor, displayName } from './Avatar'

const PAGE_SIZE = 50 // must match the backend default
const TYPING_SEND_EVERY_MS = 2500 // throttle: at most one typing event per 2.5 s

// Combine two message lists, dropping duplicates, ordered by id (= send order).
function mergeById(a, b) {
  const byId = new Map([...a, ...b].map((m) => [m.id, m]))
  return [...byId.values()].sort((x, y) => x.id - y.id)
}

export default function Conversation({ chatId }) {
  const { user } = useAuth()
  const { reload: reloadChats, typing } = useChats()
  const { send: sendEvent } = useRealtime()
  const lastTypingSent = useRef(0)
  const navigate = useNavigate()

  const [chat, setChat] = useState(null)
  const [readState, setReadState] = useState([]) // [{user_id, last_read_message_id}]
  const lastMarked = useRef(0) // highest id we've already reported as read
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
        setReadState(c.read_state)
        setMessages(msgs)
        setHasOlder(msgs.length === PAGE_SIZE)
      })
      .catch((err) => !cancelled && setError(err.message))
    return () => {
      cancelled = true
    }
  }, [chatId])

  // Re-fetch the chat header (name, members) and the newest messages.
  const refreshChat = useCallback(async () => {
    try {
      const [c, latest] = await Promise.all([
        api(`/chats/${chatId}`),
        api(`/chats/${chatId}/messages`),
      ])
      setChat(c)
      setReadState(c.read_state)
      setMessages((prev) => mergeById(prev, latest))
    } catch {
      /* ignore; the next event or reconnect retries */
    }
  }, [chatId])

  // Live updates for this chat.
  useRealtimeEvents((event) => {
    if (event.type === 'message.new' && event.message.chat_id === chatId) {
      // Duplicates are dropped by id (my own sends arrive both as the HTTP reply and here).
      setMessages((prev) => mergeById(prev, [event.message]))
      if (event.message.kind === 'system') refreshChat() // members or name changed
    } else if (event.type === 'read' && event.chat_id === chatId) {
      setReadState((prev) => {
        const others = prev.filter((r) => r.user_id !== event.user_id)
        return [...others, { user_id: event.user_id, last_read_message_id: event.message_id }]
      })
    } else if (event.type === 'chat.removed' && event.chat_id === chatId) {
      navigate('/', { replace: true })
    } else if (event.type === 'resync') {
      refreshChat()
    }
  })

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

  // Mark messages from others as read while this chat is on screen and the tab is visible.
  const markRead = useCallback(() => {
    if (document.visibilityState !== 'visible') return
    const newest = messages.reduce(
      (max, m) => (m.sender_id !== user.id && m.id > max ? m.id : max),
      0,
    )
    if (newest > lastMarked.current) {
      lastMarked.current = newest
      api(`/chats/${chatId}/read`, { method: 'POST', body: { message_id: newest } }).catch(() => {
        lastMarked.current = 0 // retry on the next change
      })
    }
  }, [messages, chatId, user.id])

  useEffect(() => {
    markRead()
    document.addEventListener('visibilitychange', markRead)
    return () => document.removeEventListener('visibilitychange', markRead)
  }, [markRead])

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

  function onTextChange(e) {
    setText(e.target.value)
    const now = Date.now()
    if (e.target.value.trim() && now - lastTypingSent.current > TYPING_SEND_EVERY_MS) {
      lastTypingSent.current = now
      sendEvent({ type: 'typing', chat_id: chatId })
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
  const typingNow = typingLabel(chat, typing, user.id)
  // My message is "read" when every other member's read position has reached it.
  const othersRead = readState.filter((r) => r.user_id !== user.id)
  const isRead = (m) =>
    othersRead.length > 0 && othersRead.every((r) => (r.last_read_message_id ?? 0) >= m.id)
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
              {typingNow ? <span className="typing-text">{typingNow}</span> : <span>{subtitle}</span>}
            </div>
          </Link>
        ) : (
          <div className="conversation-head-link">
            <Avatar user={chatAvatarUser(chat)} size={40} />
            <div className="conversation-title">
              <strong>{chatTitle(chat)}</strong>
              {typingNow ? (
                <span className="typing-text">{typingNow}</span>
              ) : (
                subtitle && <span>{subtitle}</span>
              )}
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
                    <span className="bubble-time">
                      {timeOf(m.created_at)}
                      {mine && (
                        <span
                          className={`ticks ${isRead(m) ? 'read' : ''}`}
                          title={isRead(m) ? 'Read' : 'Sent'}
                          aria-label={isRead(m) ? 'Read' : 'Sent'}
                        >
                          {isRead(m) ? '✓✓' : '✓'}
                        </span>
                      )}
                    </span>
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
          onChange={onTextChange}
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
