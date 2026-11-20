import { useMatch } from 'react-router-dom'
import ChatList from '../components/ChatList'
import Conversation from '../components/Conversation'
import GroupInfo from '../components/GroupInfo'
import NewGroup from './NewGroup'
import Profile from './Profile'
import Search from './Search'

// WhatsApp layout: left panel (chat list / search / profile) + right panel (conversation).
// On narrow screens only one panel shows: the conversation if one is open, else the left panel.
export default function ChatLayout() {
  const chatMatch = useMatch('/chats/:chatId')
  const infoMatch = useMatch('/chats/:chatId/info')
  const onSearch = useMatch('/search')
  const onNewGroup = useMatch('/new-group')
  const onProfile = useMatch('/profile')
  const match = chatMatch ?? infoMatch
  const chatId = match ? Number(match.params.chatId) : null

  return (
    <div className={`layout ${chatId ? 'chat-open' : ''}`}>
      <aside className="sidebar">
        {onSearch ? <Search /> : onNewGroup ? <NewGroup /> : onProfile ? <Profile /> : <ChatList />}
      </aside>
      <main className="main-panel">
        {infoMatch ? (
          <GroupInfo key={chatId} chatId={chatId} />
        ) : chatId ? (
          // key: switching chats starts a fresh conversation component (no leftover state).
          <Conversation key={chatId} chatId={chatId} />
        ) : (
          <div className="empty-main">
            <img src="/pwa-192x192.png" alt="" width="96" height="96" />
            <h2>Friends Chat</h2>
            <p>Pick a chat on the left, or tap 💬 to start a new one.</p>
          </div>
        )}
      </main>
    </div>
  )
}
