/// <reference lib="webworker" />
// Service worker: offline app shell (Workbox precache) + push notifications.
import { clientsClaim } from 'workbox-core'
import { cleanupOutdatedCaches, createHandlerBoundToURL, precacheAndRoute } from 'workbox-precaching'
import { NavigationRoute, registerRoute } from 'workbox-routing'

// Activate new versions right away (matches registerType: 'autoUpdate').
self.skipWaiting()
clientsClaim()

// The build replaces self.__WB_MANIFEST with the list of app files to cache.
const precached = self.__WB_MANIFEST
precacheAndRoute(precached)
cleanupOutdatedCaches()

// Single-page app: any page URL (e.g. /chats/12) loads the cached index.html.
// Only when index.html really is precached: in `npm run dev` the list is empty, and
// createHandlerBoundToURL would throw, stopping this script before the push handlers below.
if (precached.some((entry) => (entry.url ?? entry) === 'index.html')) {
  registerRoute(new NavigationRoute(createHandlerBoundToURL('index.html')))
}

// A push arrived (the server only pushes when the app is closed).
self.addEventListener('push', (event) => {
  let data = {}
  try {
    data = event.data ? event.data.json() : {}
  } catch {
    data = { body: event.data?.text() }
  }
  event.waitUntil(
    self.registration.showNotification(data.title || 'Friends Chat', {
      body: data.body || 'New message',
      icon: '/pwa-192x192.png',
      badge: '/favicon-64.png',
      tag: data.tag, // one notification per chat: newer messages replace it
      renotify: Boolean(data.tag), // …but still buzz for each new message
      data: { url: data.url || '/' },
    }),
  )
})

// Tapping a notification opens (or focuses) the app on that chat.
self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const url = new URL(event.notification.data?.url || '/', self.location.origin).href
  event.waitUntil(
    (async () => {
      const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
      const existing = windows.find((w) => new URL(w.url).origin === self.location.origin)
      if (existing) {
        await existing.focus()
        return existing.navigate(url)
      }
      return self.clients.openWindow(url)
    })(),
  )
})
