import { describe, expect, it } from 'vitest'

import { getLoginErrorMessage } from './errors'

describe('getLoginErrorMessage', () => {
  it('explains invalid credentials', () => {
    const error = {
      isAxiosError: true,
      response: {
        status: 401,
        data: {
          error_code: 'INVALID_CREDENTIALS',
          message: 'Неверный логин или пароль',
          details: {},
        },
      },
    }

    expect(getLoginErrorMessage(error)).toBe('Неверный логин или пароль.')
  })

  it('does not show a raw internal server error', () => {
    const error = {
      isAxiosError: true,
      response: {
        status: 500,
        data: {
          error_code: 'INTERNAL_ERROR',
          message: 'Внутренняя ошибка сервера',
          details: {},
        },
      },
    }

    expect(getLoginErrorMessage(error)).toBe(
      'Сервис входа временно недоступен. Попробуйте позже.',
    )
  })
})
