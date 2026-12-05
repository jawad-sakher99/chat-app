import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { API_URL, getToken } from './api'
import { useAuth } from './auth'

const RealtimeContext = createContext(null)

// http://host:8000 -> ws://host:8000/ws   (https -> wss in production)
const WS_URL = API_URL.replace(/^http/, 'ws') + '/ws'
const PING_EVERY_MS = 25_000 // keeps proxies from closing an idle socket
const MAX_RETRY_MS = 30_000
const CLOSE_UNAUTHORIZED = 4401

// One WebSocket per logged-in tab. Components subscribe to server events:
//   { type: 'message.new', message } · { type: 'chat.removed', chat_id } · ...
// After a reconnect, subscribers get { type: 'resync' } so they can re-fetch anything
// they missed while offline.
export function RealtimeProvider({ children }) {
  const { logout } = useAuth()
  const [status, setStatus] = useState('connecting') // connecting | open | offline
  const listeners = useRef(new Set())
  const socketRef = useRef(null)

  const emit = (event) => listeners.current.forEach((fn) => fn(event))

  useEffect(() => {
    let stopped = false
    let retryTimer = null
    let pingTimer = null
    let attempt = 0
    let everConnected = false

    function connect() {
      clearTimeout(retryTimer)
      if (stopped) return
      setStatus('connecting')
      const ws = new WebSocket(WS_URL)
      socketRef.current = ws

      ws.onopen = () => ws.send(JSON.stringify({ type: 'auth', token: getToken() }))

      ws.onmessage = (e) => {
        let event
        try {
          event = JSON.parse(e.data)
        } catch {
          return
        }
        if (event.type === 'ready') {
          attempt = 0
          setStatus('open')
          reportVisibility()
          clearInterval(pingTimer)
          pingTimer = setInterval(() => ws.send(JSON.stringify({ type: 'ping' })), PING_EVERY_MS)
          if (everConnected) emit({ type: 'resync' })
          everConnected = true
          return
        }
        if (event.type !== 'pong') emit(event)
      }

      ws.onclose = (e) => {
        clearInterval(pingTimer)
        if (socketRef.current === ws) socketRef.current = null
        if (stopped) return
        if (e.code === CLOSE_UNAUTHORIZED) {
          logout() // token expired or invalid: back to the login screen
          return
        }
        setStatus('offline')
        // Exponential backoff with jitter: 1s, 2s, 4s … up to 30s.
        const delay = Math.min(MAX_RETRY_MS, 1000 * 2 ** attempt) * (0.75 + Math.random() / 2)
        attempt += 1
        retryTimer = setTimeout(connect, delay)
      }
    }

    // Tell the server when the app goes to the background: a hidden tab counts as
    // offline there, so the user also gets a push notification.
    function reportVisibility() {
      const ws = socketRef.current
      if (ws?.readyState === WebSocket.OPEN)
        ws.send(JSON.stringify({ type: 'visibility', visible: document.visibilityState === 'visible' }))
    }

    // Reconnect right away when the network comes back or the app is reopened.
    const reconnectNow = () => {
      reportVisibility()
      if (!socketRef.current && !stopped && document.visibilityState === 'visible') {
        attempt = 0
        connect()
      }
    }
    window.addEventListener('online', reconnectNow)
    document.addEventListener('visibilitychange', reconnectNow)

    connect()
    return () => {
      stopped = true
      clearTimeout(retryTimer)
      clearInterval(pingTimer)
      window.removeEventListener('online', reconnectNow)
      document.removeEventListener('visibilitychange', reconnectNow)
      socketRef.current?.close()
    }
  }, [logout])

  const subscribe = useCallback((fn) => {
    listeners.current.add(fn)
    return () => listeners.current.delete(fn)
  }, [])

  // Send a client event (e.g. typing). Silently dropped while offline.
  const send = useCallback((event) => {
    const ws = socketRef.current
    if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify(event))
  }, [])

  return (
    <RealtimeContext.Provider value={{ status, subscribe, send }}>
      {children}
    </RealtimeContext.Provider>
  )
}

export const useRealtime = () => useContext(RealtimeContext)

// Convenience hook: run `handler` for every server event while the component is mounted.
export function useRealtimeEvents(handler) {
  const { subscribe } = useRealtime()
  const latest = useRef(handler)
  useEffect(() => {
    latest.current = handler
  })
  useEffect(() => subscribe((event) => latest.current(event)), [subscribe])
}
