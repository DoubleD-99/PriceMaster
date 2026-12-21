import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { CSSProperties } from 'react'
import { useNavigate } from 'react-router-dom'

import { getErrorMessage } from '../api/errors'
import { getSalesAnalytics, listProducts, listStores } from '../api/endpoints'
import { Alert } from '../components/ui/Alert'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { Input } from '../components/ui/Input'
import { ProductSearchPicker } from '../components/ui/ProductSearchPicker'
import { Select } from '../components/ui/Select'
import { Spinner } from '../components/ui/Spinner'
import { productName } from '../utils/catalog'
import { axisLabelWidth, chartTickFontSize, splitChartLabel, weekdayShort } from '../utils/chart'
import { addDaysISO, formatDate, formatMoney, formatQuantity, todayISO, toNumber } from '../utils/format'
import { canManageScope } from '../utils/permissions'
import { useElementWidth } from '../hooks/useElementWidth'
import { useAuthStore } from '../stores/authStore'
import { useStoreContext } from '../stores/storeContext'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { Product, SalesAnalytics, SalesAnalyticsScope } from '../types/api'

type PeriodKey =
  | 'day'
  | 'week'
  | 'month'
  | 'quarter'
  | 'half_year'
  | 'year'
  | 'custom'

const PERIODS: { value: Exclude<PeriodKey, 'custom'>; label: string; days: number }[] = [
  { value: 'day', label: 'День', days: 1 },
  { value: 'week', label: 'Неделя', days: 7 },
  { value: 'month', label: 'Месяц', days: 30 },
  { value: 'quarter', label: 'Квартал', days: 90 },
  { value: 'half_year', label: 'Полгода', days: 180 },
  { value: 'year', label: 'Год', days: 365 },
]

const TOOLTIP_CONTENT_STYLE = {
  background: '#ffffff',
  border: '1px solid #232a45',
  borderRadius: 10,
  color: '#0b1026',
  boxShadow: '0 12px 30px -12px rgba(0, 0, 0, 0.6)',
}
const TOOLTIP_TEXT_STYLE = { color: '#0b1026' }
const TOOLTIP_VALUE_STYLE = { color: '#2563eb', fontWeight: 600 }
const AXIS_LABEL_LINE_HEIGHT = 13

function periodRange(days: number) {
  return { from: addDaysISO(-(days - 1)), to: todayISO() }
}

function formatTooltipValue(value: unknown, name: unknown) {
  return [
    <span key="value" style={TOOLTIP_VALUE_STYLE}>
      {String(value)}
    </span>,
    String(name),
  ]
}

function chartPayload(state: unknown): Record<string, unknown> | null {
  const direct = (state as { payload?: unknown } | null)?.payload
  if (direct !== null && typeof direct === 'object') return direct as Record<string, unknown>
  const activePayload = (state as { activePayload?: unknown } | null)?.activePayload
  if (!Array.isArray(activePayload)) return null
  const first = activePayload[0] as { payload?: unknown } | undefined
  if (first?.payload === null || typeof first?.payload !== 'object') return null
  return first.payload as Record<string, unknown>
}

interface ChartTickProps {
  x?: number | string
  y?: number | string
  index?: number
  visibleTicksCount?: number
  className?: string
  payload?: { index?: number; value?: string | number; coordinate?: number; offset?: number }
}

