import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { getErrorMessage } from '../api/errors'
import {
  generateRecommendations,
  getPriceHistory,
  getProductPrice,
  getSalesAnalytics,
  listInventory,
  listProducts,
  listRecommendations,
} from '../api/endpoints'
import { Alert } from '../components/ui/Alert'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { Input } from '../components/ui/Input'
import { Select } from '../components/ui/Select'
import { Spinner } from '../components/ui/Spinner'
import { dayLabel, chartTickFontSize, weekdayShort } from '../utils/chart'
import {
  addDaysISO,
  formatDate,
  formatDateTime,
  formatMoney,
  formatQuantity,
  todayISO,
  toNumber,
} from '../utils/format'
import { ACTION_LABELS } from '../utils/recommendations'
import { canAnalyze } from '../utils/permissions'
import { useElementWidth } from '../hooks/useElementWidth'
import { useAuthStore } from '../stores/authStore'
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type {
  InventoryItem,
  PriceHistoryEntry,
  Product,
  ProductPrice,
  Recommendation,
  SalesAnalytics,
} from '../types/api'

const TOOLTIP_CONTENT_STYLE = {
  background: '#ffffff',
  border: '1px solid #232a45',
  borderRadius: 10,
  color: '#0b1026',
  boxShadow: '0 12px 30px -12px rgba(0, 0, 0, 0.6)',
}
const TOOLTIP_TEXT_STYLE = { color: '#0b1026' }
const TOOLTIP_VALUE_STYLE = { color: '#2563eb', fontWeight: 600 }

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

