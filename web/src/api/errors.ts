import { isAxiosError } from 'axios'

import type { ApiError } from '../types/api'

export function getErrorMessage(error: unknown): string {
  if (isAxiosError<ApiError>(error)) {
    const data = error.response?.data
    if (data !== undefined && typeof data.message === 'string' && data.message.length > 0) {
      return data.message
    }
    if (error.response?.status === 401) {
      return 'Сессия истекла. Войдите снова.'
    }
    if (error.response === undefined) {
      return ''
    }
    return 'Ошибка сервера. Попробуйте позже.'
  }
  if (error instanceof Error) {
    if (error.message === '' || (error.message.startsWith('Нет связи с сервером') || error.message.startsWith('Сервер недоступен. Изменения не отправлены'))) return ''
    return error.message
  }
  return 'Неизвестная ошибка'
}

export function getErrorCode(error: unknown): string | null {
  if (!isAxiosError<ApiError>(error)) return null
  return error.response?.data?.error_code ?? null
}

export function getLoginErrorMessage(error: unknown): string {
  const code = getErrorCode(error)
  if (code === 'RATE_LIMITED') {
    return 'Слишком много попыток входа. Попробуйте позже.'
  }
  if (code === 'INVALID_CREDENTIALS') {
    return 'Неверный логин или пароль.'
  }
  if (isAxiosError(error)) {
    const status = error.response?.status
    if (status === 401) {
      return 'Неверный логин или пароль.'
    }
    if (status === undefined) {
      return ''
    }
    if (status >= 500) {
      return 'Сервис входа временно недоступен. Попробуйте позже.'
    }
  }
  return getErrorMessage(error)
}

