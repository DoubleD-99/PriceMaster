const SESSION_HINT_KEY = 'pricemaster-session-hint'

export function hasSessionHint(): boolean {
  try {
    return localStorage.getItem(SESSION_HINT_KEY) === '1'
  } catch {
    return false
  }
}

export function markSession(): void {
  try {
    localStorage.setItem(SESSION_HINT_KEY, '1')
  } catch {
    return
  }
}

export function clearSession(): void {
  try {
    localStorage.removeItem(SESSION_HINT_KEY)
  } catch {
    return
  }
}
