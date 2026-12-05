import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import { canPost, chatAvatarUser, chatTitle, messagePreview, useChats } from '../chats'
import Avatar from './Avatar'

// Pick one or more of my chats and forward a message to them.
export default function ForwardDialog({ message, onClose, onDone }) {
  const { chats } = useChats()
  const { user } = useAuth()
  const [picked, setPicked] = useState([])
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  const dialog = useRef(null)

  // Native <dialog>: focus trapping, Escape to close and a backdrop for free.
  // No close() in a cleanup: that fires the "close" event, and React's dev double-run of
  // effects would then immediately dismiss the dialog. Unmounting removes it anyway.
  useEffect(() => {
    if (!dialog.current.open) dialog.current.showModal()
  }, [])

  const toggle = (id) =>
    setPicked((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))

  async function forward() {
    setSending(true)
    setError('')
    try {
      await api(`/chats/${message.chat_id}/messages/${message.id}/forward`, {
        method: 'POST',
        body: { chat_ids: picked },
      })
      onDone(picked.length)
    } catch (err) {
      setError(err.message)
      setSending(false)
    }
  }

  return (
    <dialog ref={dialog} className="dialog" onClose={onClose} aria-labelledby="fwd-title">
      <header className="dialog-header">
        <h2 id="fwd-title">Forward message to…</h2>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
          ✕
        </button>
      </header>
      <p className="dialog-quote">{messagePreview(message)}</p>
      <ul className="user-list dialog-list">
        {(chats ?? []).filter((c) => canPost(c, user)).map((c) => (
          <li key={c.id}>
            <button
              type="button"
              className="user-row"
              onClick={() => toggle(c.id)}
              aria-pressed={picked.includes(c.id)}
            >
              <Avatar user={chatAvatarUser(c)} size={40} />
              <span className="user-row-name">{chatTitle(c)}</span>
              {picked.includes(c.id) && <span className="picked-check">✓</span>}
            </button>
          </li>
        ))}
      </ul>
      {error && <p className="auth-error">{error}</p>}
      <footer className="dialog-footer">
        <button
          type="button"
          className="primary-btn"
          disabled={!picked.length || sending}
          onClick={forward}
        >
          {sending ? 'Forwarding…' : `Forward${picked.length ? ` to ${picked.length}` : ''}`}
        </button>
      </footer>
    </dialog>
  )
}
