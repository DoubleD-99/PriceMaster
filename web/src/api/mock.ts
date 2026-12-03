import type {
  InventoryAlerts,
  InventoryItem,
  PriceHistoryEntry,
  Product,
  ProductPrice,
  ReceivingRequest,
  ReceivingResult,
  Recommendation,
  RecommendationGenerateRequest,
  RecommendationStatus,
  SalesAnalytics,
  SalesAnalyticsParams,
  Store,
  TokenResponse,
  UserCreateRequest,
  UserRecord,
  UserUpdateRequest,
  WriteOffRequest,
  WriteOffResult,
} from '../types/api'

const isoDate = (date: Date) => date.toISOString().slice(0, 10)
const addDays = (days: number) => {
  const date = new Date()
  date.setUTCDate(date.getUTCDate() + days)
  return isoDate(date)
}

const now = new Date().toISOString()

const stores: Store[] = [
  { id: 1, name: 'Магазин на Ленина', address: 'ул. Ленина, 10', city: 'Москва' },
  { id: 2, name: 'Магазин на Мира', address: 'пр. Мира, 25', city: 'Казань' },
]

let users: UserRecord[] = [
  { id: 1, username: 'storekeeper', role: 'storekeeper', store_id: 1, is_active: true },
  { id: 2, username: 'store_admin', role: 'store_admin', store_id: 1, is_active: true },
  { id: 3, username: 'network_admin', role: 'network_admin', store_id: null, is_active: true },
]

const products: Product[] = [
  { id: 1, name: 'Йогурт 1,5%', category: 'Молочное', base_cost: '45.00', shelf_life_days: 7, min_stock: 5, pack_size: 6 },
  { id: 2, name: 'Хлеб пшеничный', category: 'Выпечка', base_cost: '28.00', shelf_life_days: 3, min_stock: 8, pack_size: 6 },
  { id: 3, name: 'Кофе в зёрнах', category: 'Бакалея', base_cost: '320.00', shelf_life_days: 180, min_stock: 3, pack_size: 12 },
]

const prices: ProductPrice[] = [
  { product_id: 1, store_id: 1, current_price: '95.0' },
  { product_id: 2, store_id: 1, current_price: '55.0' },
  { product_id: 3, store_id: 1, current_price: '690.0' },
]

const priceHistory: PriceHistoryEntry[] = [
  { id: 1, product_id: 1, store_id: 1, old_price: '89.0', new_price: '95.0', changed_at: addDays(-10) + 'T10:00:00.000Z', recommendation_id: null },
  { id: 2, product_id: 2, store_id: 1, old_price: '52.0', new_price: '55.0', changed_at: addDays(-5) + 'T10:00:00.000Z', recommendation_id: null },
]

const barcodes: Record<string, number> = {
  '4600000000001': 1,
  '4600000000002': 2,
  '4600000000003': 3,
}

let inventory: InventoryItem[] = [
  { id: 1, product_id: 1, store_id: 1, quantity: 12, batch_date: addDays(-4), expiry_date: addDays(2) },
  { id: 2, product_id: 2, store_id: 1, quantity: 4, batch_date: addDays(-1), expiry_date: addDays(2) },
  { id: 3, product_id: 3, store_id: 1, quantity: 10, batch_date: addDays(-20), expiry_date: addDays(160) },
]

let recommendations: Recommendation[] = [
  {
    id: 1,
    product_id: 1,
    store_id: 1,
    action_type: 'price_change',
    recommended_value: '89.9',
    current_price: '95.0',
    current_stock: 12,
    reasoning: 'Срок годности истекает через 2 дня, спрос падает. Снижение цены уменьшит риск списания.',
    status: 'pending',
    expected_impact: '-320.50',
    created_at: now,
    tool_calls_used: ['get_stock_level', 'get_sales_trend', 'suggest_price'],
  },
  {
    id: 2,
    product_id: 2,
    store_id: 1,
    action_type: 'reorder',
    recommended_value: '24',
    current_price: '55.0',
    current_stock: 4,
    reasoning: 'Остаток ниже минимального, спрос стабильный. Нужно пополнить склад.',
    status: 'pending',
    expected_impact: '540.00',
    created_at: now,
    tool_calls_used: ['get_stock_level', 'get_sales_trend', 'calculate_reorder_amount'],
  },
]

const alerts: InventoryAlerts = {
  expiring_soon: [
    { product_id: 1, batch_id: 1, expiry_date: addDays(2), days_left: 2 },
    { product_id: 2, batch_id: 2, expiry_date: addDays(2), days_left: 2 },
  ],
  low_stock: [{ product_id: 2, quantity: 4, min_stock: 8 }],
}

