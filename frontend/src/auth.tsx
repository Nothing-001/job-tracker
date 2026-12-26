import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { api, setUnauthorizedHandler, tokenStore } from './api'
import type { User } from './api'
import { forgetAll } from './kept'
import { remembered } from './util'

interface AuthState {
  user: User | null
  loading: boolean
  login: (email: string, password: string) => Promise<void>
  register: (email: string, name: string, password: string) => Promise<void>
  logout: () => void
}

const AuthContext = createContext<AuthState | null>(null)

// Who's signed in is remembered with the token, so the app opens straight away instead of asking the server first. The
// server still has the last word: a token it no longer accepts signs you out with the first answer.
const lastUser = remembered('jt_user')
const signedIn = (): User | null => (tokenStore.get() ? JSON.parse(lastUser.get() ?? 'null') : null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState(signedIn)
  // A token without a name (from before names were remembered): wait for the server to say whose it is.
  const [loading, setLoading] = useState(() => user === null && tokenStore.get() !== null)

  const know = useCallback((me: User) => {
    lastUser.set(JSON.stringify(me))
    setUser(me)
  }, [])
  const logout = useCallback(() => {
    tokenStore.set(null)
    lastUser.set(null)
    forgetAll()
    setUser(null)
  }, [])

  useEffect(() => {
    setUnauthorizedHandler(logout)
    if (!tokenStore.get()) return
    api
      .me()
      .then(know)
      .catch(() => {}) // a server that can't be reached isn't a reason to sign you out
      .finally(() => setLoading(false))
  }, [know, logout])

  const enter = useCallback(
    async (token: string) => {
      tokenStore.set(token)
      know(await api.me())
    },
    [know],
  )

  const value = useMemo<AuthState>(
    () => ({
      user,
      loading,
      logout,
      login: async (email, password) => enter((await api.login(email, password)).access_token),
      register: async (email, name, password) => enter((await api.register(email, name, password)).access_token),
    }),
    [user, loading, logout, enter],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
