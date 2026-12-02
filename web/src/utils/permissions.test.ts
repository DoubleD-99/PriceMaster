import { describe, expect, it } from 'vitest'

import {
  canAnalyze,
  canDecide,
  canManageScope,
  canSelectStore,
  canViewAnalyticsScreen,
} from './permissions'

describe('role permissions', () => {
  it('allows storekeeper only to view recommendations and dashboard', () => {
    expect(canAnalyze('storekeeper')).toBe(false)
    expect(canDecide('storekeeper')).toBe(false)
    expect(canViewAnalyticsScreen('storekeeper')).toBe(false)
    expect(canManageScope('storekeeper')).toBe(false)
    expect(canSelectStore('storekeeper')).toBe(false)
  })

  it('allows store admin to analyze within own store', () => {
    expect(canAnalyze('store_admin')).toBe(true)
    expect(canDecide('store_admin')).toBe(true)
    expect(canViewAnalyticsScreen('store_admin')).toBe(true)
    expect(canManageScope('store_admin')).toBe(false)
    expect(canSelectStore('store_admin')).toBe(false)
  })

  it('allows network admin to manage scope and select store', () => {
    expect(canAnalyze('network_admin')).toBe(true)
    expect(canManageScope('network_admin')).toBe(true)
    expect(canSelectStore('network_admin')).toBe(true)
  })
})