const salesAnalytics = (params: SalesAnalyticsParams = {}): SalesAnalytics => {
  const money = (value: number) => `${value.toFixed(2)}`
  const rows = products
    .filter((product) => params.category === undefined || product.category === params.category)
    .filter((product) => params.product_id === undefined || product.id === params.product_id)
    .map((product, index) => {
      const price = Number(prices.find((row) => row.product_id === product.id)?.current_price ?? 150)
      const quantity = (index + 2) * 9
      const salesCount = (index + 2) * 3
      const revenue = price * quantity
      const profit = (price - Number(product.base_cost)) * quantity
      return {
        product_id: product.id,
        category: product.category,
        revenue: money(revenue),
        profit: money(profit),
        quantity,
        sales_count: salesCount,
        average_check: money(revenue / salesCount),
      }
    })
  const totalRevenue = rows.reduce((sum, row) => sum + Number(row.revenue), 0)
  const totalProfit = rows.reduce((sum, row) => sum + Number(row.profit), 0)
  const totalQuantity = rows.reduce((sum, row) => sum + row.quantity, 0)
  const salesCount = rows.reduce((sum, row) => sum + row.sales_count, 0)
  const categoryTotals: Record<string, { revenue: number; profit: number; quantity: number; sales_count: number }> = {}
  for (const row of rows) {
    const totals = categoryTotals[row.category] ?? { revenue: 0, profit: 0, quantity: 0, sales_count: 0 }
    totals.revenue += Number(row.revenue)
    totals.profit += Number(row.profit)
    totals.quantity += row.quantity
    totals.sales_count += row.sales_count
    categoryTotals[row.category] = totals
  }
  const byCategory = Object.entries(categoryTotals).map(([category, totals]) => ({
    category,
    revenue: money(totals.revenue),
    profit: money(totals.profit),
    quantity: totals.quantity,
    sales_count: totals.sales_count,
    average_check: money(totals.revenue / totals.sales_count),
  }))
  const dayShares = [0.25, 0.35, 0.4]
  const byDay = dayShares.map((share, index) => ({
    date: addDays(index - 2),
    revenue: money(totalRevenue * share),
    profit: money(totalProfit * share),
    quantity: Math.round(totalQuantity * share),
    sales_count: Math.round(salesCount * share),
    average_check:
      salesCount > 0
        ? money((totalRevenue * share) / Math.round(salesCount * share))
        : '0.00',
  }))
  return {
    summary: {
      total_revenue: money(totalRevenue),
      total_profit: money(totalProfit),
      total_quantity: totalQuantity,
      sales_count: salesCount,
      average_check: salesCount > 0 ? money(totalRevenue / salesCount) : '0.00',
    },
    by_day: byDay,
    by_product: rows,
    by_category: byCategory,
  }
}

function updateStatus(id: number, status: RecommendationStatus): Recommendation {
  const found = recommendations.find((row) => row.id === id)
  if (found === undefined) throw new Error(`Рекомендация id=${id} не найдена`)
  if (found.status !== 'pending') throw new Error('Рекомендация уже обработана')
  found.status = status
  return found
}

