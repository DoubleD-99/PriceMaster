import { Outlet, NavLink, useNavigate } from 'react-router-dom'

import { logoutSession } from '../api/endpoints'
import { StoreSelect } from './StoreSelect'
import { useNetworkStatus } from '../hooks/useNetworkStatus'
import { useAuthStore } from '../stores/authStore'
import { useStoreContext } from '../stores/storeContext'
import { ROLE_LABELS, canManageUsers, canSelectStore, canViewAnalyticsScreen } from '../utils/permissions'

export function Layout() {
  const navigate = useNavigate()
  const logout = useAuthStore((state) => state.logout)
  const userInfo = useAuthStore((state) => state.userInfo)
  const storeId = useStoreContext((state) => state.storeId)
  const { online } = useNetworkStatus()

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
      {!online && (
        <div className="offline-banner" role="status">
          Нет связи с сервером. Данные могут быть устаревшими; приёмка, списание и решение по
          рекомендациям недоступны.
        </div>
      )}
      <header className="topbar">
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
          {storeId !== null && (
            <NavLink to="/settings" className={({ isActive }) => (isActive ? 'nav-link active' : 'nav-link')}>
              Настройки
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
            <span className="muted topbar__user">
              {userInfo.username} · {ROLE_LABELS[userInfo.role]}
            </span>
          )}
          {canSelectStore(userInfo?.role) && <StoreSelect />}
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
