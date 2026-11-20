import { useEffect, useRef, useState } from 'react'
import { timeOf } from '../time'
import { colorFor } from './Avatar'

// One chat bubble with its ⌄ action menu.
//   actions: [{ id, label }] shown in the menu; onAction(id, message) runs one
//   nameOf(userId): display name for quotes ("You" for me)
export default function MessageBubble({
  message: m,
  mine,
  senderName, // shown above the bubble in groups (null = hide)
  read,
  highlighted,
  actions,
  onAction,
  onJumpTo,
  nameOf,
}) {
  const [menuOpen, setMenuOpen] = useState(false)
  const deleted = Boolean(m.deleted_at)
  const menuRef = useRef(null)

  // Close the menu on outside click or Escape.
  useEffect(() => {
    if (!menuOpen) return
    const onDown = (e) => !menuRef.current?.contains(e.target) && setMenuOpen(false)
    const onKey = (e) => e.key === 'Escape' && setMenuOpen(false)
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [menuOpen])

  return (
    <div className={`bubble-row ${mine ? 'mine' : 'theirs'}`} id={`msg-${m.id}`}>
      <div className={`bubble ${highlighted ? 'highlight' : ''} ${deleted ? 'deleted' : ''}`}>
        {actions.length > 0 && (
          <div className="bubble-menu" ref={menuRef}>
            <button
              type="button"
              className="bubble-menu-btn"
              aria-label="Message options"
              aria-haspopup="menu"
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen((o) => !o)}
            >
              ⌄
            </button>
            {menuOpen && (
              <div className={`menu ${mine ? 'menu-left' : 'menu-right'}`} role="menu">
                {actions.map((a) => (
                  <button
                    key={a.id}
                    type="button"
                    role="menuitem"
                    className={a.danger ? 'danger' : ''}
                    onClick={() => {
                      setMenuOpen(false)
                      onAction(a.id, m)
                    }}
                  >
                    {a.label}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {senderName && (
          <span className="bubble-sender" style={{ color: colorFor(m.sender_id) }}>
            {senderName}
          </span>
        )}
        {m.forwarded && !deleted && <span className="bubble-forwarded">↪ Forwarded</span>}
        {m.reply_to && !deleted && (
          <button
            type="button"
            className="bubble-quote"
            style={{ borderColor: colorFor(m.reply_to.sender_id) }}
            onClick={() => onJumpTo(m.reply_to.id)}
            title="Go to message"
          >
            <span className="quote-name" style={{ color: colorFor(m.reply_to.sender_id) }}>
              {nameOf(m.reply_to.sender_id)}
            </span>
            <span className={`quote-text ${m.reply_to.deleted ? 'deleted-text' : ''}`}>
              {m.reply_to.deleted ? '🚫 This message was deleted' : m.reply_to.text}
            </span>
          </button>
        )}
        {deleted ? (
          <span className="bubble-text deleted-text">
            🚫 {mine ? 'You deleted this message' : 'This message was deleted'}
          </span>
        ) : (
          <span className="bubble-text">{m.text}</span>
        )}
        <span className="bubble-time">
          {m.edited_at && !deleted && <span className="edited-label">edited</span>}
          {timeOf(m.created_at)}
          {mine && !deleted && (
            <span
              className={`ticks ${read ? 'read' : ''}`}
              title={read ? 'Read' : 'Sent'}
              aria-label={read ? 'Read' : 'Sent'}
            >
              {read ? '✓✓' : '✓'}
            </span>
          )}
        </span>
      </div>
    </div>
  )
}
