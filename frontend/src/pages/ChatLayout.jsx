import { useMatch } from 'react-router-dom'
import ChatList from '../components/ChatList'
import Conversation from '../components/Conversation'
import GroupInfo from '../components/GroupInfo'
import Admin from './Admin'
import NewGroup from './NewGroup'
import Profile from './Profile'
import Radio, { useRadioAutoPlay } from './Radio'
import Race from './Race'
import HelpDesk from './HelpDesk'
import TeamPage from './TeamPage'
import FlagBanner from '../components/FlagBanner'
import Schedule from './Schedule'
import Search from './Search'
import Logo from '../components/Logo'
import TabBar from '../components/TabBar'

// WhatsApp layout: left panel (chat list / search / profile) + right panel (conversation).
// On narrow screens only one panel shows: the conversation if one is open, else the left panel.
export default function ChatLayout() {
  const chatMatch = useMatch('/chats/:chatId')
  const infoMatch = useMatch('/chats/:chatId/info')
  const onSearch = useMatch('/search')
  const onNewGroup = useMatch('/new-group')
  const onProfile = useMatch('/profile')
  const onAdmin = useMatch('/admin')
  const onSchedule = useMatch('/schedule')
  const onRadio = useMatch('/radio')
  const onRace = useMatch('/race')
  const onHelpDesk = useMatch('/helpdesk')
  const teamMatch = useMatch('/teams/:teamId')
  useRadioAutoPlay() // organizers: new radio clips play on any screen
  const match = chatMatch ?? infoMatch
  const chatId = match ? Number(match.params.chatId) : null
  // Phones: the tab bar shows on the main screens, not inside a chat or a sub-page.
  const onHome = useMatch('/')
  const tabs = onHome || onSchedule || onProfile || onRadio || onRace

  return (
    // Pages shown in the right panel (a chat, Admin, Schedule) take the whole screen on mobile.
    <div className="app-shell">
    <FlagBanner />
    <div className={`layout ${chatId || onAdmin || onSchedule || onRadio || onRace || onHelpDesk || teamMatch ? 'chat-open' : ''} ${tabs ? 'with-tabs' : ''}`}>
      <aside className="sidebar">
        {onSearch ? <Search /> : onNewGroup ? <NewGroup /> : onProfile ? <Profile /> : <ChatList />}
      </aside>
      <main className="main-panel">
        {onAdmin ? (
          <Admin />
        ) : onSchedule ? (
          <Schedule />
        ) : onRadio ? (
          <Radio />
        ) : onRace ? (
          <Race />
        ) : onHelpDesk ? (
          <HelpDesk />
        ) : teamMatch ? (
          <TeamPage key={teamMatch.params.teamId} teamId={Number(teamMatch.params.teamId)} />
        ) : infoMatch ? (
          <GroupInfo key={chatId} chatId={chatId} />
        ) : chatId ? (
          // key: switching chats starts a fresh conversation component (no leftover state).
          <Conversation key={chatId} chatId={chatId} />
        ) : (
          <div className="empty-main">
            <Logo big />
            <p>Pick a chat on the left, or tap 💬 to start a new one.</p>
          </div>
        )}
      </main>
      {tabs && <TabBar />}
    </div>
    </div>
  )
}
