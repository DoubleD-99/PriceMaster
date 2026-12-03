import { create } from 'zustand'
import { createJSONStorage, persist } from 'zustand/middleware'

import type { UserInfo } from '../types/api'
import { clearSession, markSession } from './sessionHint'

interface AuthState {
  token: string | null
  userInfo: UserInfo | null
  sessionExpired: boolean
  login: (token: string, userInfo: UserInfo) => void
  logout: () => void
  expireSession: () => void
}

// Токен и профиль живут в sessionStorage: переживают перезагрузку вкладки,
// но не шарятся между вкладками и очищаются при закрытии (SDD §4.1).
export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      token: null,
      userInfo: null,
      sessionExpired: false,
      login: (token, userInfo) => {
        markSession()
        set({ token, userInfo, sessionExpired: false })
      },
      logout: () => {
        clearSession()
        set({ token: null, userInfo: null, sessionExpired: false })
      },
      expireSession: () => {
        clearSession()
        set({ token: null, userInfo: null, sessionExpired: true })
      },
    }),
    {
      name: 'pricemaster-auth',
      storage: createJSONStorage(() => sessionStorage),
      partialize: (state) => ({ token: state.token, userInfo: state.userInfo }),
    },
  ),
)
