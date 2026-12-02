import type { Role } from '../types/api'

export const ROLE_LABELS: Record<Role, string> = {
  storekeeper: 'Кладовщик',
  store_admin: 'Администратор магазина',
  network_admin: 'Администратор сети',
}

export function canAnalyze(role: Role | undefined): boolean {
  return role === 'store_admin' || role === 'network_admin'
}

export function canDecide(role: Role | undefined): boolean {
  return canAnalyze(role)
}

export function canViewAnalyticsScreen(role: Role | undefined): boolean {
  return canAnalyze(role)
}

export function canManageScope(role: Role | undefined): boolean {
  return role === 'network_admin'
}

export function canSelectStore(role: Role | undefined): boolean {
  return role === 'network_admin'
}

export function canManageUsers(role: Role | undefined): boolean {
  return role === 'network_admin'
}
