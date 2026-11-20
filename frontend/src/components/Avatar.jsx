import { useState } from 'react'

const COLORS = ['#00a884', '#53bdeb', '#ff7a6b', '#a17fe0', '#f7b500', '#e26ab6', '#34a0a4', '#6b8afd']

export const displayName = (user) => user.display_name || user.username

// Stable colour per user (avatar background, sender names in groups).
export const colorFor = (id) => COLORS[id % COLORS.length]

function initials(user) {
  const words = displayName(user).replace(/_/g, ' ').trim().split(/\s+/)
  return words.slice(0, 2).map((w) => w[0]?.toUpperCase() ?? '').join('')
}

// Round profile picture; falls back to coloured initials when there's no photo
// (or the short-lived photo link has expired).
export default function Avatar({ user, size = 40 }) {
  const [failedUrl, setFailedUrl] = useState(null)
  const style = { width: size, height: size, fontSize: size * 0.4 }

  if (user.avatar_url && user.avatar_url !== failedUrl) {
    return (
      <img
        className="avatar"
        src={user.avatar_url}
        alt=""
        style={style}
        onError={() => setFailedUrl(user.avatar_url)}
      />
    )
  }
  return (
    <span
      className="avatar avatar-fallback"
      style={{ ...style, background: colorFor(user.id) }}
      aria-hidden="true"
    >
      {initials(user)}
    </span>
  )
}
