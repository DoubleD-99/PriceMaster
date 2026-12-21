import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'

import { createUser, deleteUser, listStores, listUsers, updateUser } from '../api/endpoints'
import { getErrorMessage } from '../api/errors'
import { Alert } from '../components/ui/Alert'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { ConfirmDialog } from '../components/ui/ConfirmDialog'
import { Input } from '../components/ui/Input'
import { Select } from '../components/ui/Select'
import type { Role, Store, UserRecord } from '../types/api'
import { ROLE_LABELS } from '../utils/permissions'

const ROLE_OPTIONS = (Object.keys(ROLE_LABELS) as Role[]).map((role) => ({
  value: role,
  label: ROLE_LABELS[role],
}))

const ALL_STORES_OPTIONS = [{ value: 'all', label: 'Все магазины' }]

const STATUS_OPTIONS = [
  { value: 'active', label: 'Активен' },
  { value: 'blocked', label: 'Заблокирован' },
]

type FormState = {
  username: string
  password: string
  role: Role
  store_id: string
}

const INITIAL_FORM: FormState = {
  username: '',
  password: '',
  role: 'storekeeper',
  store_id: '',
}

function normalizeStoreId(role: Role, storeId: string): number | null {
  if (role === 'network_admin') return null
  const value = Number(storeId)
  return Number.isInteger(value) ? value : null
}