export function ProductCardScreen() {
  const { productId } = useParams<{ productId: string }>()
  const navigate = useNavigate()
  const [product, setProduct] = useState<Product | null>(null)
  const [inventory, setInventory] = useState<InventoryItem[]>([])
  const [sales, setSales] = useState<SalesAnalytics | null>(null)
  const [price, setPrice] = useState<ProductPrice | null>(null)
  const [priceHistory, setPriceHistory] = useState<PriceHistoryEntry[]>([])
  const [accepted, setAccepted] = useState<Recommendation[]>([])
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [recommendationsLoading, setRecommendationsLoading] = useState(false)
  const [busy, setBusy] = useState(false)
  const [refreshKey, setRefreshKey] = useState(0)
  const [period, setPeriod] = useState<PeriodKey>('month')
  const [dateFrom, setDateFrom] = useState(() => periodRange(30).from)
  const [dateTo, setDateTo] = useState(() => periodRange(30).to)
  const [salesChartRef, salesChartWidth] = useElementWidth<HTMLDivElement>()
  const [priceChartRef, priceChartWidth] = useElementWidth<HTMLDivElement>()
  const allowAnalyze = canAnalyze(useAuthStore((state) => state.userInfo?.role))

  const id = Number(productId)

  useEffect(() => {
    let cancelled = false

    Promise.all([
      listProducts(),
      listInventory(id),
      getSalesAnalytics({ product_id: id }),
      getProductPrice(id),
      getPriceHistory(id),
      listRecommendations('accepted'),
    ])
      .then(([products, batches, salesRows, priceRow, historyRows, recommendations]) => {
        if (cancelled) return
        setProduct(products.find((row) => row.id === id) ?? null)
        setInventory(batches)
        setSales(salesRows)
        setPrice(priceRow)
        setPriceHistory(historyRows)
        setAccepted(
          recommendations.filter(
            (row) => row.product_id === id && row.action_type === 'price_change',
          ),
        )
        setError(null)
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
  }, [id, refreshKey])

  async function handleAnalyze() {
    setRecommendationsLoading(true)
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const created = await generateRecommendations({ product_id: id })
      setNotice(
        created.length > 0
          ? `Создана рекомендация №${created[0].id}.`
          : 'Агент не создал рекомендацию для этого товара.',
      )
      setRefreshKey((key) => key + 1)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setRecommendationsLoading(false)
      setBusy(false)
    }
  }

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

  function resetPeriod() {
    const range = periodRange(30)
    setPeriod('month')
    setDateFrom(range.from)
    setDateTo(range.to)
  }

  if (!Number.isInteger(id) || id < 1) {
    return <Alert type="error">Некорректный идентификатор товара.</Alert>
  }
  if (loading) return <Spinner label="Загрузка карточки товара…" />

  const totalQuantity = inventory.reduce((sum, row) => sum + row.quantity, 0)
  const inPeriod = (value: string) =>
    (dateFrom === '' || value >= dateFrom) && (dateTo === '' || value <= dateTo)
  const rawChartData = (sales?.by_day ?? [])
    .filter((row) => inPeriod(row.date))
    .map((row) => ({
      date: dayLabel(row.date),
      fullDate: row.date,
      weekday: weekdayShort(row.date),
      revenue: toNumber(row.revenue),
      quantity: row.quantity,
    }))
  const chartData =
    rawChartData.length <= 30
      ? rawChartData
      : Array.from({ length: 30 }, (_, bucketIndex) => {
          const start = Math.floor((bucketIndex * rawChartData.length) / 30)
          const end = Math.floor(((bucketIndex + 1) * rawChartData.length) / 30)
          const bucket = rawChartData.slice(start, Math.max(end, start + 1))
          const peak = bucket.reduce((best, row) => (row.revenue > best.revenue ? row : best), bucket[0])
          return peak
        })
  const rawPriceChartData = priceHistory
    .filter((row) => inPeriod(row.changed_at.slice(0, 10)))
    .reverse()
    .map((row) => {
      const fullDate = row.changed_at.slice(0, 10)
      return {
        date: dayLabel(fullDate),
        fullDate,
        weekday: weekdayShort(fullDate),
        price: toNumber(row.new_price),
      }
    })
  const priceChartData =
    rawPriceChartData.length <= 30
      ? rawPriceChartData
      : Array.from({ length: 30 }, (_, bucketIndex) => {
          const start = Math.floor((bucketIndex * rawPriceChartData.length) / 30)
          const end = Math.floor(((bucketIndex + 1) * rawPriceChartData.length) / 30)
          const bucket = rawPriceChartData.slice(start, Math.max(end, start + 1))
          return bucket[bucket.length - 1]
        })

  const salesTickFontSize = chartTickFontSize(salesChartWidth)
  function renderDayTick({
    x = 0,
    y = 0,
    index = 0,
    payload,
    className,
  }: {
    x?: number | string
    y?: number | string
    index?: number
    className?: string
    payload?: { index?: number; value?: string | number }
  }) {
    const dataIndex = payload?.index ?? index
    const row = chartData[dataIndex]
    if (row === undefined) return <g />
    const isFirst = dataIndex === 0
    const isLast = dataIndex === chartData.length - 1
    const textAnchor = isFirst ? 'start' : isLast ? 'end' : 'middle'
    return (
      <g className={className} style={{ fontSize: salesTickFontSize }} transform={`translate(${Number(x)},${Number(y) + 10})`}>
        <title>{formatDate(row.fullDate)}</title>
        <text x={0} y={0} textAnchor={textAnchor} fill="#9aa0c3" fontSize={salesTickFontSize}>
          {row.date}
        </text>
        <text x={0} y={15} textAnchor={textAnchor} fill="#7c83a8" fontSize={Math.max(8, salesTickFontSize - 1)}>
          {row.weekday}
        </text>
      </g>
    )
  }

  const priceTickFontSize = chartTickFontSize(priceChartWidth)
  function renderPriceDayTick({
    x = 0,
    y = 0,
    index = 0,
    payload,
    className,
  }: {
    x?: number | string
    y?: number | string
    index?: number
    className?: string
    payload?: { index?: number; value?: string | number }
  }) {
    const dataIndex = payload?.index ?? index
    const row = priceChartData[dataIndex]
    if (row === undefined) return <g />
    const isFirst = dataIndex === 0
    const isLast = dataIndex === priceChartData.length - 1
    const textAnchor = isFirst ? 'start' : isLast ? 'end' : 'middle'
    return (
      <g className={className} style={{ fontSize: priceTickFontSize }} transform={`translate(${Number(x)},${Number(y) + 10})`}>
        <title>{formatDate(row.fullDate)}</title>
        <text x={0} y={0} textAnchor={textAnchor} fill="#9aa0c3" fontSize={priceTickFontSize}>
          {row.date}
        </text>
        <text x={0} y={15} textAnchor={textAnchor} fill="#7c83a8" fontSize={Math.max(8, priceTickFontSize - 1)}>
          {row.weekday}
        </text>
      </g>
    )
  }

  return (
    <>
      <div className="page-header">
        <div>
          <Link to="/inventory" className="btn btn--ghost btn--highlight">
            ← Склад
          </Link>
          <h1>{product?.name ?? `Товар #${id}`}</h1>
          <p className="muted">{product?.category ?? 'Категория не загружена'}</p>
        </div>
        <div className="row product-actions">
          <Button
            className="btn--highlight"
            variant="ghost"
            onClick={() => navigate(`/inventory?product_id=${id}&operation=receiving`)}
          >
            Приёмка
          </Button>
          <Button
            className="btn--highlight"
            variant="ghost"
            onClick={() => navigate(`/inventory?product_id=${id}&operation=write_off`)}
          >
            Списание
          </Button>
          {allowAnalyze && (
            <Button className="btn--highlight" onClick={() => void handleAnalyze()} disabled={busy}>
              {busy ? 'Анализ…' : 'Анализ товара'}
            </Button>
          )}
        </div>
      </div>
      {error && <Alert type="error">{error}</Alert>}
      {notice && <Alert type="success">{notice}</Alert>}
      {recommendationsLoading && <Spinner label="Генерация рекомендации…" />}
      {product === null && !error && <Alert type="warning">Товар не найден в каталоге.</Alert>}
      <div className="kpi-grid">
        <Card title="Себестоимость">
          <strong className="kpi-value">{formatMoney(product?.base_cost ?? '0')} ₽</strong>
        </Card>
        <Card title="Текущая цена">
          <strong className="kpi-value">
            {price ? `${formatMoney(price.current_price, 1)} ₽` : '—'}
          </strong>
        </Card>
        <Card title="Остаток">
          <strong className="kpi-value">{formatQuantity(totalQuantity)} шт.</strong>
        </Card>
        <Card title="Минимальный остаток">
          <strong className="kpi-value">{formatQuantity(product?.min_stock ?? 0)} шт.</strong>
        </Card>
        <Card title="Срок годности">
          <strong className="kpi-value">{product?.shelf_life_days ?? 0} дн.</strong>
        </Card>
      </div>
      <Card>
        <div className="filters-grid product-filters">
          <div className="field product-period">
            <span className="field__label">Период</span>
            <Select
              label="Период графиков"
              value={period}
              fullWidth
              options={[
                ...PERIODS.map((item) => ({ value: item.value, label: item.label })),
                { value: 'custom', label: 'Произвольный' },
              ]}
              onChange={selectPeriod}
            />
          </div>
          <label className="field product-date-from">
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
          <label className="field product-date-to">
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
          <div className="field field--action product-reset">
            <Button variant="ghost" className="btn--highlight" onClick={resetPeriod}>
              Сбросить
            </Button>
          </div>
        </div>
      </Card>
      <Card title="График продаж">
        {chartData.length === 0 ? (
          <p className="muted">Продаж за выбранный период нет.</p>
        ) : (
          <div className="chart" ref={salesChartRef}>
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={chartData} margin={{ top: 8, right: 20, left: 0, bottom: 8 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#232a45" />
                <XAxis
                  dataKey="date"
                  tick={renderDayTick}
                  tickLine={false}
                  axisLine={false}
                  height={48}
                  tickMargin={8}
                  interval="equidistantPreserveEnd"
                  minTickGap={4}
                />
                <YAxis width={56} tick={{ fill: '#9aa0c3', fontSize: salesTickFontSize }} />
                <Tooltip
                  contentStyle={TOOLTIP_CONTENT_STYLE}
                  labelStyle={TOOLTIP_TEXT_STYLE}
                  itemStyle={TOOLTIP_TEXT_STYLE}
                  formatter={formatTooltipValue}
                />
                <Area
                  type="monotone"
                  dataKey="revenue"
                  name="Выручка, ₽"
                  stroke="#60a5fa"
                  fill="rgba(37, 99, 235, 0.3)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}
      </Card>
      <Card title="График цены">
        {priceChartData.length === 0 ? (
          <p className="muted">Изменений цены за период нет.</p>
        ) : (
          <div className="chart" ref={priceChartRef}>
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={priceChartData} margin={{ top: 8, right: 20, left: 0, bottom: 8 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#232a45" />
                <XAxis
                  dataKey="date"
                  tick={renderPriceDayTick}
                  tickLine={false}
                  axisLine={false}
                  height={48}
                  tickMargin={8}
                  interval="equidistantPreserveEnd"
                  minTickGap={4}
                />
                <YAxis width={56} tick={{ fill: '#9aa0c3', fontSize: priceTickFontSize }} />
                <Tooltip
                  contentStyle={TOOLTIP_CONTENT_STYLE}
                  labelStyle={TOOLTIP_TEXT_STYLE}
                  itemStyle={TOOLTIP_TEXT_STYLE}
                  formatter={formatTooltipValue}
                />
                <Area
                  type="monotone"
                  dataKey="price"
                  name="Цена, ₽"
                  stroke="#2563eb"
                  fill="rgba(37, 99, 235, 0.3)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}
      </Card>
      {accepted.length > 0 && (
        <Card title="Обоснования принятых решений">
          <ul className="list">
            {accepted.map((row) => (
              <li key={row.id} className="list-row">
                <span>{ACTION_LABELS[row.action_type]}</span>
                <span className="muted">{row.reasoning}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <div className="info-grid">
        <Card title="Остатки по партиям">
          {inventory.length === 0 ? (
            <p className="muted">Партий нет.</p>
          ) : (
            <div className="table-wrap">
              <table className="table inventory-batches" style={{ minWidth: 200 }}>
                <thead>
                  <tr>
                    <th>Партия</th>
                    <th>Дата партии</th>
                    <th>Годен до</th>
                    <th>Остаток</th>
                  </tr>
                </thead>
                <tbody>
                  {inventory.map((batch) => (
                    <tr key={batch.id}>
                      <td data-label="Партия">№{batch.id}</td>
                      <td data-label="Дата партии">{formatDate(batch.batch_date)}</td>
                      <td data-label="Годен до">{formatDate(batch.expiry_date)}</td>
                      <td data-label="Остаток">{formatQuantity(batch.quantity)} шт.</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
        <Card title="История цен">
          {priceHistory.length === 0 ? (
            <p className="muted">Изменений цены нет.</p>
          ) : (
            <ul className="list price-history">
              {priceHistory.map((row) => (
                <li key={row.id} className="list-row">
                  <span>
                    {formatMoney(row.old_price)} ₽ → <strong>{formatMoney(row.new_price)} ₽</strong>
                  </span>
                  <span className="muted">{formatDateTime(row.changed_at)}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  )
}
