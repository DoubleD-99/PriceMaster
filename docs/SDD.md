# Software Design Document (SDD)

## 1. Введение

### 1.1. Назначение и карта документов

SDD описывает проектные решения, контракты и алгоритмы, которых нет в коде явно.

### 1.2. Область действия

- контракты AI-модуля и расчётов;
- FIFO-логика WMS и изоляция магазинов;
- неочевидные решения фронтенда (хранение токена, сканер, offline);
- индексы и ограничения БД;
- тестирование.

## 2. Общая архитектура

### 2.1. Архитектурный стиль

Модульный монолит; бизнес-логика в `services` не зависит от HTTP.

### 2.2. Диаграммы

- `docs/diagrams/ai_tool_calling_loop.md` — цикл tool calling.
- `docs/diagrams/warehouse_movement.md` — приёмка и списание.
- `docs/diagrams/multistore_context.md` — изоляция магазинов.

## 3. Детальное проектирование Backend

### 3.1. Структура слоёв

Актуальное дерево — `backend/app/`. Правила разделения:

- `api/` — маршрутизация, зависимости, HTTP-ошибки; SQL в роутерах запрещён.
  Исключение — `auth.py` и `users.py`: работа с cookie, rate-limit и учётными
  записями переплетена с HTTP, поэтому сессия БД используется прямо там;
- `services/` — бизнес-логика и запросы к БД, без HTTP. Отсутствие записи
  сервис возвращает как `None`, а 404 в формате §6.2 формирует роутер;
- `models/` — SQLAlchemy-модели, `schemas/` — Pydantic-схемы;
- `core/` — конфигурация и безопасность, `db/` — сессия и `Base`.

Транзакции: сервис делает `flush()`, `commit()` вызывает роутер после
успешного возврата сервиса (WMS, рекомендации).

### 3.2. Модуль AI-агента

Описан в `docs/agents.md` (роль, инструменты, системный промпт, лимиты, жизненный цикл, безопасность). Контракт ответа `AIRecommendationResponse` — §6.1.

### 3.3. WMS: управление партиями (FIFO)

При списании выбираются партии с наименьшим `expiry_date`, затем `batch_date`:

```sql
SELECT id, quantity FROM inventory
WHERE product_id = :pid AND store_id = :sid AND quantity > 0
ORDER BY expiry_date ASC, batch_date ASC;
```

Списание продолжается по следующим партиям, пока не набрано нужное количество.
Нехватка остатка — ошибка `WMS_INSUFFICIENT_STOCK` в формате §6.2.

### 3.4. Мультитенантность и безопасность

- Учётные данные живут только в `users`: `python -m backend.create_user`
  или экран «Пользователи» (`network_admin`) сохраняют argon2-хеш; seed
  сохраняет существующих пользователей, восстанавливает привязки к магазинам и
  гарантирует наличие активного `network_admin`.
- `TenantMiddleware` проверяет JWT и согласует `X-Store-ID` со списком
  магазинов токена; чужой магазин → 403.
- Все запросы к транзакционным таблицам фильтруются по `store_id`, кроме
  явно запрошенной аналитики `scope=all`; она фильтруется по `store_ids` JWT.
  `scope=all` дополнительно требует роль `network_admin` → иначе 403
  `SCOPE_FORBIDDEN`.
- Роли: `storekeeper` (просмотр), `store_admin` (анализ и решения в своём
  магазине), `network_admin` (все права, включая выбор магазина и `scope=all`).
  Права проверяются `require_permission` в dependency роутеров → 403
  `ROLE_FORBIDDEN`.
- JWT payload: `{ "sub": user_id, "username": "...", "role": "store_admin", "store_id": 1, "store_ids": [1, 2], "type": "access" | "refresh", "jti": ..., "ver": 0, "iss": "pricemaster", "aud": "pricemaster-api", "iat": ..., "exp": ... }`.
  Access-токен живёт 15 минут и уходит в `Authorization`; refresh-токен живёт
  30 дней, хранится в HttpOnly-cookie `Path=/auth` и обновляется через
  `POST /auth/refresh`. `decode_access_token` отклоняет refresh-токен. `ver`
  сверяется с `users.token_version` в зависимостях; смена пароля и logout
  инкрементируют версию и отзывают прежние токены. `iss`/`aud` проверяются при
  декодировании; `SameSite` cookie — только `lax` или `strict`.
