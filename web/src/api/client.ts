import axios from 'axios'
import type { InternalAxiosRequestConfig } from 'axios'

import { useAuthStore } from '../stores/authStore'
import { useNetworkStore } from '../stores/networkStore'
import { resolveStoreIdForSession, useStoreContext } from '../stores/storeContext'
import type { ApiError, TokenResponse } from '../types/api'

// baseURL пустой - запросы идут на тот же origin, который в dev проксирует
// Vite, а в проде - nginx (single-origin, без CORS, D-11).
function resolveApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL?.trim()
  if (configured !== undefined && configured !== '') return configured.replace(/\/$/, '')
  // Capacitor загружает собранную статику из локального origin; без явного
  // VITE_API_BASE_URL используем боевой API, как и при remote-конфигурации.
  if (window.location.protocol === 'capacitor:' || window.location.protocol === 'file:') {
    return 'https://pm-demo.mooo.com'
  }
  return ''
}

export const api = axios.create({
  baseURL: resolveApiBaseUrl(),
})

export const API_ORIGIN = api.defaults.baseURL === '' ? window.location.origin : api.defaults.baseURL

const PUBLIC_URLS = ['/auth/login', '/auth/refresh', '/auth/logout', '/health']

function isPublicUrl(url: string): boolean {
  return PUBLIC_URLS.some((path) => url.startsWith(path))
}

let refreshInFlight: Promise<string | null> | null = null

function refreshAccessToken(): Promise<string | null> {
  if (refreshInFlight === null) {
    refreshInFlight = api
      .post<TokenResponse>('/auth/refresh', {}, { withCredentials: true })
      .then(({ data }) => {
        useAuthStore.getState().login(data.token, data.user_info)
        useStoreContext.getState().setStoreId(resolveStoreIdForSession(data.user_info))
        return data.token
      })
      .catch(() => null)
      .finally(() => {
        refreshInFlight = null
      })
  }
  return refreshInFlight
}

api.interceptors.request.use(async (config) => {
  const url = config.url ?? ''
  const method = config.method?.toLowerCase() ?? 'get'
  const isMutation = ['post', 'put', 'patch', 'delete'].includes(method)
  if (
    isMutation &&
    !isPublicUrl(url) &&
    (!navigator.onLine || useNetworkStore.getState().backendOnline === false)
  ) {
    return Promise.reject(new Error('Сервер недоступен. Изменения не отправлены.'))
  }

  let token = useAuthStore.getState().token
  if (token === null && !isPublicUrl(url)) {
    token = await refreshAccessToken()
  }
  if (token !== null) {
    config.headers.Authorization = `Bearer ${token}`
  }

  const storeId = useStoreContext.getState().storeId
  if (storeId !== null) {
    config.headers['X-Store-ID'] = String(storeId)
  }
  return config
})

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const data = error.response?.data as ApiError | undefined
    const config = error.config as (InternalAxiosRequestConfig & { _retry?: boolean }) | undefined
    const url = config?.url ?? ''
    if (
      error.response?.status === 401 &&
      data?.error_code === 'UNAUTHORIZED' &&
      !isPublicUrl(url) &&
      config !== undefined &&
      config._retry !== true
    ) {
      config._retry = true
      const token = await refreshAccessToken()
      if (token !== null) {
        config.headers.Authorization = `Bearer ${token}`
        return api.request(config)
      }
      useAuthStore.getState().expireSession()
    }
    return Promise.reject(error)
  },
)

