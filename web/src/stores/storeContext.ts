import { create } from 'zustand'
import { createJSONStorage, persist } from 'zustand/middleware'

import type { UserInfo } from '../types/api'
import { canSelectStore } from '../utils/permissions'

interface StoreContextState {
  storeId: number | null
  setStoreId: (id: number | null) => void
}

// Выбранный магазин сохраняется в localStorage, чтобы не сбрасывался
// при перезагрузке (SDD §4.1); уходит в заголовке X-Store-ID.
export const useStoreContext = create<StoreContextState>()(
  persist(
    (set) => ({
      storeId: null,
      setStoreId: (storeId) => set({ storeId }),
    }),
    {
      name: 'pricemaster-store',
      storage: createJSONStorage(() => localStorage),
    },
  ),
)

export function resolveStoreIdForSession(userInfo: UserInfo): number | null {
  if (userInfo.store_id !== null) return userInfo.store_id
  const storedStoreId = useStoreContext.getState().storeId
  if (
    canSelectStore(userInfo.role) &&
    storedStoreId !== null &&
    userInfo.store_ids.includes(storedStoreId)
  ) {
    return storedStoreId
  }
  return null
}
