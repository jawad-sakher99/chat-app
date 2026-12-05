import { useEffect, useState } from 'react'
import { Link, NavLink } from 'react-router-dom'
import { useAuth } from '../auth'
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

// Left panel: my profile button, actions, and all my chats (latest activity first).
export default function ChatList() {
  const { user } = useAuth()
  const { chats, error, typing } = useChats()
  const { status } = useRealtime()
  const [askPush, setAskPush] = useState(null) // null | 'off' (can turn on) | 'ios' (must install first)
  const [pushError, setPushError] = useState('')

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
          <Link to="/schedule" className="icon-btn desktop-only" title="Schedule" aria-label="Schedule">
            📅
          </Link>
          {isOrganizer(user) && (
            <Link to="/radio" className="icon-btn desktop-only" title="Radio" aria-label="Radio">
              📻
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
      {error && <p className="auth-error list-error">{error}</p>}
      {chats === null && !error && <p className="search-hint">Loading chats…</p>}
      {chats?.length === 0 && (
        <p className="search-hint">
          No chats yet. Tap 💬 to find a friend and say hi.
        </p>
      )}

      {chats?.length > 0 && (
        <ul className="user-list">
          {pinAnnouncements(chats.filter((c) => c.kind !== 'radio')).map((chat) => {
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
    </div>
  )
}
