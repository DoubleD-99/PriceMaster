import { useEffect, useRef, useState } from 'react'
import type { Product } from '../../types/api'
import { Input } from './Input'

interface Props {
  products: readonly Product[]
  value: string
  onChange: (value: string) => void
  label: string
  placeholder?: string
  allLabel?: string
  allowEmpty?: boolean
}

export function ProductSearchPicker({
  products,
  value,
  onChange,
  label,
  placeholder = 'Поиск',
  allLabel,
  allowEmpty = false,
}: Props) {
  const rootRef = useRef<HTMLDivElement | null>(null)
  const selected = products.find((product) => String(product.id) === value)
  const selectedName = selected?.name ?? ''
  const [query, setQuery] = useState(selectedName)
  const [syncedValue, setSyncedValue] = useState(value)
  const [syncedName, setSyncedName] = useState(selectedName)
  const [open, setOpen] = useState(false)
  const [activeOverride, setActiveOverride] = useState<number | null>(null)
  const activeKey = `${value}|${query}|${open}`
  const [syncedActiveKey, setSyncedActiveKey] = useState(activeKey)

  if (syncedValue !== value || syncedName !== selectedName) {
    setSyncedValue(value)
    setSyncedName(selectedName)
    setQuery(selectedName)
  }
  if (syncedActiveKey !== activeKey) {
    setSyncedActiveKey(activeKey)
    setActiveOverride(null)
  }

  useEffect(() => {
    if (!open) return
    function handlePointerDown(event: MouseEvent) {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', handlePointerDown)
    return () => document.removeEventListener('mousedown', handlePointerDown)
  }, [open])

  const needle = query.trim().toLocaleLowerCase('ru')
  const filtered = products.filter(
    (product) => needle === '' || product.name.toLocaleLowerCase('ru').includes(needle),
  )
  const hasAllOption = allowEmpty && allLabel !== undefined
  const optionCount = filtered.length + (hasAllOption ? 1 : 0)
  const selectedIndex = hasAllOption
    ? value === ''
      ? 0
      : filtered.findIndex((product) => String(product.id) === value) + 1
    : filtered.findIndex((product) => String(product.id) === value)
  const active =
    optionCount === 0
      ? -1
      : Math.min(activeOverride ?? (selectedIndex >= 0 ? selectedIndex : 0), optionCount - 1)

  function selectProduct(product: Product) {
    onChange(String(product.id))
    setQuery(product.name)
    setOpen(false)
  }

  function selectEmpty() {
    onChange('')
    setQuery('')
    setOpen(false)
  }

  return (
    <div ref={rootRef} className="product-picker">
      <div className="product-picker__input-wrap">
        <Input
          type="search"
          className="product-picker__input"
          value={query}
          placeholder={placeholder}
          aria-label={label}
          onFocus={() => setOpen(true)}
          onChange={(event) => {
            const next = event.target.value
            setQuery(next)
            setOpen(true)
            if (next.trim() === '') {
              onChange('')
            } else if (selected && next !== selected.name) {
              onChange('')
            }
          }}
          onKeyDown={(event) => {
            if (event.key === 'Escape') {
              setOpen(false)
            } else if (event.key === 'ArrowDown') {
              event.preventDefault()
              setOpen(true)
              if (optionCount > 0) setActiveOverride(Math.min(active + 1, optionCount - 1))
            } else if (event.key === 'ArrowUp') {
              event.preventDefault()
              setOpen(true)
              if (optionCount > 0) setActiveOverride(Math.max(active - 1, 0))
            } else if (event.key === 'Enter') {
              if (optionCount === 0) return
              event.preventDefault()
              if (filtered.length === 1 && (!hasAllOption || value !== '')) {
                selectProduct(filtered[0])
                return
              }
              if (hasAllOption && active === 0) {
                selectEmpty()
                return
              }
              const product = filtered[hasAllOption ? active - 1 : active]
              if (product) selectProduct(product)
            }
          }}
        />
        {query !== '' && (
          <button
            type="button"
            className="product-picker__clear"
            aria-label="Очистить поиск товара"
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => {
              setQuery('')
              onChange('')
              setOpen(true)
            }}
          >
            ×
          </button>
        )}
      </div>
      {open && (
        <div className="product-picker__menu" role="listbox" aria-label={label}>
          {hasAllOption && allLabel && (
            <button
              type="button"
              role="option"
              aria-selected={value === ''}
              className={`product-picker__option${value === '' ? ' is-selected' : ''}${active === 0 ? ' is-active' : ''}`}
              onMouseEnter={() => setActiveOverride(0)}
              onMouseDown={(event) => event.preventDefault()}
              onClick={selectEmpty}
            >
              {allLabel}
            </button>
          )}
          {filtered.length === 0 ? (
            <div className="product-picker__note">Товары не найдены</div>
          ) : (
            filtered.map((product, index) => {
              const optionIndex = index + (hasAllOption && allLabel ? 1 : 0)
              return (
                <button
                  key={product.id}
                  type="button"
                  role="option"
                  aria-selected={String(product.id) === value}
                  className={`product-picker__option${String(product.id) === value ? ' is-selected' : ''}${optionIndex === active ? ' is-active' : ''}`}
                  onMouseEnter={() => setActiveOverride(optionIndex)}
                  onMouseDown={(event) => event.preventDefault()}
                  onClick={() => selectProduct(product)}
                >
                  {product.name}
                </button>
              )
            })
          )}
        </div>
      )}
    </div>
  )
}
