import { beforeEach, describe, expect, it } from 'vitest'

import type { UserInfo } from '../types/api'
import { resolveStoreIdForSession, useStoreContext } from './storeContext'

function userInfo(role: UserInfo['role'], storeId: number | null): UserInfo {
  return {
    user_id: 1,
    username: 'test',
    role,
    store_id: storeId,
    store_ids: storeId === null ? [7] : [storeId],
  }
}

describe('useStoreContext', () => {
  beforeEach(() => {
    localStorage.clear()
    useStoreContext.setState({ storeId: null })
  })

  it('persists the selected store in localStorage', () => {
    useStoreContext.getState().setStoreId(7)

    expect(useStoreContext.getState().storeId).toBe(7)
    expect(localStorage.getItem('pricemaster-store')).toContain('"storeId":7')
  })

  it('allows clearing the selected store', () => {
    useStoreContext.getState().setStoreId(7)
    useStoreContext.getState().setStoreId(null)

    expect(useStoreContext.getState().storeId).toBeNull()
  })

  it('keeps a valid stored store for network_admin after refresh', () => {
    useStoreContext.getState().setStoreId(7)

    expect(resolveStoreIdForSession(userInfo('network_admin', null))).toBe(7)
  })

  it('ignores a stored store that is outside the user scope', () => {
    useStoreContext.getState().setStoreId(9)

    expect(resolveStoreIdForSession(userInfo('network_admin', null))).toBeNull()
  })

  it('prefers the store assigned by the server', () => {
    useStoreContext.getState().setStoreId(7)

    expect(resolveStoreIdForSession(userInfo('storekeeper', 3))).toBe(3)
  })
})
