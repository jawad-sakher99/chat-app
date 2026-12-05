import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import UserPicker from '../components/UserPicker'

// "New chat" screen: find a friend by username and open the 1-to-1 chat.
export default function Search() {
  const [opening, setOpening] = useState(null) // id of the user whose chat is opening
  const [error, setError] = useState('')
  const navigate = useNavigate()
  const { user } = useAuth()

  // Tap a person: get (or create) the 1-to-1 chat with them, then open it.
  async function openChat(other) {
    setOpening(other.id)
    setError('')
    try {
      const chat = await api('/chats/direct', { method: 'POST', body: { user_id: other.id } })
      navigate(`/chats/${chat.id}`)
    } catch (err) {
      setError(err.message)
      setOpening(null)
    }
  }

  return (
    <div className="side-screen">
      <header className="side-header">
        <Link to="/" className="icon-btn back-btn" aria-label="Back to chats">
          ←
        </Link>
        <h1>New chat</h1>
      </header>

      {user.role === 'admin' && ( // only admins create groups (also enforced by the server)
        <Link to="/new-group" className="user-row new-group-row">
          <span className="avatar avatar-fallback new-group-icon" aria-hidden="true">
            👥
          </span>
          <span className="user-row-name">New group</span>
        </Link>
      )}

      {error && <p className="auth-error list-error">{error}</p>}
      <UserPicker onPick={openChat} busyId={opening} busyText="Opening chat…" />
    </div>
  )
}
