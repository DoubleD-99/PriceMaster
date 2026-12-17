import { Component, lazy, Suspense, useEffect, useState } from 'react'
import type { ErrorInfo, ReactNode } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'

import { refreshSession } from './api/endpoints'
import { Layout } from './components/Layout'
import { Spinner } from './components/ui/Spinner'
import { AuthScreen } from './screens/AuthScreen'
import { useAuthStore } from './stores/authStore'
import { hasSessionHint } from './stores/sessionHint'
import { resolveStoreIdForSession, useStoreContext } from './stores/storeContext'
import { canManageUsers, canSelectStore, canViewAnalyticsScreen } from './utils/permissions'

function RequireAuth({ children }: { children: ReactNode }) {
  const token = useAuthStore((state) => state.token)
  const userInfo = useAuthStore((state) => state.userInfo)
  const sessionExpired = useAuthStore((state) => state.sessionExpired)
  if (sessionExpired || token === null || userInfo === null) {
    return <Navigate to="/login" replace />
  }
  return <>{children}</>
}

function RequireStore({ children }: { children: ReactNode }) {
  const storeId = useStoreContext((state) => state.storeId)
  return storeId === null ? <Navigate to="/select-store" replace /> : <>{children}</>
}

function RequireAnalytics({ children }: { children: ReactNode }) {
  const role = useAuthStore((state) => state.userInfo?.role)
  return canViewAnalyticsScreen(role) ? <>{children}</> : <Navigate to="/dashboard" replace />
}

function RequireStoreSelect({ children }: { children: ReactNode }) {
  const role = useAuthStore((state) => state.userInfo?.role)
  return canSelectStore(role) ? <>{children}</> : <Navigate to="/" replace />
}

function RequireUsers({ children }: { children: ReactNode }) {
  const role = useAuthStore((state) => state.userInfo?.role)
  return canManageUsers(role) ? <>{children}</> : <Navigate to="/dashboard" replace />
}

class RouteErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state: { error: Error | null } = { error: null }

  static getDerivedStateFromError(error: Error) {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('Route render failed', error, info)
  }

  render() {
    if (this.state.error) {
      return (
        <div className="screen screen--center">
          <div className="card route-error-card">
            <h2>Ошибка экрана</h2>
            <p className="muted">{this.state.error.message}</p>
            <button type="button" className="btn btn--ghost" onClick={() => window.location.reload()}>
              Обновить страницу
            </button>
          </div>
        </div>
      )
    }
    return this.props.children
  }
}

const AnalyticsScreen = lazy(() =>
  import('./screens/AnalyticsScreen').then((module) => ({ default: module.AnalyticsScreen })),
)
const DashboardHome = lazy(() =>
  import('./screens/DashboardHome').then((module) => ({ default: module.DashboardHome })),
)
const InventoryScreen = lazy(() =>
  import('./screens/InventoryScreen').then((module) => ({ default: module.InventoryScreen })),
)
const ProductCardScreen = lazy(() =>
  import('./screens/ProductCardScreen').then((module) => ({ default: module.ProductCardScreen })),
)
const RecommendationsScreen = lazy(() =>
  import('./screens/RecommendationsScreen').then((module) => ({
    default: module.RecommendationsScreen,
  })),
)
const ScannerScreen = lazy(() =>
  import('./screens/ScannerScreen').then((module) => ({ default: module.ScannerScreen })),
)
const SettingsScreen = lazy(() =>
  import('./screens/SettingsScreen').then((module) => ({ default: module.SettingsScreen })),
)
const UsersScreen = lazy(() =>
  import('./screens/UsersScreen').then((module) => ({ default: module.UsersScreen })),
)
const StoreSelector = lazy(() =>
  import('./screens/StoreSelector').then((module) => ({ default: module.StoreSelector })),
)

export default function App() {
  const [authChecked, setAuthChecked] = useState(false)
  const login = useAuthStore((state) => state.login)
  const setStoreId = useStoreContext((state) => state.setStoreId)

  useEffect(() => {
    let cancelled = false
    const hasToken = useAuthStore.getState().token !== null
    if (!hasSessionHint() && !hasToken) {
      queueMicrotask(() => {
        if (!cancelled) setAuthChecked(true)
      })
      return () => {
        cancelled = true
      }
    }
    refreshSession()
      .then((result) => {
        if (!cancelled) {
          login(result.token, result.user_info)
          setStoreId(resolveStoreIdForSession(result.user_info))
        }
      })
      .catch((err) => {
        if (cancelled) return
        const status = (err as { response?: { status?: number } })?.response?.status
        const hasLocalSession = useAuthStore.getState().token !== null
        // Если сервер/контейнер недоступен, сохраняем локальную сессию,
        // чтобы PWA-оболочка оставалась доступной офлайн.
        if (status === 401 || !hasLocalSession) {
          useAuthStore.getState().expireSession()
        }
      })
      .finally(() => {
        if (!cancelled) setAuthChecked(true)
      })
    return () => {
      cancelled = true
    }
  }, [login, setStoreId])

  if (!authChecked) return <Spinner label="Проверка сессии…" />

  return (
    <BrowserRouter>
      <Suspense fallback={<Spinner label="Загрузка экрана…" />}>
        <RouteErrorBoundary>
        <Routes>
          <Route path="/login" element={<AuthScreen />} />
          <Route
            path="/select-store"
            element={
              <RequireAuth>
                <RequireStoreSelect>
                  <StoreSelector />
                </RequireStoreSelect>
              </RequireAuth>
            }
          />
          <Route
            path="/"
            element={
              <RequireAuth>
                <Layout />
              </RequireAuth>
            }
          >
            <Route index element={<Navigate to="dashboard" replace />} />
            <Route
              path="dashboard"
              element={
                <RequireStore>
                  <DashboardHome />
                </RequireStore>
              }
            />
            <Route
              path="inventory"
              element={
                <RequireStore>
                  <InventoryScreen />
                </RequireStore>
              }
            />
            <Route
              path="products/:productId"
              element={
                <RequireStore>
                  <ProductCardScreen />
                </RequireStore>
              }
            />
            <Route
              path="analytics"
              element={
                <RequireStore>
                  <RequireAnalytics>
                    <AnalyticsScreen />
                  </RequireAnalytics>
                </RequireStore>
              }
            />
            <Route
              path="recommendations"
              element={
                <RequireStore>
                  <RecommendationsScreen />
                </RequireStore>
              }
            />
            <Route
              path="scanner"
              element={
                <RequireStore>
                  <ScannerScreen />
                </RequireStore>
              }
            />
            <Route
              path="users"
              element={
                <RequireUsers>
                  <UsersScreen />
                </RequireUsers>
              }
            />
            <Route
              path="settings"
              element={
                <RequireStore>
                  <SettingsScreen />
                </RequireStore>
              }
            />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </RouteErrorBoundary>
      </Suspense>
    </BrowserRouter>
  )
}
