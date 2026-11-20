import { Link } from 'react-router-dom'
import { useAuth } from '../auth'
import Avatar, { displayName } from '../components/Avatar'
import ThemeToggle from '../components/ThemeToggle'

// Placeholder until the chat UI is built (features 4+).
export default function Home() {
  const { user, logout } = useAuth()
  return (
    <div className="home">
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
      <main className="home-body">
        <p>
          Logged in as <strong>@{user.username}</strong> ({user.email})
          {user.bio && (
            <>
              <br />
              <em>{user.bio}</em>
            </>
          )}
        </p>
      </main>
    </div>
  )
}
