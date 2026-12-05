import { useEffect, useState } from 'react'
import Lights from './Lights'
import Logo from './Logo'

// While the server wakes up: the lights come on red one by one; when it answers they
// turn green for a moment, then the app shows.
export default function Splash({ green }) {
  return (
    <div className="splash" role="status">
      <Logo big />
      <Lights state={green ? 'green' : 'red'} />
      <p>{green ? 'Lights out and away we go' : 'Connecting to the pit wall…'}</p>
    </div>
  )
}

const GREEN_MS = 450

// Show the splash while `loading`, plus a short green moment after it ends.
export function useSplash(loading) {
  const [hold, setHold] = useState(loading)
  useEffect(() => {
    if (loading) return setHold(true)
    const t = setTimeout(() => setHold(false), GREEN_MS)
    return () => clearTimeout(t)
  }, [loading])
  return { show: loading || hold, green: !loading }
}