export function AnalyticsScreen() {
  const navigate = useNavigate()
  const [products, setProducts] = useState<Product[]>([])
  const [period, setPeriod] = useState<PeriodKey>('month')
  const [dateFrom, setDateFrom] = useState(() => periodRange(30).from)
  const [dateTo, setDateTo] = useState(() => periodRange(30).to)
  const [scope, setScope] = useState<SalesAnalyticsScope>('store')
  const [category, setCategory] = useState('')
  const [productId, setProductId] = useState('')
  const [data, setData] = useState<SalesAnalytics | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [refreshKey, setRefreshKey] = useState(0)
  const [metricWidth, setMetricWidth] = useState<number>()
  const [storeName, setStoreName] = useState('')
  const kpiGridRef = useRef<HTMLDivElement | null>(null)
  const [productsChartRef, productsChartWidth] = useElementWidth<HTMLDivElement>()
  const [categoriesChartRef, categoriesChartWidth] = useElementWidth<HTMLDivElement>()
  const [dayChartRef, dayChartWidth] = useElementWidth<HTMLDivElement>()
  const manageScope = canManageScope(useAuthStore((state) => state.userInfo?.role))
  const storeId = useStoreContext((state) => state.storeId)

  const categories = useMemo(
    () => [...new Set(products.map((product) => product.category))].sort((a, b) => a.localeCompare(b, 'ru')),
    [products],
  )
  const filteredProductOptions = useMemo(
    () => products.filter((product) => category === '' || product.category === category),
    [products, category],
  )

  useEffect(() => {
    listProducts()
      .then(setProducts)
      .catch((err: unknown) => setError(getErrorMessage(err)))
  }, [])

  useEffect(() => {
    if (storeId === null) return
    let active = true
    listStores()
      .then((stores) => {
        if (active) setStoreName(stores.find((store) => store.id === storeId)?.name ?? 'Магазин')
      })
      .catch(() => {
        if (active) setStoreName('Магазин')
      })
    return () => {
      active = false
    }
  }, [storeId])


  useLayoutEffect(() => {
    if (loading) return
    const grid = kpiGridRef.current
    if (grid === null) return
    const update = () => {
      const card = grid.firstElementChild
      if (card !== null) setMetricWidth(card.getBoundingClientRect().width)
    }
    update()
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(update)
    observer.observe(grid)
    return () => observer.disconnect()
  }, [loading])

  useEffect(() => {
    let cancelled = false
    getSalesAnalytics({
      date_from: dateFrom,
      date_to: dateTo,
      scope,
      category: category === '' ? undefined : category,
      product_id: productId === '' ? undefined : Number(productId),
    })
      .then((result) => {
        if (!cancelled) {
          setData(result)
          setError(null)
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(getErrorMessage(err))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [dateFrom, dateTo, scope, category, productId, refreshKey])

  const rawByDay = (data?.by_day ?? []).map((row) => ({
    date: `${row.date.slice(8, 10)}.${row.date.slice(5, 7)}`,
    fullDate: row.date,
    weekday: weekdayShort(row.date),
    revenue: toNumber(row.revenue),
    profit: toNumber(row.profit),
    quantity: row.quantity,
  }))
  const byDay =
    rawByDay.length <= 30
      ? rawByDay
      : Array.from({ length: 30 }, (_, bucketIndex) => {
          const start = Math.floor((bucketIndex * rawByDay.length) / 30)
          const end = Math.floor(((bucketIndex + 1) * rawByDay.length) / 30)
          const bucket = rawByDay.slice(start, Math.max(end, start + 1))
          const peak = bucket.reduce((best, row) => (row.revenue > best.revenue ? row : best), bucket[0])
          return {
            date: peak.date,
            fullDate: peak.fullDate,
            weekday: peak.weekday,
            revenue: peak.revenue,
            profit: peak.profit,
            quantity: peak.quantity,
          }
        })
  const byProduct = [...(data?.by_product ?? [])]
    .sort((left, right) => toNumber(right.revenue) - toNumber(left.revenue))
    .slice(0, 10)
    .map((row) => ({
      id: row.product_id,
      name: productName(products, row.product_id),
      category: products.find((product) => product.id === row.product_id)?.category ?? '',
      revenue: toNumber(row.revenue),
      profit: toNumber(row.profit),
      quantity: row.quantity,
    }))
  const byCategory = (data?.by_category ?? []).map((row) => ({
    category: row.category,
    revenue: toNumber(row.revenue),
    profit: toNumber(row.profit),
    quantity: row.quantity,
  }))

  function selectPeriod(value: string) {
    if (value === 'custom') {
      setPeriod('custom')
      return
    }
    const preset = PERIODS.find((item) => item.value === value)
    if (preset === undefined) return
    const range = periodRange(preset.days)
    setPeriod(preset.value)
    setDateFrom(range.from)
    setDateTo(range.to)
  }

  function changeCategory(value: string) {
    setCategory(value)
    const selected = products.find((product) => String(product.id) === productId)
    if (value !== '' && selected !== undefined && selected.category !== value) {
      setProductId('')
    }
  }

  function resetFilters() {
    const range = periodRange(30)
    setPeriod('month')
    setDateFrom(range.from)
    setDateTo(range.to)
    setScope('store')
    setCategory('')
    setProductId('')
    setError(null)
    setLoading(true)
    setRefreshKey((key) => key + 1)
  }

  function applyProductFilter(state: unknown) {
    const payload = chartPayload(state)
    const id = payload?.id ?? payload?.product_id
    if (id === undefined || id === null) return
    const nextId = String(id)
    const product = products.find((item) => String(item.id) === nextId)
    setProductId(nextId)
    if (product !== undefined) setCategory(product.category)
  }

  function applyCategoryFilter(state: unknown) {
    const nextCategory = chartPayload(state)?.category
    if (typeof nextCategory !== 'string' || nextCategory === '') return
    setCategory(nextCategory)
    setProductId('')
  }

  function applyDayFilter(state: unknown) {
    const fullDate = chartPayload(state)?.fullDate
    if (typeof fullDate !== 'string' || fullDate === '') {
      const label = (state as { activeLabel?: unknown } | null)?.activeLabel
      if (typeof label !== 'string') return
      const day = byDay.find((item) => item.date === label)
      if (day === undefined) return
      setPeriod('custom')
      setDateFrom(day.fullDate)
      setDateTo(day.fullDate)
      setError(null)
      setLoading(true)
      setRefreshKey((key) => key + 1)
      return
    }
    setPeriod('custom')
    setDateFrom(fullDate)
    setDateTo(fullDate)
    setError(null)
    setLoading(true)
    setRefreshKey((key) => key + 1)
  }

  function renderWrappedTick(label: string, x: number, y: number, chartWidth: number | undefined, onClick: () => void) {
    const fontSize = chartTickFontSize(chartWidth)
    const lines = splitChartLabel(label, axisLabelWidth(chartWidth) - 12, fontSize)
    const startY = -((lines.length - 1) * AXIS_LABEL_LINE_HEIGHT) / 2 + 4
    return (
      <g transform={`translate(${x},${y})`}>
        <title>{label}</title>
        <text
          x={-8}
          y={startY}
          textAnchor="end"
          fill="#9aa0c3"
          fontSize={fontSize}
          style={{ cursor: 'pointer' }}
          onClick={onClick}
        >
          {lines.map((line, index) => (
            <tspan key={`${line}-${index}`} x={-8} dy={index === 0 ? 0 : AXIS_LABEL_LINE_HEIGHT}>
              {line}
            </tspan>
          ))}
        </text>
      </g>
    )
  }

  function renderProductTick({ x = 0, y = 0, index = 0, payload }: ChartTickProps) {
    const row = byProduct[payload?.index ?? index]
    if (row === undefined) return <g />
    return renderWrappedTick(row.name, Number(x), Number(y), productsChartWidth, () =>
      navigate(`/products/${row.id}`),
    )
  }

  function renderCategoryTick({ x = 0, y = 0, index = 0, payload }: ChartTickProps) {
    const row = byCategory[payload?.index ?? index]
    if (row === undefined) return <g />
    return renderWrappedTick(row.category, Number(x), Number(y), categoriesChartWidth, () => {
      setCategory(row.category)
      setProductId('')
    })
  }

  const dayTickFontSize = chartTickFontSize(dayChartWidth)
  function renderDayTick({ x = 0, y = 0, index = 0, payload, className }: ChartTickProps) {
    const dataIndex = payload?.index ?? index
    const row = byDay[dataIndex]
    if (row === undefined) return <g />
    const ty = Number(y)
    // Все подписи, включая крайние, рисуются по центру под своим днём.
    return (
      <g className={className} style={{ fontSize: dayTickFontSize }} transform={`translate(${Number(x)},${ty + 10})`}>
        <title>{formatDate(row.fullDate)}</title>
        <text x={0} y={0} textAnchor="middle" fill="#9aa0c3" fontSize={dayTickFontSize}>
          {row.date}
        </text>
        <text
          x={0}
          y={15}
          textAnchor="middle"
          fill="#7c83a8"
          fontSize={Math.max(8, dayTickFontSize - 1)}
        >
          {row.weekday}
        </text>
      </g>
    )
  }

  const metricButtonStyle =
    metricWidth === undefined
      ? undefined
      : ({ '--metric-button-width': `${metricWidth}px` } as CSSProperties)

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Аналитика продаж</h1>
        </div>
      </div>
      <Card>
        <div className="filters-grid analytics-filters">
          <div className="field analytics-period">
            <span className="field__label">Период</span>
            <Select
              label="Период аналитики"
              value={period}
              fullWidth
              options={[
                ...PERIODS.map((item) => ({ value: item.value, label: item.label })),
                { value: 'custom', label: 'Произвольный' },
              ]}
              onChange={selectPeriod}
            />
          </div>
          <div className="field analytics-scope">
            <span className="field__label">Масштаб</span>
            {manageScope ? (
              <Select
                label="Масштаб аналитики"
                value={scope}
                fullWidth
                options={[
                  { value: 'store', label: 'Магазин' },
                  { value: 'all', label: 'Все магазины' },
                ]}
                onChange={(value) => setScope(value as SalesAnalyticsScope)}
              />
            ) : (
              <Select
                label="Магазин аналитики"
                value={String(storeId ?? '')}
                fullWidth
                disabled
                options={[{ value: String(storeId ?? ''), label: storeName || 'Магазин' }]}
              />
            )}
          </div>
          <div className="field analytics-category">
            <span className="field__label">Категория</span>
            <Select
              label="Категория товара"
              value={category}
              fullWidth
              placeholder="Все категории"
              options={[
                { value: '', label: 'Все категории' },
                ...categories.map((item) => ({ value: item, label: item })),
              ]}
              onChange={changeCategory}
            />
          </div>
          <div className="field field--action analytics-reset">
            <Button className="btn--highlight" variant="ghost" style={metricButtonStyle} onClick={resetFilters}>
              Сбросить
            </Button>
          </div>
          <label className="field analytics-date-from">
            <span className="field__label">Дата от</span>
            <Input
              type="date"
              value={dateFrom}
              onChange={(event) => {
                setPeriod('custom')
                setDateFrom(event.target.value)
              }}
            />
          </label>
          <label className="field analytics-date-to">
            <span className="field__label">Дата до</span>
            <Input
              type="date"
              value={dateTo}
              onChange={(event) => {
                setPeriod('custom')
                setDateTo(event.target.value)
              }}
            />
          </label>
          <div className="field analytics-product">
            <span className="field__label">Товар</span>
            <ProductSearchPicker
              label="Товар"
              products={filteredProductOptions}
              value={productId}
              onChange={setProductId}
              placeholder="Поиск"
              allowEmpty
            />
          </div>
          <div className="field field--action analytics-apply">
            <Button
              className="btn--highlight"
              style={metricButtonStyle}
              onClick={() => {
                if (dateFrom > dateTo) {
                  setError('Дата «от» не может быть позже даты «до».')
                  return
                }
                setError(null)
                setLoading(true)
                setRefreshKey((key) => key + 1)
              }}
            >
              Применить
            </Button>
          </div>
        </div>
      </Card>
      {error && <Alert type="error">{error}</Alert>}
      {loading ? (
        <Spinner label="Загрузка аналитики…" />
      ) : (
        <>
          <div className="kpi-grid analytics-kpis" ref={kpiGridRef}>
            <Card title="Выручка">
              <strong className="kpi-value kpi-value--plain">{formatMoney(data?.summary.total_revenue ?? '0')} ₽</strong>
            </Card>
            <Card title="Прибыль">
              <strong className="kpi-value kpi-value--plain">{formatMoney(data?.summary.total_profit ?? '0')} ₽</strong>
            </Card>
            <Card title="Продано">
              <strong className="kpi-value kpi-value--plain">{formatQuantity(data?.summary.total_quantity ?? 0)} шт.</strong>
            </Card>
            <Card title="Продаж">
              <strong className="kpi-value kpi-value--plain">{formatQuantity(data?.summary.sales_count ?? 0)}</strong>
            </Card>
            <Card title="Средний чек">
              <strong className="kpi-value kpi-value--plain">{formatMoney(data?.summary.average_check ?? '0')} ₽</strong>
            </Card>
          </div>
          <div className="two-column">
            <Card title="Продажи по товарам">
              {byProduct.length === 0 ? (
                <p className="muted">Нет продаж в выбранном периоде.</p>
              ) : (
                <div className="chart chart--tall" ref={productsChartRef}>
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={byProduct}
                      layout="vertical"
                      margin={{ top: 8, right: 32, left: 0, bottom: 0 }}
                      onClick={applyProductFilter}
                      style={{ cursor: 'pointer' }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#232a45" />
                      <XAxis
                        type="number"
                        tick={{ fill: '#9aa0c3', fontSize: chartTickFontSize(productsChartWidth) }}
                      />
                      <YAxis
                        type="category"
                        dataKey="name"
                        width={axisLabelWidth(productsChartWidth)}
                        tick={renderProductTick}
                        tickLine={false}
                        axisLine={false}
                      />
                      <Tooltip
                        contentStyle={TOOLTIP_CONTENT_STYLE}
                        labelStyle={TOOLTIP_TEXT_STYLE}
                        itemStyle={TOOLTIP_TEXT_STYLE}
                        formatter={formatTooltipValue}
                      />
                      <Legend iconType="circle" />
                      <Bar
                        dataKey="revenue"
                        name="Выручка, ₽"
                        fill="#3b82f6"
                        radius={[0, 6, 6, 0]}
                        onClick={applyProductFilter}
                      />
                      <Bar
                        dataKey="profit"
                        name="Прибыль, ₽"
                        fill="#22c55e"
                        radius={[0, 6, 6, 0]}
                        onClick={applyProductFilter}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>
            <Card title="Продажи по категориям">
              {byCategory.length === 0 ? (
                <p className="muted">Нет данных по категориям.</p>
              ) : (
                <div className="chart chart--tall" ref={categoriesChartRef}>
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={byCategory}
                      layout="vertical"
                      margin={{ top: 8, right: 32, left: 0, bottom: 0 }}
                      onClick={applyCategoryFilter}
                      style={{ cursor: 'pointer' }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#232a45" />
                      <XAxis
                        type="number"
                        tick={{ fill: '#9aa0c3', fontSize: chartTickFontSize(categoriesChartWidth) }}
                      />
                      <YAxis
                        type="category"
                        dataKey="category"
                        width={axisLabelWidth(categoriesChartWidth)}
                        tick={renderCategoryTick}
                        tickLine={false}
                        axisLine={false}
                      />
                      <Tooltip
                        contentStyle={TOOLTIP_CONTENT_STYLE}
                        labelStyle={TOOLTIP_TEXT_STYLE}
                        itemStyle={TOOLTIP_TEXT_STYLE}
                        formatter={formatTooltipValue}
                      />
                      <Legend iconType="circle" />
                      <Bar
                        dataKey="revenue"
                        name="Выручка, ₽"
                        fill="#3b82f6"
                        radius={[0, 6, 6, 0]}
                        onClick={applyCategoryFilter}
                      />
                      <Bar
                        dataKey="profit"
                        name="Прибыль, ₽"
                        fill="#22c55e"
                        radius={[0, 6, 6, 0]}
                        onClick={applyCategoryFilter}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>
          </div>
          <Card title="Продажи по дням">
            {byDay.length === 0 ? (
              <p className="muted">Нет продаж в выбранном периоде.</p>
            ) : (
              <div className="chart chart--wide" ref={dayChartRef}>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={byDay}
                    margin={{ top: 8, right: 20, left: 0, bottom: 8 }}
                    onClick={applyDayFilter}
                    style={{ cursor: 'pointer' }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#232a45" />
                    <XAxis
                      dataKey="date"
                      tick={renderDayTick}
                      tickLine={false}
                      axisLine={false}
                      height={48}
                      tickMargin={8}
                      interval="preserveStartEnd"
                      minTickGap={4}
                    />
                    <YAxis width={56} tick={{ fill: '#9aa0c3', fontSize: dayTickFontSize }} />
                    <Tooltip
                      contentStyle={TOOLTIP_CONTENT_STYLE}
                      labelStyle={TOOLTIP_TEXT_STYLE}
                      itemStyle={TOOLTIP_TEXT_STYLE}
                      formatter={formatTooltipValue}
                    />
                    <Legend iconType="circle" />
                    <Bar dataKey="revenue" name="Выручка, ₽" fill="#3b82f6" radius={[6, 6, 0, 0]} />
                    <Bar dataKey="profit" name="Прибыль, ₽" fill="#22c55e" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </Card>
          <Card title="Детализация по дням">
            {(data?.by_day ?? []).length === 0 ? (
              <p className="muted">Нет данных.</p>
            ) : (
              <div className="table-wrap">
                <table className="table" style={{ minWidth: 200 }}>
                  <thead>
                    <tr>
                      <th>Дата</th>
                      <th>Выручка</th>
                      <th>Прибыль</th>
                      <th>Количество</th>
                      <th>Продаж</th>
                      <th>Средний чек</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[...(data?.by_day ?? [])].reverse().map((row) => (
                      <tr key={row.date}>
                        <td data-label="Дата">{formatDate(row.date)}</td>
                        <td data-label="Выручка">{formatMoney(row.revenue)} ₽</td>
                        <td data-label="Прибыль">{formatMoney(row.profit)} ₽</td>
                        <td data-label="Количество">{formatQuantity(row.quantity)} шт.</td>
                        <td data-label="Продаж">{formatQuantity(row.sales_count)}</td>
                        <td data-label="Средний чек">{formatMoney(row.average_check)} ₽</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}
    </>
  )
}
