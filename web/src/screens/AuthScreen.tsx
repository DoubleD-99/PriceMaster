import { useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'

import { getLoginErrorMessage } from '../api/errors'
import { login as loginRequest } from '../api/endpoints'
import { Alert } from '../components/ui/Alert'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { Input } from '../components/ui/Input'
import { useAuthStore } from '../stores/authStore'
import { resolveStoreIdForSession, useStoreContext } from '../stores/storeContext'
import { canSelectStore } from '../utils/permissions'

export function AuthScreen() {
  const navigate = useNavigate()
  const login = useAuthStore((state) => state.login)
  const setStoreId = useStoreContext((state) => state.setStoreId)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setLoading(true)
    setError(null)
    try {
      const result = await loginRequest(username, password)
      const storeId = resolveStoreIdForSession(result.user_info)
      login(result.token, result.user_info)
      if (canSelectStore(result.user_info.role)) {
        setStoreId(null)
        navigate('/select-store')
      } else {
        setStoreId(storeId)
        navigate('/dashboard')
      }
    } catch (err) {
      setError(getLoginErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <main className="screen screen--center">
      <Card title="PriceMaster">
        <p className="muted">Войдите по логину и паролю</p>
        <form className="stack" onSubmit={handleSubmit}>
          <Input
            type="text"
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            placeholder="Логин"
            autoComplete="username"
            required
          />
          <Input
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            placeholder="Пароль"
            autoComplete="current-password"
            required
          />
          {error && <Alert type="error">{error}</Alert>}
          <Button type="submit" disabled={loading}>
            {loading ? 'Вход…' : 'Войти'}
          </Button>
        </form>
      </Card>
    </main>
  )
}