- `RateLimitMiddleware` ограничивает частоту запросов по IP: отдельные квоты
  для `/auth/refresh` и `/recommendations/generate`, общая — для остальных
  маршрутов; `/auth/login` использует `login_limiter`. При превышении — 429
  `RATE_LIMITED` и заголовок `Retry-After`. Cookie-эндпоинты дополнительно
  сверяют `Origin` со списком `ALLOWED_ORIGINS`.

### 3.5. Аналитика продаж

Агрегация читает `sales_history`, соединяя его с `products` для категории и
себестоимости. Один ряд `sales_history` считается одной продажей; отдельной
таблицы чеков нет, поэтому `sales_count` — число строк, а `average_check` —
`выручка / sales_count`.

```text
revenue = SUM(quantity_sold × sale_price)
profit  = SUM(quantity_sold × (sale_price − base_cost))
```

`base_cost` — текущая себестоимость товара, а не закупочная цена на дату
продажи; прибыль аналитики — валовая оценка по текущим данным каталога.
Результат группируется по дням (`sale_date` в UTC), товарам и категориям;
фильтры товара и категории действуют одновременно.

Заголовок `X-Store-ID` обязателен всегда: при `scope=store` он задаёт единственный
магазин, при `scope=all` агрегация выполняется по всем магазинам токена и только
для роли `network_admin` (§3.4).
Пресеты периода на клиенте — скользящие интервалы, заканчивающиеся сегодня:
день — 1 день, неделя — 7, месяц — 30, квартал — 90, полгода — 180, год — 365 дней.
Ручной выбор дат перекрывает пресет.

## 4. Детальное проектирование Frontend (PWA)

### 4.1. Управление состоянием

- `useAuthStore` — access-токен и `user_info` (роль, `store_id`, `store_ids`) в
  `sessionStorage` (D-07); refresh-токен — HttpOnly-cookie. При старте `App`
  делает тихий `POST /auth/refresh` и ждёт ответа до рендера защищённых
  маршрутов. Response-интерсептор при 401 с `error_code=UNAUTHORIZED` один раз
  обновляет токен и повторяет запрос; если refresh не удался, очищает токен и
  выставляет `sessionExpired`, а `RequireAuth` переводит на `/login`. Ошибки
  входа (`INVALID_CREDENTIALS`) сессию не сбрасывают; «Выйти» вызывает
  `POST /auth/logout`.
- `useStoreContext` — выбранный `store_id` в `localStorage`; при смене `Layout`
  перемонтирует `<Outlet>`, и экраны заново запрашивают данные. Для кладовщика и
  администратора магазина `store_id` принудительно берётся из `user_info`;
  селектор и `/select-store` доступны только `network_admin`.
- После входа администратор сети с невыбранным магазином открывает
  `/select-store`, остальные — `/dashboard`; `/` перенаправляет на `/dashboard`.
- Настройки показывают профиль с названием магазина и форму смены пароля
  (`POST /auth/password`); смены магазина на экране нет. Отдельный экран
  «Пользователи» (`/users`, только `network_admin`) управляет учётными записями:
  создание, блокировка, удаление, смена роли/магазина.
- `useNetworkStore` — результат health-пинга; не persist между сессиями.
- Рекомендации — серверное состояние; не persist в Zustand.

### 4.2. Интеграция сканера штрихкодов

- Сканирование — `html5-qrcode` в браузере; область захвата — широкий
  прямоугольник (до 520×220 px, размер зависит от ширины экрана), а не квадрат,
  чтобы уверенно читать длинные 1D-штрихкоды.
- После успешного скана — `GET /barcodes/{code}` и переход в карточку/форму.
- Повторные срабатывания блокируются на 2 секунды.
- Если камера недоступна — ручной ввод ШК.

