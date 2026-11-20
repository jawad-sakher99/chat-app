import { useEffect, useState } from 'react'
import { disablePush, enablePush, isInstalled, isIos, pushStatus } from '../push'

// Notifications on/off for this device (Profile page).
export default function NotificationSettings() {
  const [status, setStatus] = useState('loading') // loading | unsupported | blocked | on | off
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    pushStatus().then(setStatus, () => setStatus('unsupported'))
  }, [])

  async function toggle() {
    setBusy(true)
    setError('')
    try {
      if (status === 'on') await disablePush()
      else await enablePush()
      setStatus(await pushStatus())
    } catch (err) {
      setError(err.message)
      setStatus(await pushStatus().catch(() => 'unsupported'))
    } finally {
      setBusy(false)
    }
  }

  let hint = 'Get a notification for new messages when the app is closed.'
  if (status === 'unsupported') {
    hint =
      isIos() && !isInstalled()
        ? 'On iPhone: tap Share → “Add to Home Screen”, open the app from there, then turn this on.'
        : "This browser doesn't support push notifications."
  } else if (status === 'blocked') {
    hint = 'Notifications are blocked for this site. Allow them in your browser settings.'
  }

  return (
    <div className="notif-settings">
      <div className="notif-text">
        <span className="field-label">Notifications</span>
        <small>{hint}</small>
        {error && <small className="notif-error">{error}</small>}
      </div>
      {(status === 'on' || status === 'off') && (
        <button
          type="button"
          role="switch"
          aria-checked={status === 'on'}
          aria-label="Push notifications"
          className={`switch ${status === 'on' ? 'on' : ''}`}
          onClick={toggle}
          disabled={busy}
        >
          <span />
        </button>
      )}
    </div>
  )
}
