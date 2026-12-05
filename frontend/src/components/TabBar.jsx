import { NavLink } from 'react-router-dom'

// Bottom tab bar (phones only; hidden on desktop by CSS).
const TABS = [
  { to: '/', label: 'Chats', icon: <path d="M4 5h16v11H8l-4 4z" /> },
  {
    to: '/schedule',
    label: 'Schedule',
    icon: (
      <>
        <rect x="4" y="5" width="16" height="15" rx="2" />
        <path d="M4 10h16M9 3v4M15 3v4" />
      </>
    ),
  },
  {
    to: '/profile',
    label: 'Profile',
    icon: (
      <>
        <circle cx="12" cy="8" r="4" />
        <path d="M4 21c1-4 4-6 8-6s7 2 8 6" />
      </>
    ),
  },
]

export default function TabBar() {
  return (
    <nav className="tab-bar" aria-label="Main">
      {TABS.map((t) => (
        <NavLink key={t.to} to={t.to} end className="tab">
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
            {t.icon}
          </svg>
          {t.label}
        </NavLink>
      ))}
    </nav>
  )
}