export const mockApi = {
  async login(): Promise<TokenResponse> {
    return {
      token: 'mock-token',
      user_info: {
        user_id: 1,
        username: 'network_admin',
        role: 'network_admin',
        store_id: null,
        store_ids: stores.map((store) => store.id),
      },
    }
  },

  async refresh(): Promise<TokenResponse> {
    return mockApi.login()
  },

  logout(): void {},

  async changePassword(): Promise<void> {},

  async listStores(): Promise<Store[]> {
    return [...stores]
  },

  async listProducts(): Promise<Product[]> {
    return [...products]
  },

  async listInventory(productId?: number): Promise<InventoryItem[]> {
    return inventory.filter((row) => productId === undefined || row.product_id === productId)
  },

  async lookupBarcode(code: string): Promise<Product> {
    const productId = barcodes[code]
    const found = products.find((product) => product.id === productId)
    if (found === undefined) throw new Error(`Штрих-код ${code} не найден`)
    return found
  },

  async getProductPrice(productId: number): Promise<ProductPrice | null> {
    return prices.find((row) => row.product_id === productId) ?? null
  },

  async getPriceHistory(productId: number): Promise<PriceHistoryEntry[]> {
    return priceHistory.filter((row) => row.product_id === productId)
  },

  async createReceiving(body: ReceivingRequest): Promise<ReceivingResult> {
    const found = inventory.find(
      (row) =>
        row.store_id === 1 &&
        row.product_id === body.product_id &&
        row.batch_date === body.batch_date &&
        row.expiry_date === body.expiry_date,
    )
    if (found) {
      found.quantity += body.quantity
      return { batch: { ...found }, quantity_added: body.quantity }
    }
    const batch: InventoryItem = {
      id: Math.max(0, ...inventory.map((row) => row.id)) + 1,
      store_id: 1,
      product_id: body.product_id,
      quantity: body.quantity,
      batch_date: body.batch_date,
      expiry_date: body.expiry_date,
    }
    inventory = [...inventory, batch]
    return { batch: { ...batch }, quantity_added: body.quantity }
  },

  async createWriteOff(body: WriteOffRequest): Promise<WriteOffResult> {
    const candidates = inventory
      .filter((row) => row.store_id === 1 && row.product_id === body.product_id && row.quantity > 0)
      .sort((a, b) => a.expiry_date.localeCompare(b.expiry_date))
    const available = candidates.reduce((sum, row) => sum + row.quantity, 0)
    if (available < body.quantity) throw new Error('Недостаточно товара для списания')
    let remaining = body.quantity
    const batches = candidates
      .map((row) => {
        const quantity = Math.min(remaining, row.quantity)
        remaining -= quantity
        row.quantity -= quantity
        return { batch_id: row.id, expiry_date: row.expiry_date, quantity }
      })
      .filter((row) => row.quantity > 0)
    return {
      product_id: body.product_id,
      store_id: 1,
      quantity: body.quantity,
      reason: body.reason,
      batches,
    }
  },

  async getSalesAnalytics(params: SalesAnalyticsParams = {}): Promise<SalesAnalytics> {
    return salesAnalytics(params)
  },

  async getInventoryAlerts(): Promise<InventoryAlerts> {
    return alerts
  },

  async listRecommendations(status?: RecommendationStatus): Promise<Recommendation[]> {
    if (status === undefined) return [...recommendations]
    return recommendations.filter((row) => row.status === status)
  },

  async generateRecommendations(
    body: RecommendationGenerateRequest = {},
  ): Promise<Recommendation[]> {
    const productId = body.product_id ?? 1
    const now = new Date().toISOString()
    const currentPrice = prices.find((row) => row.product_id === productId)?.current_price ?? null
    const created: Recommendation[] = [
      {
        id: recommendations.length + 1,
        product_id: productId,
        store_id: 1,
        action_type: 'write_off',
        recommended_value: '4',
        current_price: currentPrice,
        current_stock: 8,
        reasoning: 'Просрочено 4 шт. Списываем 4 шт. Убыток по себестоимости: -240.0 ₽.',
        status: 'pending',
        expected_impact: '-240.00',
        created_at: now,
        tool_calls_used: ['get_stock_level', 'calculate_write_off_impact'],
      },
      {
        id: recommendations.length + 2,
        product_id: productId,
        store_id: 1,
        action_type: 'reorder',
        recommended_value: '12',
        current_price: currentPrice,
        current_stock: 8,
        reasoning: 'Остаток 8 шт, минимум 6 шт. Заказываем 12 шт. Маржа пополнения: 540.0 ₽.',
        status: 'pending',
        expected_impact: '540.00',
        created_at: now,
        tool_calls_used: ['get_stock_level', 'get_sales_trend', 'calculate_reorder_amount'],
      },
      {
        id: recommendations.length + 3,
        product_id: productId,
        store_id: 1,
        action_type: 'price_change',
        recommended_value: '99.9',
        current_price: currentPrice,
        current_stock: 8,
        reasoning: 'Остаток 8 шт, 3 шт истекает через 2 дн. Снижаем цену. Эффект за 30 дней: 120.0 ₽.',
        status: 'pending',
        expected_impact: '120.00',
        created_at: now,
        tool_calls_used: ['get_stock_level', 'get_sales_trend', 'suggest_price'],
      },
    ]
    recommendations = [...created, ...recommendations]
    return created
  },

  async acceptRecommendation(id: number): Promise<Recommendation> {
    return updateStatus(id, 'accepted')
  },

  async rejectRecommendation(id: number): Promise<Recommendation> {
    return updateStatus(id, 'rejected')
  },

  async listUsers(): Promise<UserRecord[]> {
    return [...users]
  },

  async createUser(body: UserCreateRequest): Promise<UserRecord> {
    const next: UserRecord = {
      id: users.length + 1,
      username: body.username.trim().toLowerCase(),
      role: body.role,
      store_id: body.role === 'network_admin' ? null : body.store_id,
      is_active: true,
    }
    users = [...users, next]
    return next
  },

  async updateUser(userId: number, body: UserUpdateRequest): Promise<UserRecord> {
    const index = users.findIndex((row) => row.id === userId)
    if (index < 0) throw new Error('Пользователь не найден')
    const current = users[index]
    const role = body.role ?? current.role
    const updated: UserRecord = {
      ...current,
      role,
      store_id:
        role === 'network_admin'
          ? null
          : 'store_id' in body
            ? body.store_id ?? null
            : current.store_id,
      is_active: body.is_active ?? current.is_active,
    }
    users = users.map((row) => (row.id === userId ? updated : row))
    return updated
  },

  deleteUser(userId: number): void {
    users = users.filter((row) => row.id !== userId)
  },
}
