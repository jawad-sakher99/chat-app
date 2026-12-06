import { Link } from 'react-router-dom'
import { FLAGS, useTrackFlag } from '../race'

// Track status strip on top of every screen (P10.2). Tap → Race tab.
export default function FlagBanner() {
  const flag = useTrackFlag()
  if (!flag) return null
  const f = FLAGS[flag.flag]
  return (
    <Link to="/race" className={`flag-banner flag-${flag.flag}`} role="status" aria-live="polite">
      <strong>{f.label}</strong>
      <span>{flag.message || f.text}</span>
    </Link>
  )
}
