import type { AxiosResponse, InternalAxiosRequestConfig } from 'axios'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from './client'
import { useAuthStore } from '../stores/authStore'
import { useNetworkStore } from '../stores/networkStore'
import { useStoreContext } from '../stores/storeContext'

type Config = InternalAxiosRequestConfig

function ok(config: Config, data: unknown = {}): AxiosResponse {
  return { data, status: 200, statusText: 'OK', headers: {}, config }
}

function unauthorized(config: Config, errorCode = 'UNAUTHORIZED') {
  return Promise.reject({
    response: {
      status: 401,
      data: { error_code: errorCode, message: 'Требуется Authorization: Bearer <token>' },
    },
    config,
  })
}

const refreshedToken = {
  token: 'refreshed-token',
  user_info: {
    user_id: 1,
    username: 'network_admin',
    role: 'network_admin' as const,
    store_id: null,
    store_ids: [1, 2, 3],
  },
}

describe('api interceptors', () => {
  beforeEach(() => {
    sessionStorage.clear()
    localStorage.clear()
    useAuthStore.setState({ token: null, userInfo: null, sessionExpired: false })
    useStoreContext.setState({ storeId: null })
    useNetworkStore.setState({ backendOnline: true })
  })

  afterEach(() => {
    delete api.defaults.adapter
  })

  it('adds Authorization and X-Store-ID headers', async () => {
    const adapter = vi.fn(async (config: Config) => ok(config))
    api.defaults.adapter = adapter
    useAuthStore.setState({ token: 'jwt-token' })
    useStoreContext.setState({ storeId: 3 })

    await api.get('/stores')

    const config = adapter.mock.calls[0][0] as { headers: Record<string, string> }
    expect(config.headers.Authorization).toBe('Bearer jwt-token')
    expect(config.headers['X-Store-ID']).toBe('3')
  })

  it('does not add X-Store-ID when no store is selected', async () => {
    const adapter = vi.fn(async (config: Config) => ok(config))
    api.defaults.adapter = adapter
    useAuthStore.setState({ token: 'jwt-token' })

    await api.get('/stores')

    const config = adapter.mock.calls[0][0] as { headers: Record<string, string> }
    expect(config.headers['X-Store-ID']).toBeUndefined()
  })

  it('blocks mutations when the backend is offline', async () => {
    const adapter = vi.fn(async (config: Config) => ok(config))
    api.defaults.adapter = adapter
    useAuthStore.setState({ token: 'jwt-token' })
    useNetworkStore.setState({ backendOnline: false })

    await expect(api.post('/wms/receiving', {})).rejects.toThrow('Сервер недоступен. Изменения не отправлены.')
    expect(adapter).not.toHaveBeenCalled()
  })

  it('refreshes an unauthorized request and retries once', async () => {
    let storesCalls = 0
    const adapter = vi.fn(async (config: Config) => {
      if (config.url === '/auth/refresh') return ok(config, refreshedToken)
      storesCalls += 1
      return storesCalls === 1 ? unauthorized(config) : ok(config)
    })
    api.defaults.adapter = adapter
    useAuthStore.setState({ token: 'expired-token', sessionExpired: false })

    const response = await api.get('/stores')

    expect(response.status).toBe(200)
    expect(storesCalls).toBe(2)
    expect(useAuthStore.getState().token).toBe('refreshed-token')
    expect(useAuthStore.getState().userInfo).toEqual(refreshedToken.user_info)
    expect(useAuthStore.getState().sessionExpired).toBe(false)
    const retryConfig = adapter.mock.calls[2][0] as { headers: Record<string, string> }
    expect(retryConfig.headers.Authorization).toBe('Bearer refreshed-token')
  })

  it('expires the session when refresh fails', async () => {
    const adapter = vi.fn(async (config: Config) => unauthorized(config))
    api.defaults.adapter = adapter
    useAuthStore.setState({ token: 'expired-token', sessionExpired: false })

    await expect(api.get('/stores')).rejects.toMatchObject({
      response: { status: 401 },
    })
    expect(useAuthStore.getState().token).toBeNull()
    expect(useAuthStore.getState().sessionExpired).toBe(true)
  })

  it('keeps the session when login fails', async () => {
    const adapter = vi.fn(async (config: Config) => unauthorized(config, 'INVALID_CREDENTIALS'))
    api.defaults.adapter = adapter
    useAuthStore.setState({ token: 'jwt-token', sessionExpired: false })

    await expect(
      api.post('/auth/login', { username: 'storekeeper', password: 'bad' }),
    ).rejects.toBeDefined()
    expect(useAuthStore.getState().token).toBe('jwt-token')
    expect(useAuthStore.getState().sessionExpired).toBe(false)
  })
})



