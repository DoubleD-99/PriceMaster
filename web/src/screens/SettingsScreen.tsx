import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'

import { changePassword, listStores } from '../api/endpoints'
import { getErrorMessage } from '../api/errors'
import { Alert } from '../components/ui/Alert'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { Input } from '../components/ui/Input'
import { useAuthStore } from '../stores/authStore'
import { ROLE_LABELS } from '../utils/permissions'

export function SettingsScreen() {
  const userInfo = useAuthStore((state) => state.userInfo)
  const [store, setStore] = useState<{ id: number; name: string } | null>(null)
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    const storeId = userInfo?.store_id
    if (storeId === null || storeId === undefined) return
    let active = true
    listStores()
      .then((stores) => {
        if (!active) return
        const name = stores.find((item) => item.id === storeId)?.name ?? 'Магазин не найден'
        setStore({ id: storeId, name })
      })
      .catch(() => {
        if (active) setStore({ id: storeId, name: 'Не удалось загрузить магазин' })
      })
    return () => {
      active = false
    }
  }, [userInfo?.store_id])

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setLoading(true)
    setError(null)
    setNotice(null)
    try {
      await changePassword({ current_password: currentPassword, new_password: newPassword })
      setCurrentPassword('')
      setNewPassword('')
      setNotice('Пароль изменён.')
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  if (userInfo === null) return null

  let storeLabel = 'Все магазины'
  if (userInfo.store_id !== null) {
    storeLabel = store?.id === userInfo.store_id ? store.name : 'Загрузка…'
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Настройки</h1>
        </div>
      </div>
      <div className="two-column">
        <Card title="Профиль">
          <p>
            Логин: <strong>{userInfo.username}</strong>
          </p>
          <p>
            Роль: <strong>{ROLE_LABELS[userInfo.role]}</strong>
          </p>
          <p>
            Магазин: <strong>{storeLabel}</strong>
          </p>
        </Card>
        <Card title="Смена пароля">
          <form className="stack" onSubmit={handleSubmit}>
            <Input
              type="password"
              value={currentPassword}
              onChange={(event) => setCurrentPassword(event.target.value)}
              placeholder="Текущий пароль"
              autoComplete="current-password"
              required
            />
            <Input
              type="password"
              value={newPassword}
              onChange={(event) => setNewPassword(event.target.value)}
              placeholder="Новый пароль (не менее 8 символов)"
              autoComplete="new-password"
              minLength={8}
              required
            />
            {error && <Alert type="error">{error}</Alert>}
            {notice && <Alert type="success">{notice}</Alert>}
            <Button type="submit" disabled={loading}>
              {loading ? 'Сохранение…' : 'Изменить пароль'}
            </Button>
          </form>
        </Card>
      </div>
    </>
  )
}
