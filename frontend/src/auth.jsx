import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api, clearToken, getToken, setToken } from './api'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  // While we check a saved token with /auth/me, don't redirect anywhere yet.
  const [loading, setLoading] = useState(() => Boolean(getToken()) || window.location.hash.includes('paddock='))

  useEffect(() => {
    // Opened from JAGP Paddock: https://<diwan>/#paddock=<ticket>. Trade the ticket for a Diwan login, then
    // drop it from the address bar so it is not kept in the history.
    const ticket = new URLSearchParams(window.location.hash.slice(1)).get('paddock')
    if (ticket) {
      history.replaceState(null, '', window.location.pathname + window.location.search)
      api('/auth/paddock', { method: 'POST', body: { ticket } })
        .then(({ access_token, user }) => {
          setToken(access_token)
          setUser(user)
        })
        .catch(() => {
          // Expired or turned off: fall back to a saved login, or the login page
          if (!getToken()) return
          return api('/auth/me').then(setUser).catch((err) => err.status === 401 && clearToken())
        })
        .finally(() => setLoading(false))
      return
    }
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

  // Any endpoint that answers with {access_token, user}: sign-up, password reset, login.
  const authWith = async (path, body) => handleAuth(await api(path, { method: 'POST', body }))
  const login = (email, password) => authWith('/auth/login', { email, password })

  // Stable identity (useCallback): the WebSocket effect depends on it and must not
  // reconnect every time the user object changes.
  const logout = useCallback(() => {
    clearToken()
    setUser(null)
  }, [])

  return (
    // setUser is exposed so the profile page can update the user after edits.
    <AuthContext.Provider value={{ user, setUser, loading, login, authWith, logout }}>
      {children}
    </AuthContext.Provider>
  )
}

export const useAuth = () => useContext(AuthContext)