### 4.3. Offline-стратегия

- Статические ассеты — Cache First.
- API — Network First; при отсутствии сети показывать ошибку или кэш справочников.
- Manifest: `display: standalone`, `theme_color`, иконки 192×192 и 512×512.
- Баннер при потере связи, health-пинг `/health` и блокировка мутаций
  реализованы в PWA; кэшируются только статические ассеты, данные API не
  кэшируются.
- SPA-оболочка отдаётся с `Vary: Accept` и без кэша: у страницы и GET-эндпоинта
  может совпадать путь (например `/recommendations`), и браузерный кэш не должен
  подменять JSON закэшированным `index.html`.

## 5. База данных: детали реализации

### 5.1. Индексы

Есть:

- `barcodes.code` — уникальный;
- `inventory(store_id)`, `inventory(product_id)`, `inventory(batch_date)`;
- `sales_history(store_id)`, `sales_history(product_id)`, `sales_history(sale_date)`;
- `price_history(store_id)`, `price_history(product_id)`, `price_history(changed_at)`;
- `external_factors(store_id)`, `external_factors(date)`,
  `external_factors(store_id, date)`;
- `price_recommendations(store_id)`, `price_recommendations(store_id, status)`,
  `price_recommendations(created_at)`.

Последняя группа добавлена миграцией `a7b8c9d0e1f2` — B-12 закрыт.

### 5.2. Ограничения целостности

- `CHECK (inventory.quantity >= 0)`.
- FK на `products` и `stores` — `ON DELETE RESTRICT`.
- `price_history.recommendation_id` — nullable FK.

## 6. Интерфейсы и контракты

### 6.1. Контракт AI-рекомендации

```python
class AIAction(BaseModel):
    action_type: Literal["price_change", "reorder", "write_off"]
    recommended_value: float
    reasoning: str = ""
    expected_impact: float = 0.0


class AIRecommendationResponse(BaseModel):
    actions: list[AIAction] = Field(default_factory=list, max_length=3)
    tool_calls_used: list[str] = Field(default_factory=list)
```

Модель присылает `action_type` и `recommended_value`; `reasoning` и
`expected_impact` заполняет `services/ai/agent.py` из результатов tools. Парсер
там же; `confidence` не используется.

### 6.2. Формат ошибок API

```json
{
  "error_code": "WMS_INSUFFICIENT_STOCK",
  "message": "Недостаточно товара в партии №123",
  "details": {"requested": 10, "available": 5, "batch_id": 123}
}
```

WMS-ошибки формируются `services/wms.py`; остальные ошибки (включая 422) —
`backend/app/api/errors.py`. Обработчики подключены в `backend/app/main.py` —
B-08 закрыт.

### 6.3. Расчёт ожидаемого эффекта

`expected_impact` считается только Python-функцией
`calculations.margin_impact`:

```text
forecast_sales  = avg_daily_sales × demand_multiplier × FORECAST_DAYS
sold_current    = min(forecast_sales, total_stock)
sold_new        = min(forecast_sales × (current_price / new_price)², total_stock)
at_risk         = остаток партий со сроком 0..FORECAST_DAYS дней
write_off_base  = max(0, at_risk − min(sold_current, at_risk))
write_off_new   = max(0, at_risk − min(sold_new, at_risk))
profit_current  = (current_price − base_cost) × sold_current − write_off_base × base_cost
profit_new      = (new_price − base_cost) × sold_new − write_off_new × base_cost
expected_impact = profit_new − profit_current
```

Скидка увеличивает объём продаж в квадрате обратного отношения цен
(эластичность спроса = 2): часть партии, которая иначе ушла бы в списание,
продаётся по новой цене. Если данных об остатках нет, используется упрощённая разница маржи
на одинаковом прогнозе продаж. `FORECAST_DAYS = 30`, `LEAD_TIME_DAYS = 3`. В
рекомендацию попадает готовое число.

