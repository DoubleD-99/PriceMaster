import { useCallback, useEffect, useRef, useState } from 'react'
import type { CSSProperties, KeyboardEvent as ReactKeyboardEvent } from 'react'
import { createPortal } from 'react-dom'

export interface SelectOption {
  value: string
  label: string
  helper?: string
}

interface SelectProps {
  value: string
  options: readonly SelectOption[]
  onChange?: (value: string) => void
  label: string
  placeholder?: string
  emptyMessage?: string
  fullWidth?: boolean
  disabled?: boolean
  menuMinWidth?: number
}

interface MenuPosition {
  top: number
  left: number
  width: number
  maxHeight: number
}

export function Select({
  value,
  options,
  onChange,
  label,
  placeholder = 'Не выбран',
  emptyMessage = 'Значений нет',
  fullWidth = false,
  disabled = false,
  menuMinWidth,
}: SelectProps) {
  const [open, setOpen] = useState(false)
  const [activeIndex, setActiveIndex] = useState(0)
  const [menuPosition, setMenuPosition] = useState<MenuPosition | null>(null)
  const rootRef = useRef<HTMLDivElement>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const menuRef = useRef<HTMLDivElement>(null)
  const selectedIndex = options.findIndex((option) => option.value === value)
  const valueLabel = selectedIndex >= 0 ? options[selectedIndex].label : placeholder

  const updatePosition = useCallback(() => {
    const rect = triggerRef.current?.getBoundingClientRect()
    if (rect === undefined) return
    const minWidth = menuMinWidth ?? 180
    const width = Math.min(Math.max(rect.width, minWidth), window.innerWidth - 24)
    const left = Math.max(12, Math.min(rect.left, window.innerWidth - width - 12))
    const spaceBelow = window.innerHeight - rect.bottom - 16
    const spaceAbove = rect.top - 16
    const optionCount = Math.max(options.length, 1)
    const desiredHeight = Math.min(320, optionCount * 48 + 16)
    const minUsable = Math.min(desiredHeight, 140)
    const openAbove = spaceBelow < minUsable && spaceAbove > spaceBelow
    const availableHeight = openAbove ? spaceAbove : spaceBelow
    const maxHeight = Math.min(desiredHeight, Math.max(availableHeight, 120))
    const top = openAbove ? Math.max(12, rect.top - maxHeight - 8) : rect.bottom + 8
    setMenuPosition({ top, left, width, maxHeight })
  }, [menuMinWidth, options.length])

  useEffect(() => {
    if (!open) return
    function handlePointerDown(event: MouseEvent) {
      const target = event.target as Node
      if (!rootRef.current?.contains(target) && !menuRef.current?.contains(target)) {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', handlePointerDown)
    return () => document.removeEventListener('mousedown', handlePointerDown)
  }, [open])

  useEffect(() => {
    if (!open) return
    function handleResize() {
      updatePosition()
    }
    function handleScroll(event: Event) {
      if (menuRef.current?.contains(event.target as Node)) return
      setOpen(false)
    }
    window.addEventListener('resize', handleResize)
    window.addEventListener('scroll', handleScroll, true)
    return () => {
      window.removeEventListener('resize', handleResize)
      window.removeEventListener('scroll', handleScroll, true)
    }
  }, [open, updatePosition])

  function openMenu() {
    if (disabled) return
    setActiveIndex(selectedIndex >= 0 ? selectedIndex : 0)
    updatePosition()
    setOpen(true)
  }

  function toggleMenu() {
    if (open) setOpen(false)
    else openMenu()
  }

  function choose(index: number) {
    const option = options[index]
    if (!option) return
    onChange?.(option.value)
    setOpen(false)
    triggerRef.current?.focus()
  }

  function handleKeyDown(event: ReactKeyboardEvent<HTMLButtonElement>) {
    if (disabled) return
    if (!open) {
      if (event.key === 'ArrowDown' || event.key === 'Enter' || event.key === ' ') {
        event.preventDefault()
        openMenu()
      }
      return
    }

    if (event.key === 'Escape') {
      event.preventDefault()
      setOpen(false)
      triggerRef.current?.focus()
    } else if (event.key === 'ArrowDown') {
      event.preventDefault()
      setActiveIndex((index) => Math.min(index + 1, options.length - 1))
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      setActiveIndex((index) => Math.max(index - 1, 0))
    } else if (event.key === 'Home') {
      event.preventDefault()
      setActiveIndex(0)
    } else if (event.key === 'End') {
      event.preventDefault()
      setActiveIndex(Math.max(options.length - 1, 0))
    } else if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      choose(activeIndex)
    } else if (event.key === 'Tab') {
      setOpen(false)
    }
  }

  const rootClassName = `store-select${fullWidth ? ' store-select--field' : ''}${
    disabled ? ' store-select--static' : ''
  }`
  const menuStyle: CSSProperties | undefined = menuPosition
    ? {
        top: menuPosition.top,
        left: menuPosition.left,
        width: menuPosition.width,
        maxHeight: menuPosition.maxHeight,
      }
    : undefined

  return (
    <div ref={rootRef} className={rootClassName}>
      <button
        ref={triggerRef}
        type="button"
        className="store-select__trigger"
        aria-label={label}
        aria-haspopup={disabled ? undefined : 'listbox'}
        aria-expanded={disabled ? undefined : open}
        aria-disabled={disabled}
        disabled={disabled}
        onClick={toggleMenu}
        onKeyDown={handleKeyDown}
      >
        <span className="store-select__meta">
          <span className="store-select__values">
            <span className="store-select__value">{valueLabel}</span>
            {options.map((option) => (
              <span key={option.value} className="store-select__ghost" aria-hidden="true">
                <span>{option.label}</span>
                {option.helper && <span className="store-select__option-code">{option.helper}</span>}
              </span>
            ))}
          </span>
        </span>
        {!disabled && (
          <svg
            className="store-select__chevron"
            width="14"
            height="14"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="m6 9 6 6 6-6" />
          </svg>
        )}
      </button>

      {open &&
        !disabled &&
        menuStyle !== undefined &&
        createPortal(
          <div
            ref={menuRef}
            className="store-select__menu store-select__menu--portal"
            style={menuStyle}
            role="listbox"
            aria-label={label}
          >
            {options.length === 0 ? (
              <div className="store-select__note">{emptyMessage}</div>
            ) : (
              options.map((option, index) => (
                <button
                  key={option.value}
                  type="button"
                  role="option"
                  aria-selected={option.value === value}
                  className={`store-select__option${index === activeIndex ? ' is-active' : ''}`}
                  onMouseEnter={() => setActiveIndex(index)}
                  onClick={() => choose(index)}
                >
                  <span className="store-select__option-name">{option.label}</span>
                  {option.helper && <span className="store-select__option-code">{option.helper}</span>}
                </button>
              ))
            )}
          </div>,
          document.body,
        )}
    </div>
  )
}
