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
      <div className={`bubble ${highlighted ? 'highlight' : ''}`}>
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

        {senderName && (
          <span className="bubble-sender" style={{ color: colorFor(m.sender_id) }}>
            {senderName}
          </span>
        )}
        {m.forwarded && <span className="bubble-forwarded">↪ Forwarded</span>}
        {m.reply_to && (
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
            <span className="quote-text">{m.reply_to.text}</span>
          </button>
        )}
        <span className="bubble-text">{m.text}</span>
        <span className="bubble-time">
          {timeOf(m.created_at)}
          {mine && (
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
