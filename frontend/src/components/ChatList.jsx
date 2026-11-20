import { Link, NavLink } from 'react-router-dom'
import { useAuth } from '../auth'
import { chatAvatarUser, chatTitle, messagePreview, typingLabel, useChats } from '../chats'
import { useRealtime } from '../realtime'
import { listTime } from '../time'
import Avatar, { displayName } from './Avatar'
import ThemeToggle from './ThemeToggle'

// Left panel: my profile button, actions, and all my chats (latest activity first).
export default function ChatList() {
  const { user, logout } = useAuth()
  const { chats, error, typing } = useChats()
  const { status } = useRealtime()

  return (
    <div className="side-screen">
      <header className="topbar">
        <Link to="/profile" className="topbar-me" title="Edit profile">
          <Avatar user={user} size={40} />
          <strong>{displayName(user)}</strong>
        </Link>
        <div className="topbar-actions">
          <Link to="/search" className="icon-btn" title="New chat" aria-label="New chat">
            💬
          </Link>
          <ThemeToggle />
          <button type="button" className="text-btn" onClick={logout}>
            Log out
          </button>
        </div>
      </header>

      {status === 'offline' && (
        <p className="connection-banner" role="status">
          Connecting… new messages will appear when you're back online.
        </p>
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
          {chats.map((chat) => {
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
                <NavLink to={`/chats/${chat.id}`} className="user-row chat-row">
                  <Avatar user={chatAvatarUser(chat)} size={48} />
                  <div className="user-row-text">
                    <div className="chat-row-top">
                      <span className="user-row-name">{chatTitle(chat)}</span>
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
