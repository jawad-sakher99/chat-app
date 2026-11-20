import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api, clearToken, getToken, setToken } from './api'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  // While we check a saved token with /auth/me, don't redirect anywhere yet.
  const [loading, setLoading] = useState(() => Boolean(getToken()))

  useEffect(() => {
    if (!getToken()) return
    api('/auth/me')
      .then(setUser)
      .catch((err) => {
        if (err.status === 401) clearToken() // expired or invalid token
      })
      .finally(() => setLoading(false))
  }, [])

  const handleAuth = ({ access_token, user }) => {
    setToken(access_token)
    setUser(user)
  }

  const login = async (email, password) =>
    handleAuth(await api('/auth/login', { method: 'POST', body: { email, password } }))

  const signup = async (email, username, password) =>
    handleAuth(
      await api('/auth/signup', { method: 'POST', body: { email, username, password } }),
    )

  // Stable identity (useCallback): the WebSocket effect depends on it and must not
  // reconnect every time the user object changes.
  const logout = useCallback(() => {
    clearToken()
    setUser(null)
  }, [])

  return (
    // setUser is exposed so the profile page can update the user after edits.
    <AuthContext.Provider value={{ user, setUser, loading, login, signup, logout }}>
      {children}
    </AuthContext.Provider>
  )
}

export const useAuth = () => useContext(AuthContext)