Цена выбирается отдельной функцией `suggest_price`: она перебирает кандидатов
`current_price × {1.20 … 0.60}`, `base_cost` и `base_cost × 0.8`, для каждого
считает `expected_impact` по формуле выше и берёт максимум (при равенстве —
более высокую цену). LLM обязана использовать `best_price`; сервер перезаписывает
присланную моделью цену, даже если модель предложила свою.

Для `reorder` горизонт пополнения — `LEAD_TIME_DAYS` (срок поставки, 3 дня):
объём покрывает спрос за время до следующей поставки плюс страховой запас —
`ceil(avg_daily_sales × LEAD_TIME_DAYS + min_stock − current_stock)` с округлением
вверх до кратного `products.pack_size`. Эффект считается в
`calculate_reorder_amount` как `(current_price − base_cost) × reorder_amount`,
для `write_off` — в `calculate_write_off_impact` как
`−expired_quantity × base_cost`. LLM эти числа не вычисляет и не пишет формулы
в `reasoning`.

В синтетическом каталоге `min_stock` выводится из срока годности:
`max(5, ceil(shelf_life_days / 5))`. Для скоропорта это минимум 5 шт, для
бакалеи и напитков — до 73 шт: чем дольше товар может храниться, тем больше
страховой запас можно держать без риска списания. Интенсивность продаж в seed
задаётся отдельным
`demand_weight`, поэтому тренды и сценарии агента не меняются при правках
минимального остатка.

### 6.4. Контракт рекомендаций

| Метод | Путь | Тело / query | Ответ |
|---|---|---|---|
| POST | `/recommendations/generate` | `{product_id?: int, limit?: int}` | `RecommendationOut[]` |
| GET | `/recommendations` | `status?: pending\|accepted\|rejected` | `RecommendationOut[]` |
| POST | `/recommendations/{id}/accept` | — | `RecommendationOut` |
| POST | `/recommendations/{id}/reject` | — | `RecommendationOut` |

`RecommendationOut`: `id`, `product_id`, `store_id`, `action_type`,
`recommended_value`, `reasoning`, `status`, `expected_impact`, `created_at`,
`tool_calls_used` (только для строк, созданных в текущем запросе).
`action_type` — `price_change | reorder | write_off`; `status` —
`pending | accepted | rejected`. Один анализ может создать несколько строк на
товар — по строке на действие.

`generate` без `product_id` берёт кандидатов из алертов (истекающий срок,
остаток ниже `min_stock`), пропускает товары с уже существующими
`pending`-рекомендациями, сортирует по `id` и анализирует до `limit`
успешных результатов (ошибка анализа одного кандидата не блокирует остальных);
пустой `actions` («ничего не менять») записей не создаёт.
Целевой анализ по `product_id` выполняется всегда. Ошибки — §6.2:
`PRODUCT_NOT_FOUND` 404, `RECOMMENDATION_NOT_FOUND` 404,
`RECOMMENDATION_ALREADY_PROCESSED` 409, `STORE_PRODUCT_NOT_FOUND` 404,
`LLM_NOT_CONFIGURED` 503, `LLM_INVALID_RESPONSE` 502, `LLM_ERROR` 502.

### 6.5. Контракт алертов

`GET /inventory/alerts` возвращает `InventoryAlertsOut`:

```json
{
  "expiring_soon": [
    {"product_id": 1, "batch_id": 10, "expiry_date": "2026-11-15", "days_left": 2}
  ],
  "low_stock": [
    {"product_id": 2, "quantity": 4, "min_stock": 5}
  ]
}
```

Требуется JWT + `X-Store-ID`; данные только выбранного магазина.

### 6.6. Контракт аналитики

| Метод | Путь | Query | Ответ |
|---|---|---|---|
| GET | `/analytics/sales` | `scope?: store\|all`, `date_from?`, `date_to?`, `product_id?`, `category?` | `SalesAnalyticsOut` |

