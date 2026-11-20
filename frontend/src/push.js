import { api } from './api'

// Browser side of Web Push: ask permission, subscribe with the server's VAPID public
// key, and send the subscription to the backend.

export const pushSupported = () =>
  'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window

// iPhone/iPad only allow web push for apps added to the Home Screen (iOS 16.4+).
export const isIos = () => /iphone|ipad|ipod/i.test(navigator.userAgent)
export const isInstalled = () =>
  window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true

// The VAPID key is base64url text; pushManager.subscribe() wants raw bytes.
function keyToBytes(base64url) {
  const padded = (base64url + '='.repeat((4 - (base64url.length % 4)) % 4))
    .replace(/-/g, '+')
    .replace(/_/g, '/')
  return Uint8Array.from(atob(padded), (c) => c.charCodeAt(0))
}

async function currentSubscription() {
  const reg = await navigator.serviceWorker.ready
  return reg.pushManager.getSubscription()
}

// 'unsupported' | 'blocked' | 'on' | 'off'
export async function pushStatus() {
  if (!pushSupported()) return 'unsupported'
  if (Notification.permission === 'denied') return 'blocked'
  const sub = await currentSubscription()
  return sub && Notification.permission === 'granted' ? 'on' : 'off'
}

export async function enablePush() {
  const permission = await Notification.requestPermission()
  if (permission !== 'granted') {
    throw new Error('Notifications are blocked. Allow them in your browser settings.')
  }
  const { public_key } = await api('/push/public-key')
  const reg = await navigator.serviceWorker.ready
  const sub =
    (await reg.pushManager.getSubscription()) ??
    (await reg.pushManager.subscribe({
      userVisibleOnly: true, // browsers require that every push shows a notification
      applicationServerKey: keyToBytes(public_key),
    }))
  await api('/push/subscribe', { method: 'POST', body: sub.toJSON() })
}

// Turn off on this device (also used on logout so a shared device stops getting your messages).
export async function disablePush() {
  if (!pushSupported()) return
  const sub = await currentSubscription()
  if (!sub) return
  try {
    await api('/push/unsubscribe', { method: 'POST', body: { endpoint: sub.endpoint } })
  } finally {
    await sub.unsubscribe()
  }
}
