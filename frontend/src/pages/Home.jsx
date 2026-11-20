import { useAuth } from '../auth'
import ThemeToggle from '../components/ThemeToggle'

// Placeholder until the chat UI is built (features 4+).
export default function Home() {
  const { user, logout } = useAuth()
  return (
    <div className="home">
      <header className="topbar">
        <strong>Friends Chat</strong>
        <div className="topbar-actions">
          <ThemeToggle />
          <button type="button" className="text-btn" onClick={logout}>
            Log out
          </button>
        </div>
      </header>
      <main className="home-body">
        <p>
          Logged in as <strong>@{user.username}</strong> ({user.email})
        </p>
      </main>
    </div>
  )
}
