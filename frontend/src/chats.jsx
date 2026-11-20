import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { api } from './api'
import { displayName } from './components/Avatar'
import { useRealtimeEvents } from './realtime'

const ChatsContext = createContext(null)

// Holds the chat list so the sidebar and the open conversation share it:
// after sending a message, the conversation calls reload() and the list re-sorts.
export function ChatsProvider({ children }) {
  const [chats, setChats] = useState(null) // null = still loading
  const [error, setError] = useState('')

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
    if (event.type === 'message.new') {
      const msg = event.message
      const known = chatsRef.current?.some((c) => c.id === msg.chat_id)
      if (!known || msg.kind === 'system') {
        reload() // new chat, or members/name changed: fetch the fresh list
        return
      }
      // Move the chat to the top with the new preview.
      setChats((prev) => {
        const chat = prev.find((c) => c.id === msg.chat_id)
        return [{ ...chat, last_message: msg }, ...prev.filter((c) => c.id !== msg.chat_id)]
      })
    } else if (event.type === 'chat.removed') {
      setChats((prev) => prev?.filter((c) => c.id !== event.chat_id) ?? prev)
    } else if (event.type === 'resync') {
      reload() // we were offline: catch up
    }
  })

  return (
    <ChatsContext.Provider value={{ chats, error, reload }}>{children}</ChatsContext.Provider>
  )
}

export const useChats = () => useContext(ChatsContext)

// Title and avatar "user" for a chat (1-to-1: the other person; groups later).
export const chatTitle = (chat) =>
  chat.is_group ? chat.name : chat.other_user ? displayName(chat.other_user) : 'Deleted user'

export const chatAvatarUser = (chat) =>
  chat.other_user ?? { id: chat.id, username: chat.name || '?', avatar_url: null }
