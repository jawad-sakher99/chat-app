import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import { messagePreview } from '../chats'
import { useSupportInbox } from '../support'
import { listTime } from '../time'

// Help Desk inbox (/helpdesk, organizers): every team's "Ask organizers" thread,
// unread first. The threads themselves open as normal chats.
export default function HelpDesk() {
  const { user } = useAuth()
  const { items, reload } = useSupportInbox(true, user.id)
  const [error, setError] = useState('')

  async function toggle(item) {
    try {
      await api(`/support/${item.chat_id}/resolved`, { method: 'POST', body: { resolved: !item.resolved } })
      reload()
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <div className="conversation">
      <header className="topbar conversation-header">
        <Link to="/" className="icon-btn back-btn mobile-only" aria-label="Back to chats">
          ←
        </Link>
        <strong>Help Desk</strong>
      </header>
      <div className="admin-body">
        {error && <p className="auth-error">{error}</p>}
        {items === null && <p className="search-hint">Loading…</p>}
        {items?.length === 0 && <p className="search-hint">No questions yet.</p>}
        <ul className="admin-list">
          {items?.map((i) => (
            <li key={i.chat_id} className={`admin-card helpdesk-item ${i.resolved ? 'is-resolved' : ''}`}>
              <Link to={`/chats/${i.chat_id}`} className="helpdesk-link">
                <div className="admin-row-head">
                  <strong>{i.name}</strong>
                  {i.unread_count > 0 && <span className="unread-badge">{i.unread_count}</span>}
                  {i.resolved && <span className="slot-status st-on_track">Resolved</span>}
                  {i.last_message && <span className="muted helpdesk-time">{listTime(i.last_message.created_at)}</span>}
                </div>
                <span className="muted helpdesk-preview">
                  {i.last_message ? `${i.last_sender_name ?? 'Someone'}: ${messagePreview(i.last_message)}` : 'No messages yet'}
                </span>
                <span className="muted helpdesk-meta">
                  {i.answered_by_name ? `Last answer: ${i.answered_by_name}` : 'Not answered yet'}
                  {i.resolved && i.resolved_by_name && ` · resolved by ${i.resolved_by_name}`}
                </span>
              </Link>
              <button type="button" className="text-btn" onClick={() => toggle(i)}>
                {i.resolved ? 'Reopen' : 'Mark resolved'}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
