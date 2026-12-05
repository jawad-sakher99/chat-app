import { BrowserRouter, Navigate, Outlet, Route, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from './auth'
import { ChatsProvider } from './chats'
import { RealtimeProvider } from './realtime'
import AuthPage from './pages/AuthPage'
import ChatLayout from './pages/ChatLayout'

// Only logged-in users get through; others go to /login.
function RequireAuth({ children }) {
  const { user, loading } = useAuth()
  if (loading) return <div className="splash">Loading…</div>
  return user ? children : <Navigate to="/login" replace />
}

// Logged-in users visiting /login or /signup are sent home.
function GuestOnly({ children }) {
  const { user, loading } = useAuth()
  if (loading) return <div className="splash">Loading…</div>
  return user ? <Navigate to="/" replace /> : children
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          {/* One persistent layout for all logged-in screens: the chat list stays
              loaded while you move between chats, search and profile. */}
          <Route
            element={
              <RequireAuth>
                <RealtimeProvider>
                  <ChatsProvider>
                    <ChatLayout />
                    <Outlet />
                  </ChatsProvider>
                </RealtimeProvider>
              </RequireAuth>
            }
          >
            <Route path="/" element={null} />
            <Route path="/search" element={null} />
            <Route path="/new-group" element={null} />
            <Route path="/profile" element={null} />
            <Route path="/admin" element={null} />
            <Route path="/schedule" element={null} />
            <Route path="/chats/:chatId" element={null} />
            <Route path="/chats/:chatId/info" element={null} />
          </Route>
          <Route path="/login" element={<GuestOnly><AuthPage key="login" mode="login" /></GuestOnly>} />
          <Route path="/signup" element={<GuestOnly><AuthPage key="signup" mode="signup" /></GuestOnly>} />
          <Route path="/forgot" element={<GuestOnly><AuthPage key="forgot" mode="forgot" /></GuestOnly>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}
