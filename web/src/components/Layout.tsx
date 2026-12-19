import { useCallback, useEffect, useRef, useState } from 'react'
import { Outlet, NavLink, useNavigate } from 'react-router-dom'

import { logoutSession } from '../api/endpoints'
import { StoreSelect } from './StoreSelect'
import { useNetworkStatus } from '../hooks/useNetworkStatus'
import { usePullToRefresh } from '../hooks/usePullToRefresh'
import { useAuthStore } from '../stores/authStore'
import { useStoreContext } from '../stores/storeContext'
import { ROLE_LABELS, canManageUsers, canSelectStore, canViewAnalyticsScreen } from '../utils/permissions'

export function Layout() {
  const navigate = useNavigate()
  const logout = useAuthStore((state) => state.logout)
  const userInfo = useAuthStore((state) => state.userInfo)
  const showUserOnMobile = userInfo?.role === 'storekeeper' || userInfo?.role === 'store_admin'
  const storeId = useStoreContext((state) => state.storeId)
  const { online } = useNetworkStatus()
  const headerRef = useRef<HTMLElement | null>(null)
  const [stacked, setStacked] = useState(false)
  const handleRefresh = useCallback(() => window.location.reload(), [])
  const { pullDistance, refreshing } = usePullToRefresh({ onRefresh: handleRefresh })

  // Правый блок переносится на вторую строку — растягиваем навигацию
  // на всю ширину и прижимаем правый блок вправо (класс topbar--stacked).
  useEffect(() => {
    const header = headerRef.current
    if (!header) return
    const update = () => {
      const nav = header.querySelector('.nav')
      const right = header.querySelector('.topbar__right')
      if (!nav || !right) return
      const isStacked = right.getBoundingClientRect().top > nav.getBoundingClientRect().top + 1
      setStacked((prev) => (prev === isStacked ? prev : isStacked))
    }
    const observer = new ResizeObserver(update)
    observer.observe(header)
    update()
    return () => observer.disconnect()
  }, [userInfo?.role, storeId])

  async function handleLogout() {
    try {
      await logoutSession()
    } finally {
      logout()
      navigate('/login')
    }
  }

  return (
    <div className="app">
      {(pullDistance > 0 || refreshing) && (
        <div className="pull-to-refresh" role="status" aria-live="polite">
          <span className="pull-to-refresh__indicator" aria-hidden="true" />
          {refreshing ? 'Обновление...' : pullDistance >= 72 ? 'Отпустите для обновления' : 'Потяните вниз для обновления'}
        </div>
      )}
      {!online && (
        <div className="offline-banner" role="status">
          Данные могут быть устаревшими; приёмка, списание и решение по рекомендациям временно недоступны.
        </div>
      )}
      <header ref={headerRef} className={`topbar${stacked ? ' topbar--stacked' : ''}`}>
        <nav className="nav">
          {storeId !== null && (
            <>
              <NavLink to="/dashboard" className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}>
                Дашборд
              </NavLink>
              <NavLink to="/recommendations" className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}>
                Рекомендации
              </NavLink>
              <NavLink to="/inventory" className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}>
                Склад
              </NavLink>
              {canViewAnalyticsScreen(userInfo?.role) && (
                <NavLink to="/analytics" className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}>
                  Аналитика
                </NavLink>
              )}
              <NavLink to="/scanner" className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}>
                Сканер ШК
              </NavLink>
            </>
          )}
          {canManageUsers(userInfo?.role) && (
            <NavLink to="/users" className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}>
              Пользователи
            </NavLink>
          )}
          {canSelectStore(userInfo?.role) && storeId === null && (
            <NavLink to="/select-store" className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}>
              Выбор магазина
            </NavLink>
          )}
        </nav>
        <div className="topbar__right">
          {userInfo && (
            <span
              className={`muted topbar__user${showUserOnMobile ? ' topbar__user--mobile' : ''}`}
            >
              {userInfo.username} · {ROLE_LABELS[userInfo.role]}
            </span>
          )}
          {canSelectStore(userInfo?.role) && <StoreSelect />}
          {storeId !== null && (
            <NavLink to="/settings" className="btn btn--ghost">
              Настройки
            </NavLink>
          )}
          <button type="button" className="btn btn--ghost btn--logout" onClick={handleLogout}>
            Выйти
          </button>
        </div>
      </header>
      <main className="screen">
        <Outlet key={storeId ?? 'none'} />
      </main>
    </div>
  )
}

