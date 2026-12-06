import { useCallback, useEffect, useState } from 'react'
import { api } from './api'
import { useRealtimeEvents } from './realtime'

// Help Desk inbox for organizers (P10.5), re-fetched when a thread changes.
// `read` only when I read (clears my unread); others' reads in Announcements would be noise.
const isSupportEvent = (e, myId) =>
  (e.type === 'message.new' && e.chat_kind === 'support') ||
  e.type === 'support.changed' ||
  (e.type === 'read' && e.user_id === myId) ||
  e.type === 'resync'

export function useSupportInbox(enabled, myId) {
  const [items, setItems] = useState(null)
  const load = useCallback(() => {
    if (enabled) api('/support/inbox').then(setItems, () => {})
  }, [enabled])
  useEffect(load, [load])
  useRealtimeEvents((e) => isSupportEvent(e, myId) && load())
  return { items, reload: load }
}
