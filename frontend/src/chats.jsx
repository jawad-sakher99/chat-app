import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { api } from './api'
import { useAuth } from './auth'
import { displayName } from './components/Avatar'
import { useRealtimeEvents } from './realtime'
import { formatDuration } from './useVoiceRecorder'

const ChatsContext = createContext(null)
const TYPING_SHOWN_MS = 5000 // hide "typing…" if no new typing event arrives

// Holds the chat list so the sidebar and the open conversation share it:
// after sending a message, the conversation calls reload() and the list re-sorts.
export function ChatsProvider({ children }) {
  const { user } = useAuth()
  const [chats, setChats] = useState(null) // null = still loading
  const [error, setError] = useState('')
  // Who is typing where: { [chatId]: { [userId]: expiresAt } }. Never stored on the server.
  const [typing, setTyping] = useState({})

  const stopTyping = useCallback((chatId, userId) => {
    setTyping((prev) => {
      if (!prev[chatId]?.[userId]) return prev
      const { [userId]: _, ...rest } = prev[chatId]
      return { ...prev, [chatId]: rest }
    })
  }, [])

  const reload = useCallback(async () => {
    try {
      setChats(await api('/chats'))
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }, [])

  // First load.
  useEffect(() => {
    let cancelled = false
    api('/chats')
      .then((list) => !cancelled && setChats(list))
      .catch((err) => !cancelled && setError(err.message))
    return () => {
      cancelled = true
    }
  }, [])

  const chatsRef = useRef(chats)
  useEffect(() => {
    chatsRef.current = chats
  })

  // Live updates from the server.
  useRealtimeEvents((event) => {
    if (event.type === 'typing') {
      const { chat_id: chatId, user_id: userId } = event
      const expiresAt = Date.now() + TYPING_SHOWN_MS
      setTyping((prev) => ({ ...prev, [chatId]: { ...prev[chatId], [userId]: expiresAt } }))
      setTimeout(() => {
        setTyping((prev) => {
          if (prev[chatId]?.[userId] !== expiresAt) return prev // refreshed by a newer event
          const { [userId]: _, ...rest } = prev[chatId]
          return { ...prev, [chatId]: rest }
        })
      }, TYPING_SHOWN_MS)
    } else if (event.type === 'message.new') {
      // Organizers handle Help Desk threads in the inbox, not in the chat list.
      if (event.chat_kind === 'support' && isOrganizer(user)) return
      const msg = event.message
      stopTyping(msg.chat_id, msg.sender_id) // their message arrived: they stopped typing
      const known = chatsRef.current?.some((c) => c.id === msg.chat_id)
      if (!known || msg.kind === 'system') {
        reload() // new chat, or members/name changed: fetch the fresh list
        return
      }
      // Move the chat to the top with the new preview; count it as unread if it's not mine.
      const fromOther = msg.sender_id !== user.id
      setChats((prev) => {
        const chat = prev.find((c) => c.id === msg.chat_id)
        const unread_count = chat.unread_count + (fromOther ? 1 : 0)
        return [{ ...chat, last_message: msg, unread_count }, ...prev.filter((c) => c.id !== msg.chat_id)]
      })
    } else if (event.type === 'read' && event.user_id === user.id) {
      // I read this chat (here or on another device): clear its badge.
      setChats((prev) => prev?.map((c) => (c.id === event.chat_id ? { ...c, unread_count: 0 } : c)))
    } else if (event.type === 'message.updated') {
      // Edited/deleted: refresh the preview if it's the chat's last message.
      const msg = event.message
      setChats((prev) =>
        prev?.map((c) => (c.last_message?.id === msg.id ? { ...c, last_message: msg } : c)),
      )
    } else if (event.type === 'chat.removed') {
      setChats((prev) => prev?.filter((c) => c.id !== event.chat_id) ?? prev)
    } else if (event.type === 'resync') {
      reload() // we were offline: catch up
    }
  })

  return (
    <ChatsContext.Provider value={{ chats, error, reload, typing }}>
      {children}
    </ChatsContext.Provider>
  )
}

export const useChats = () => useContext(ChatsContext)

// "typing…" / "Ben is typing…" / "Ben and Cat are typing…" for a chat, or null.
export function typingLabel(chat, typing, myId) {
  const ids = Object.keys(typing[chat.id] ?? {})
    .map(Number)
    .filter((id) => id !== myId)
  if (!ids.length) return null
  if (!chat.is_group) return 'typing…'
  const names = ids.map((id) => {
    const m = chat.members.find((x) => x.id === id)
    return m ? displayName(m) : 'Someone'
  })
  return names.length === 1 ? `${names[0]} is typing…` : `${names.join(' and ')} are typing…`
}

// One-line text for a message: "📷 Photo: caption", or the text itself.
export function messagePreview(m) {
  if (!m) return ''
  if (m.kind === 'image') return m.text ? `📷 ${m.text}` : '📷 Photo'
  if (m.kind === 'video') return m.text ? `🎥 ${m.text}` : '🎥 Video'
  if (m.kind === 'file') return `📎 ${m.media_name ?? 'File'}`
  if (m.kind === 'poll') return `📊 ${m.text}`
  if (m.kind === 'voice') {
    return m.media_duration_ms ? `🎤 Voice message (${formatDuration(m.media_duration_ms)})` : '🎤 Voice message'
  }
  return m.text
}

// Title and avatar "user" for a chat (1-to-1: the other person; groups later).
export const chatTitle = (chat) =>
  chat.kind === 'support'
    ? `Help Desk · ${chat.name}`
    : chat.is_group
    ? chat.name
    : chat.other_user
    ? displayName(chat.other_user)
    : 'Deleted user'

// JAGP chat rules (the server enforces them too; this only hides what wouldn't work).
// Announcements: only organizers/admins post. Announcements + team groups are managed
// by the system (no rename / add / leave).
export const isOrganizer = (user) => ['organizer', 'admin'].includes(user.role)
export const canPost = (chat, user) =>
  chat.kind === 'radio' ? false : chat.kind !== 'announcements' || isOrganizer(user)
// Pins (P10.6): organizers in Announcements, any member elsewhere, nobody in the Radio.
export const canPin = (chat, user) =>
  chat.kind !== 'radio' && (chat.kind !== 'announcements' || isOrganizer(user))
// Polls (P10.7): groups, team groups, and Announcements for organizers.
export const canPoll = (chat, user) =>
  ['group', 'team'].includes(chat.kind) || (chat.kind === 'announcements' && isOrganizer(user))
export const isManaged = (chat) => ['announcements', 'team', 'radio', 'support'].includes(chat.kind)
// Announcements stay pinned on top; the rest keep their order (latest activity first).
export const pinAnnouncements = (chats) => [
  ...chats.filter((c) => c.kind === 'announcements'),
  ...chats.filter((c) => c.kind !== 'announcements'),
]

export const chatAvatarUser = (chat) =>
  chat.other_user ?? { id: chat.id, username: chat.name || '?', avatar_url: null }
