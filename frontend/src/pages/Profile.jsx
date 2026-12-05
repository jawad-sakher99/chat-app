import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import Avatar from '../components/Avatar'
import NotificationSettings from '../components/NotificationSettings'
import { disablePush } from '../push'

const MAX_AVATAR_MB = 5

export default function Profile() {
  const { user, setUser, logout } = useAuth()
  const fileInput = useRef(null)

  const [name, setName] = useState(user.display_name ?? '')
  const [bio, setBio] = useState(user.bio ?? '')
  const [saving, setSaving] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [message, setMessage] = useState(null) // { type: 'error' | 'ok', text }

  const dirty = name.trim() !== (user.display_name ?? '') || bio.trim() !== (user.bio ?? '')

  async function saveProfile(e) {
    e.preventDefault()
    setSaving(true)
    setMessage(null)
    try {
      const updated = await api('/users/me', {
        method: 'PATCH',
        body: { display_name: name, bio },
      })
      setUser(updated)
      setName(updated.display_name ?? '')
      setBio(updated.bio ?? '')
      setMessage({ type: 'ok', text: 'Profile saved' })
    } catch (err) {
      setMessage({ type: 'error', text: err.message })
    } finally {
      setSaving(false)
    }
  }

  async function uploadAvatar(e) {
    const file = e.target.files?.[0]
    e.target.value = '' // allow choosing the same file again later
    if (!file) return
    if (file.size > MAX_AVATAR_MB * 1024 * 1024) {
      setMessage({ type: 'error', text: `Image must be ${MAX_AVATAR_MB} MB or smaller` })
      return
    }
    const form = new FormData()
    form.append('file', file)
    setUploading(true)
    setMessage(null)
    try {
      setUser(await api('/users/me/avatar', { method: 'PUT', body: form }))
    } catch (err) {
      setMessage({ type: 'error', text: err.message })
    } finally {
      setUploading(false)
    }
  }

  async function removeAvatar() {
    setUploading(true)
    setMessage(null)
    try {
      setUser(await api('/users/me/avatar', { method: 'DELETE' }))
    } catch (err) {
      setMessage({ type: 'error', text: err.message })
    } finally {
      setUploading(false)
    }
  }

  return (
    <div className="side-screen">
      <header className="side-header">
        <Link to="/" className="icon-btn back-btn" aria-label="Back to chats">
          ←
        </Link>
        <h1>Profile</h1>
      </header>

      <div className="profile-body">
        <div className="profile-avatar">
          <button
            type="button"
            className="avatar-picker"
            onClick={() => fileInput.current.click()}
            disabled={uploading}
            aria-label="Change profile photo"
          >
            <Avatar user={user} size={160} />
            <span className="avatar-overlay">{uploading ? 'Uploading…' : 'Change photo'}</span>
          </button>
          <input
            ref={fileInput}
            type="file"
            accept="image/jpeg,image/png,image/webp,image/gif"
            onChange={uploadAvatar}
            hidden
          />
          {user.avatar_url && (
            <button type="button" className="text-btn" onClick={removeAvatar} disabled={uploading}>
              Remove photo
            </button>
          )}
        </div>

        <form className="profile-form" onSubmit={saveProfile}>
          <label>
            <span className="field-label">Name</span>
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              maxLength={50}
              placeholder={user.username}
            />
            <small>
              Shown to your friends instead of your username. {name.length}/50
            </small>
          </label>

          <label>
            <span className="field-label">About</span>
            <input
              value={bio}
              onChange={(e) => setBio(e.target.value)}
              maxLength={140}
              placeholder="Hey there! I am using Diwan."
            />
            <small>{bio.length}/140</small>
          </label>

          <div className="profile-readonly">
            <span className="field-label">Username</span>
            <span>@{user.username}</span>
          </div>
          <div className="profile-readonly">
            <span className="field-label">Email</span>
            <span>{user.email}</span>
          </div>

          <NotificationSettings />

          {message && (
            <p className={message.type === 'error' ? 'auth-error' : 'form-ok'} role="status">
              {message.text}
            </p>
          )}

          <button className="primary-btn" type="submit" disabled={!dirty || saving}>
            {saving ? 'Saving…' : 'Save'}
          </button>
        </form>

        <button
          type="button"
          className="text-btn danger-text logout-btn"
          onClick={async () => {
            // Stop notifications on this device first (a shared phone shouldn't get my messages).
            await disablePush().catch(() => {})
            logout()
          }}
        >
          Log out
        </button>
      </div>
    </div>
  )
}
