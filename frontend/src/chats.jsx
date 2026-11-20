import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api } from './api'
import { displayName } from './components/Avatar'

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

  // Until real-time arrives (feature 6), pick up new messages when the tab regains focus.
  useEffect(() => {
    window.addEventListener('focus', reload)
    return () => window.removeEventListener('focus', reload)
  }, [reload])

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
