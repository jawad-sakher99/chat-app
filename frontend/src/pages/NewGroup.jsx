import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useChats } from '../chats'
import Avatar, { displayName } from '../components/Avatar'
import UserPicker from '../components/UserPicker'

// "New group": pick members, name the group, create it.
export default function NewGroup() {
  const [members, setMembers] = useState([]) // picked users
  const [name, setName] = useState('')
  const [creating, setCreating] = useState(false)
  const [error, setError] = useState('')
  const { reload } = useChats()
  const navigate = useNavigate()

  const toggle = (user) =>
    setMembers((prev) =>
      prev.some((m) => m.id === user.id) ? prev.filter((m) => m.id !== user.id) : [...prev, user],
    )

  async function create(e) {
    e.preventDefault()
    setCreating(true)
    setError('')
    try {
      const chat = await api('/chats/group', {
        method: 'POST',
        body: { name, member_ids: members.map((m) => m.id) },
      })
      reload()
      navigate(`/chats/${chat.id}`)
    } catch (err) {
      setError(err.message)
      setCreating(false)
    }
  }

  return (
    <div className="side-screen">
      <header className="side-header">
        <Link to="/search" className="icon-btn back-btn" aria-label="Back">
          ←
        </Link>
        <h1>New group</h1>
      </header>

      <form className="group-form" onSubmit={create}>
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Group name"
          aria-label="Group name"
          maxLength={50}
          required
        />
        {members.length > 0 && (
          <ul className="chips" aria-label="Selected members">
            {members.map((m) => (
              <li key={m.id}>
                <button type="button" className="chip" onClick={() => toggle(m)} title="Remove">
                  <Avatar user={m} size={22} />
                  {displayName(m)} ✕
                </button>
              </li>
            ))}
          </ul>
        )}
        {error && <p className="auth-error">{error}</p>}
        <button
          className="primary-btn"
          type="submit"
          disabled={creating || !members.length || !name.trim()}
        >
          {creating
            ? 'Creating…'
            : `Create group${members.length ? ` (${members.length + 1} people)` : ''}`}
        </button>
      </form>

      <UserPicker
        onPick={toggle}
        selectedIds={members.map((m) => m.id)}
        autoFocus={false}
      />
    </div>
  )
}
