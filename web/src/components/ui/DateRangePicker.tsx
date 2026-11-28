import { useId, useMemo, useRef, useState } from 'react'

import { formatDate } from '../../utils/format'

interface DateRangePickerProps {
  from: string
  to: string
  onChange: (from: string, to: string) => void
  label?: string
}

const WEEKDAYS = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']

function parseISO(value: string): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value)
  if (match === null) return null
  const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]))
  return Number.isNaN(date.getTime()) ? null : date
}

function toISO(date: Date): string {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function startOfMonth(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), 1)
}

function addMonths(date: Date, offset: number): Date {
  return new Date(date.getFullYear(), date.getMonth() + offset, 1)
}

export function DateRangePicker({ from, to, onChange, label = 'Даты' }: DateRangePickerProps) {
  const menuId = useId()
  const rootRef = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  const [viewMonth, setViewMonth] = useState(() => startOfMonth(parseISO(from) ?? new Date()))
  const [draftFrom, setDraftFrom] = useState(from)
  const [draftTo, setDraftTo] = useState(to)
  const [choosingFrom, setChoosingFrom] = useState(true)
  const [lastSynced, setLastSynced] = useState(`${from}|${to}`)

  const syncKey = `${from}|${to}`
  if (syncKey !== lastSynced && !open) {
    setLastSynced(syncKey)
    setDraftFrom(from)
    setDraftTo(to)
    const start = parseISO(from)
    if (start !== null) setViewMonth(startOfMonth(start))
  }

  const days = useMemo(() => {
    const year = viewMonth.getFullYear()
    const month = viewMonth.getMonth()
    const leading = (new Date(year, month, 1).getDay() + 6) % 7
    const total = new Date(year, month + 1, 0).getDate()
    const cells: (Date | null)[] = []
    for (let index = 0; index < leading; index += 1) cells.push(null)
    for (let day = 1; day <= total; day += 1) cells.push(new Date(year, month, day))
    while (cells.length % 7 !== 0) cells.push(null)
    return cells
  }, [viewMonth])

  const monthLabel = new Intl.DateTimeFormat('ru-RU', { month: 'long', year: 'numeric' }).format(viewMonth)

  function toggle() {
    if (open) {
      setOpen(false)
      return
    }
    setDraftFrom(from)
    setDraftTo(to)
    setChoosingFrom(true)
    setLastSynced(syncKey)
    const start = parseISO(from)
    setViewMonth(startOfMonth(start ?? new Date()))
    setOpen(true)
  }

  function chooseDay(day: Date) {
    const iso = toISO(day)
    if (choosingFrom || draftFrom === '' || draftTo !== '' || iso < draftFrom) {
      setDraftFrom(iso)
      setDraftTo('')
      setChoosingFrom(false)
      return
    }
    setDraftTo(iso)
    setChoosingFrom(true)
    onChange(draftFrom, iso)
    setOpen(false)
  }

  function dayClass(iso: string) {
    const classes = ['date-picker__day']
    if (iso === draftFrom || iso === draftTo) classes.push('is-selected')
    else if (draftFrom !== '' && draftTo !== '' && iso > draftFrom && iso < draftTo) classes.push('is-range')
    return classes.join(' ')
  }

  return (
    <div ref={rootRef} className="date-picker">
      <button
        type="button"
        className="date-picker__trigger"
        aria-label={label}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        onClick={toggle}
      >
        <span className="date-picker__value">
          {from !== '' && to !== '' ? `${formatDate(from)} — ${formatDate(to)}` : 'Выберите даты'}
        </span>
        <svg
          width="16"
          height="16"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <rect x="3" y="5" width="18" height="16" rx="2" />
          <path d="M8 3v4M16 3v4M3 10h18" />
        </svg>
      </button>
      {open && (
        <div id={menuId} className="date-picker__menu" role="dialog" aria-label={label}>
          <div className="date-picker__header">
            <button
              type="button"
              className="date-picker__nav"
              aria-label="Предыдущий месяц"
              onClick={() => setViewMonth((month) => addMonths(month, -1))}
            >
              ‹
            </button>
            <strong>{monthLabel}</strong>
            <button
              type="button"
              className="date-picker__nav"
              aria-label="Следующий месяц"
              onClick={() => setViewMonth((month) => addMonths(month, 1))}
            >
              ›
            </button>
          </div>
          <div className="date-picker__weekdays" aria-hidden="true">
            {WEEKDAYS.map((weekday) => (
              <span key={weekday}>{weekday}</span>
            ))}
          </div>
          <div className="date-picker__days">
            {days.map((day, index) =>
              day === null ? (
                <span key={`blank-${index}`} />
              ) : (
                <button
                  key={toISO(day)}
                  type="button"
                  className={dayClass(toISO(day))}
                  aria-pressed={toISO(day) === draftFrom || toISO(day) === draftTo}
                  onClick={() => chooseDay(day)}
                >
                  {day.getDate()}
                </button>
              ),
            )}
          </div>
          <p className="date-picker__hint">
            {choosingFrom ? 'Выберите дату начала' : `Выберите дату окончания от ${formatDate(draftFrom)}`}
          </p>
        </div>
      )}
    </div>
  )
}
