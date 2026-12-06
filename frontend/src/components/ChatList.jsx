import { useEffect, useState } from 'react'
import { Link, NavLink, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import { useSupportInbox } from '../support'
import {
  chatAvatarUser,
  chatTitle,
  isOrganizer,
  messagePreview,
  pinAnnouncements,
  typingLabel,
  useChats,
} from '../chats'
import { enablePush, isInstalled, isIos, pushStatus } from '../push'
import { useRealtime } from '../realtime'
import { listTime } from '../time'
import Avatar, { displayName } from './Avatar'
import Lights from './Lights'
import Logo from './Logo'
import MessageSearch, { MIN_QUERY } from './MessageSearch'

// Text a chat matches in the "Search chats" box: its name (a team group is named after the
// team), the other person's @username, and the last message.
const chatSearchText = (chat) =>
  [chatTitle(chat), chat.other_user?.username, messagePreview(chat.last_message)]
    .filter(Boolean)
    .join(' ')
    .toLowerCase()

// Left panel: my profile button, actions, and all my chats (latest activity first).
export default function ChatList() {
  const { user } = useAuth()
  const { chats, error, typing } = useChats()
  const { status } = useRealtime()
  const [askPush, setAskPush] = useState(null) // null | 'off' (can turn on) | 'ios' (must install first)
  const [pushError, setPushError] = useState('')
  const [query, setQuery] = useState('')
  const navigate = useNavigate()
  // Organizers: unread Help Desk questions (badge on 🛟).
  const { items: inbox } = useSupportInbox(isOrganizer(user), user.id)
  const supportUnread = (inbox ?? []).reduce((n, i) => n + i.unread_count, 0)
  const term = query.trim().toLowerCase()
  // Filtered in the browser on every keystroke: the chat list is already loaded.
  const shown = pinAnnouncements((chats ?? []).filter((c) => c.kind !== 'radio')).filter(
    (c) => !term || chatSearchText(c).includes(term),
  )

  // One gentle prompt to turn on notifications (until enabled or dismissed).
  useEffect(() => {
    let dismissed = false
    try {
      dismissed = localStorage.getItem('push-prompt-dismissed') === '1'
    } catch {
      /* storage blocked */
    }
    if (dismissed) return
    // iPhone Safari has no push at all until the app is on the Home Screen.
    if (isIos() && !isInstalled()) return setAskPush('ios')
    pushStatus().then((s) => setAskPush(s === 'off' ? 'off' : null), () => {})
  }, [])

  function dismissPush() {
    setAskPush(null)
    try {
      localStorage.setItem('push-prompt-dismissed', '1')
    } catch {
      /* ignore */
    }
  }

  // Participants: open (or create) the team's Help Desk thread.
  async function openHelpDesk() {
    try {
      const chat = await api('/support/mine', { method: 'POST' })
      navigate(`/chats/${chat.id}`)
    } catch (err) {
      setPushError(err.message)
    }
  }

  // Must run from a tap: iOS only shows the permission prompt after a user gesture.
  async function turnOnPush() {
    setPushError('')
    try {
      await enablePush()
      dismissPush()
    } catch (err) {
      setPushError(err.message || 'Could not turn on notifications.')
    }
  }

  return (
    <div className="side-screen">
      <header className="topbar">
        <div className="topbar-brand">
          <Logo />
          <Lights state={status === 'open' ? 'green' : 'red'} small />
        </div>
        <div className="topbar-actions">
          <Link to="/race" className="icon-btn desktop-only" title="Race" aria-label="Race">
            🏁
          </Link>
          <Link to="/schedule" className="icon-btn desktop-only" title="Schedule" aria-label="Schedule">
            📅
          </Link>
          {isOrganizer(user) && (
            <Link to="/radio" className="icon-btn desktop-only" title="Radio" aria-label="Radio">
              📻
            </Link>
          )}
          {isOrganizer(user) && (
            <Link to="/helpdesk" className="icon-btn badge-host" title="Help Desk" aria-label={`Help Desk${supportUnread ? `, ${supportUnread} unread` : ''}`}>
              🛟
              {supportUnread > 0 && <span className="unread-badge icon-badge">{supportUnread > 99 ? '99+' : supportUnread}</span>}
            </Link>
          )}
          {user.role === 'admin' && (
            <Link to="/admin" className="icon-btn" title="Admin" aria-label="Admin">
              🛠️
            </Link>
          )}
          <Link to="/search" className="icon-btn" title="New chat" aria-label="New chat">
            💬
          </Link>
          <Link to="/profile" className="topbar-me" title={`${displayName(user)} – edit profile`} aria-label="Edit profile">
            <Avatar user={user} size={32} />
          </Link>
        </div>
      </header>

      {status === 'offline' && (
        <p className="connection-banner" role="status">
          Connecting… new messages will appear when you're back online.
        </p>
      )}
      {askPush && (
        <div className="push-banner" role="status">
          {askPush === 'ios' ? (
            <span>
              🔔 To get notifications on iPhone: tap Share → “Add to Home Screen”, then open the
              app from your Home Screen.
            </span>
          ) : (
            <>
              <span>
                🔔 Get notified about new messages when the app is closed.
                {pushError && <small className="notif-error"> {pushError}</small>}
              </span>
              <button type="button" className="text-btn" onClick={turnOnPush}>
                Turn on
              </button>
            </>
          )}
          <button type="button" className="icon-btn" onClick={dismissPush} aria-label="Not now">
            ✕
          </button>
        </div>
      )}
      {chats?.length > 0 && (
        <div className="search-box">
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === 'Escape' && setQuery('')}
            placeholder="Search chats"
            aria-label="Search chats and messages"
            autoComplete="off"
            spellCheck="false"
          />
        </div>
      )}
      {error && <p className="auth-error list-error">{error}</p>}
      {chats === null && !error && <p className="search-hint">Loading chats…</p>}
      {chats && !isOrganizer(user) && !term && !chats.some((c) => c.kind === 'support') && (
        <button type="button" className="ask-organizers" onClick={openHelpDesk}>
          🛟 Ask organizers
          <span className="muted">Questions go to every organizer</span>
        </button>
      )}
      {chats?.length === 0 && (
        <p className="search-hint">
          No chats yet. Tap 💬 to find a friend and say hi.
        </p>
      )}

      {term && <h2 className="list-section">Chats</h2>}
      {term && shown.length === 0 && <p className="search-hint">No chats match “{query.trim()}”.</p>}
      {shown.length > 0 && (
        <ul className="user-list">
          {shown.map((chat) => {
            const last = chat.last_message
            const mine = last?.sender_id === user.id
            const sender = chat.members.find((m) => m.id === last?.sender_id)
            let prefix = ''
            if (last?.deleted_at) prefix = ''
            else if (last?.kind !== 'system' && mine) prefix = 'You: '
            else if (last?.kind !== 'system' && chat.is_group && sender) {
              prefix = `${displayName(sender)}: `
            }
            const typingNow = typingLabel(chat, typing, user.id)
            return (
              <li key={chat.id}>
                <NavLink
                  to={`/chats/${chat.id}`}
                  className={`user-row chat-row ${chat.kind === 'announcements' ? 'chat-announcements' : ''}`}
                >
                  <Avatar user={chatAvatarUser(chat)} size={48} />
                  <div className="user-row-text">
                    <div className="chat-row-top">
                      <span className="user-row-name">
                        {chat.kind === 'announcements' && <span aria-hidden="true">📣 </span>}
                        {chatTitle(chat)}
                      </span>
                      {last && (
                        <span className={`chat-row-time ${chat.unread_count ? 'unread' : ''}`}>
                          {listTime(last.created_at)}
                        </span>
                      )}
                    </div>
                    <div className="chat-row-bottom">
                      {typingNow ? (
                        <span className="user-row-sub typing-text">{typingNow}</span>
                      ) : (
                        <span className="user-row-sub">
                          {prefix}
                          {last?.deleted_at ? (
                            <i>🚫 {mine ? 'You deleted this message' : 'This message was deleted'}</i>
                          ) : (
                            messagePreview(last)
                          )}
                        </span>
                      )}
                      {chat.unread_count > 0 && (
                        <span className="unread-badge" aria-label={`${chat.unread_count} unread`}>
                          {chat.unread_count > 99 ? '99+' : chat.unread_count}
                        </span>
                      )}
                    </div>
                  </div>
                </NavLink>
              </li>
            )
          })}
        </ul>
      )}
      {term.length >= MIN_QUERY && (
        <>
          <h2 className="list-section">Messages</h2>
          <MessageSearch query={query} onPick={(h) => navigate(`/chats/${h.chat_id}?m=${h.id}`)} />
        </>
      )}
    </div>
  )
}