export function UsersScreen() {
  const navigate = useNavigate()
  const [users, setUsers] = useState<UserRecord[]>([])
  const [stores, setStores] = useState<Store[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<number | 'create' | null>(null)
  const [form, setForm] = useState<FormState>(INITIAL_FORM)
  const [deletingUser, setDeletingUser] = useState<UserRecord | null>(null)

  const closeDelete = useCallback(() => setDeletingUser(null), [])

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [nextUsers, nextStores] = await Promise.all([listUsers(), listStores()])
      setUsers(Array.isArray(nextUsers) ? nextUsers : [])
      setStores(Array.isArray(nextStores) ? nextStores : [])
      const safeStores = Array.isArray(nextStores) ? nextStores : []
      setForm((current) => {
        if (current.store_id || safeStores.length === 0) return current
        return { ...current, store_id: String(safeStores[0].id) }
      })
    } catch (err) {
      const message = getErrorMessage(err)
      if (message.includes('(401)')) {
        navigate('/login', { replace: true })
        return
      }
      setError(message)
    } finally {
      setLoading(false)
    }
  }, [navigate])

  useEffect(() => {
    queueMicrotask(() => {
      void load()
    })
  }, [load])

  const safeUsers = Array.isArray(users) ? users : []
  const safeStores = Array.isArray(stores) ? stores : []
  const storeOptions = safeStores.map((store) => ({ value: String(store.id), label: store.name }))

  async function handleCreate(event: FormEvent) {
    event.preventDefault()
    const storeId = normalizeStoreId(form.role, form.store_id)
    if (form.role !== 'network_admin' && storeId === null) {
      setError('Для роли магазина нужно выбрать магазин.')
      return
    }
    setBusyId('create')
    setError(null)
    try {
      const created = await createUser({
        username: form.username.trim(),
        password: form.password,
        role: form.role,
        store_id: storeId,
      })
      setUsers((current) => [...current, created])
      setForm((current) => ({ ...INITIAL_FORM, store_id: current.store_id }))
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  async function mutateRow(userId: number, body: Parameters<typeof updateUser>[1]) {
    setBusyId(userId)
    setError(null)
    try {
      const updated = await updateUser(userId, body)
      setUsers((current) => current.map((row) => (row.id === userId ? updated : row)))
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  async function handleDelete(user: UserRecord) {
    setBusyId(user.id)
    setError(null)
    try {
      await deleteUser(user.id)
      setUsers((current) => current.filter((row) => row.id !== user.id))
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Пользователи</h1>
        </div>
      </div>

      <div className="stack users-screen">
        <Card title="Новый пользователь">
          <form className="stack users-create-form" onSubmit={handleCreate}>
            <div className="form-grid">
              <label className="field">
                <span className="field__label">Логин</span>
                <Input
                  value={form.username}
                  onChange={(event) => setForm((current) => ({ ...current, username: event.target.value }))}
                  required
                />
              </label>
              <label className="field">
                <span className="field__label">Пароль</span>
                <Input
                  type="password"
                  value={form.password}
                  onChange={(event) => setForm((current) => ({ ...current, password: event.target.value }))}
                  minLength={8}
                  required
                />
              </label>
              <label className="field">
                <span className="field__label">Роль</span>
                <Select
                  fullWidth
                  label="Роль"
                  value={form.role}
                  options={ROLE_OPTIONS}
                  menuMinWidth={0}
                  onChange={(value) => setForm((current) => ({ ...current, role: value as Role }))}
                />
              </label>
              <label className="field">
                <span className="field__label">Магазин</span>
                <Select
                  fullWidth
                  label="Магазин"
                  value={form.role === 'network_admin' ? 'all' : form.store_id}
                  options={form.role === 'network_admin' ? ALL_STORES_OPTIONS : storeOptions}
                  disabled={form.role === 'network_admin'}
                  menuMinWidth={0}
                  onChange={(value) => setForm((current) => ({ ...current, store_id: value }))}
                  placeholder="Выберите магазин"
                />
              </label>
            </div>
            {error && <Alert type="error">{error}</Alert>}
            <Button type="submit" disabled={busyId === 'create'}>
              {busyId === 'create' ? 'Создание…' : 'Создать пользователя'}
            </Button>
          </form>
        </Card>

        <Card title="Учётные записи">
          {loading ? (
            <p className="muted">Загрузка…</p>
          ) : (
            <div className="table-wrap">
              <table className="table" style={{ minWidth: 200 }}>
                <thead>
                  <tr>
                    <th className="users-login-col">Логин</th>
                    <th className="users-role-col">Роль</th>
                    <th className="users-store-col">Магазин</th>
                    <th className="users-status-col">Статус</th>
                    <th className="users-actions-col">Действия</th>
                  </tr>
                </thead>
                <tbody>
                  {safeUsers.map((user) => {
                    const busy = busyId === user.id
                    return (
                      <tr key={user.id}>
                        <td className="users-login-col" data-label="Логин">
                          <span className="users-login-text">{user.username}</span>
                        </td>
                        <td className="users-role-col" data-label="Роль">
                          <Select
                            fullWidth
                            label={`Роль ${user.username}`}
                            value={user.role}
                            options={ROLE_OPTIONS}
                            menuMinWidth={0}
                            onChange={(value) => {
                              const role = value as Role
                                const storeId =
                                  role === 'network_admin' ? null : user.store_id ?? safeStores[0]?.id ?? null
                              void mutateRow(user.id, { role, store_id: storeId })
                            }}
                          />
                        </td>
                        <td className="users-store-col" data-label="Магазин">
                          <Select
                            fullWidth
                            label={`Магазин ${user.username}`}
                            value={user.role === 'network_admin' ? 'all' : user.store_id ? String(user.store_id) : ''}
                            options={user.role === 'network_admin' ? ALL_STORES_OPTIONS : storeOptions}
                            disabled={user.role === 'network_admin'}
                            menuMinWidth={0}
                            onChange={(value) =>
                              void mutateRow(user.id, { store_id: Number(value) })
                            }
                            placeholder="Магазин"
                          />
                        </td>
                        <td className="users-status-col" data-label="Статус">
                          <Select
                            fullWidth
                            label={`Статус ${user.username}`}
                            value={user.is_active ? 'active' : 'blocked'}
                            options={STATUS_OPTIONS}
                            disabled
                            onChange={() => {}}
                          />
                        </td>
                        <td data-label="Действия">
                          <div className="row decision-actions">
                            <Button
                              className="users-action-btn"
                              variant={user.is_active ? 'danger' : 'success'}
                              disabled={
                                busy ||
                                (user.is_active && user.role === 'network_admin')
                              }
                              onClick={() =>
                                void mutateRow(user.id, { is_active: !user.is_active })
                              }
                            >
                              {user.is_active ? 'Блокировать' : 'Активировать'}
                            </Button>
                            <Button
                              className="users-action-btn"
                              variant="ghost"
                              disabled={busy}
                              onClick={() => setDeletingUser(user)}
                            >
                              Удалить
                            </Button>
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>
      {deletingUser !== null && (
        <ConfirmDialog
          title="Удалить пользователя?"
          message={`Пользователь ${deletingUser.username} будет удалён. Это действие нельзя отменить.`}
          confirmLabel="Удалить"
          cancelLabel="Отмена"
          onCancel={closeDelete}
          onConfirm={() => {
            const user = deletingUser
            closeDelete()
            void handleDelete(user)
          }}
        />
      )}
    </>
  )
}