`SalesAnalyticsOut` содержит `summary` (`total_revenue`, `total_profit`,
`total_quantity`, `sales_count`, `average_check`), массивы `by_day`,
`by_product` и `by_category`. Строки группировок несут `revenue`, `profit`,
`quantity`, `sales_count`, `average_check`; `by_product` и `by_category`
дополнительно содержат `category`. Даты в `date_from`/`date_to` включительные,
`YYYY-MM-DD`; `date_from > date_to` — ошибка `INVALID_DATE_RANGE` 400 (§6.2).
Требуется JWT и `X-Store-ID` из списка магазинов токена.

### 6.7. Контракт аутентификации и ролей

| Метод | Путь | Тело | Ответ |
|---|---|---|---|
| POST | `/auth/login` | `{username: str, password: str}` | `TokenResponse` |
| POST | `/auth/refresh` | — (refresh-cookie) | `TokenResponse` |
| POST | `/auth/password` | `{current_password: str, new_password: str}` | `{"status": "ok"}` |
| POST | `/auth/logout` | — | `{"status": "ok"}` |

`TokenResponse`: `token` и `user_info` (`user_id`, `username`, `role`,
`store_id`, `store_ids`). Пароль текущего пользователя меняется через
`/auth/password`; новый пароль — не меньше 8 символов. Пароли хранятся
argon2-хешами (`backend/app/core/passwords.py`). Веб-клиент передаёт пароль в
виде `b64:<base64 UTF-8>`; сервер декодирует префикс перед хешированием и
проверкой, CLI продолжает работать с обычной строкой пароля.

Ошибки: неверные логин/пароль или неактивный пользователь —
`INVALID_CREDENTIALS` 401; слишком много попыток входа — `RATE_LIMITED` 429 с
`Retry-After`; чужой `Origin` на refresh/logout — `CSRF_FORBIDDEN` 403;
неверный текущий пароль — `INVALID_CURRENT_PASSWORD` 400;
недостаточно прав — `ROLE_FORBIDDEN` 403 с `details.permission`; `scope=all`
без роли `network_admin` — `SCOPE_FORBIDDEN` 403.

## 7. Стратегия тестирования

### 7.1. Unit-тесты

- `tests/unit/test_calculations.py` — формулы маржи, скидки, reorder, `expected_impact`.
- `tests/unit/test_external_factors.py` — погода, праздники, `demand_multiplier`.
- `tests/unit/test_ai_tools.py` — инструменты, whitelist, timeout, ошибки аргументов.
- `tests/unit/test_agent.py` — парсер, tool-loop, repair-retry, мок LLM.
- `tests/unit/test_api_contract.py` — наличие путей и полей контрактов §6.4–6.7.

### 7.2. Integration-тесты

`tests/integration/test_api.py`: авторизация, изоляция магазинов, справочники,
приёмка, списание FIFO, поиск по ШК. `tests/integration/test_analytics_api.py`:
выручка, прибыль, фильтры категории и дат, `scope=all`.
`tests/integration/test_recommendations_api.py`: алерты, generate, list, accept,
reject, сквозной сценарий «API → агент» с `mock_llm`.
`tests/integration/test_roles_api.py`: права ролей, привязка магазина, смена пароля.

### 7.3. E2E и ручная проверка

- «Золотой сценарий»: сканирование → приёмка → алёрт → рекомендация → принятие → график.
- Проверка PWA на iOS Safari и Android Chrome.
- Проверка offline-режима в DevTools.

## 8. Риски и митигация

| Риск | Вероятность | Влияние | Митигация |
|---|---|---|---|
| LLM возвращает невалидный JSON | Высокая | Среднее | 3 repair-запроса, строгий Pydantic-парсер с `FiniteFloat` |
| Медленный ответ LLM | Средняя | Высокое | Общий бюджет `LLM_TOTAL_TIMEOUT_SECONDS`, параллельные tools, скелетоны на фронте |
| Утечка данных между магазинами | Низкая | Критическое | Middleware-изоляция, integration-тесты, фильтрация по `store_id` |
| Камера не работает в PWA | Средняя | Среднее | Ручной ввод ШК как fallback |
| Модель считает числа сама | Средняя | Высокое | Промпт, `expected_impact` только из tools, аудит `tool_calls_used` |
