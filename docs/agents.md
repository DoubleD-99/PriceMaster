# Спецификация LLM-агента

Поведенческий контракт агента: роль, инструменты, формат ответа, лимиты и
жизненный цикл рекомендации. Промпты строятся на основе этого файла.

## 1. Роль агента

Агент — аналитик-советник владельца небольшой розничной сети. На основании
данных БД он формирует рекомендации:

- **изменить цену** — направление и величину выбирает `suggest_price` по максимальной марже;
- **пополнить склад** — рассчитанный объём закупки;
- **списать** — порча или истечение срока.

Агент объясняет решение, но не принимает его за владельца: рекомендация
сохраняется со статусом `pending` и ждёт `accept`/`reject`.

## 2. Критическое правило: никакой арифметики в LLM

**LLM не вычисляет цены, маржу, скидки, объёмы и `expected_impact`.**

Все числа считаются Python-функциями в `backend/app/services/calculations.py`
и передаются агенту через tools. LLM выбирает инструмент, получает готовый
результат и пишет только `reasoning`.

Это обеспечивает:

- корректность (нет «галлюцинаций арифметики»);
- воспроизводимость и покрытие unit-тестами;
- прозрачность: в рекомендации лежит число из Python, а не из модели.

## 3. Инструменты (Tools)

Реестр — `backend/app/services/ai/tools.py`, декоратор `@tool`. Все
зарегистрированные инструменты доступны Python; LLM получает только
`AGENT_TOOLS` (5 инструментов), чтобы не платить токенами за лишние схемы
и вызовы. `check_external_factors` и `calculate_margin_impact` остаются в
реестре для Python-fallback, но скрыты от модели.
Все инструменты **read-only**, принимают `store_id` и фильтруют данные по
магазину. Аргументы описаны Pydantic-моделями (ADR-03). Поля `product_id`,
`store_id`, `date` и `new_price` в JSON Schema помечены необязательными:
агент подставляет их из текущего анализа (принудительно перезаписывает
`product_id`/`store_id`/`new_price`), поэтому модель не может уйти в другой
магазин или подставить свою цену.

| Tool | Аргументы | Возвращает |
|---|---|---|
| `get_stock_level` | `product_id`, `store_id` | `total_quantity`, `batches[]` (`quantity`, `batch_date`, `expiry_date`, `days_to_expiry`), `min_days_to_expiry` |
| `get_sales_trend` | `product_id`, `store_id`, `days=30` | `total_sold`, `avg_daily_sales`, `trend` (`rising`/`falling`/`flat`/`no_data`), `change_pct` |
| `check_external_factors` (скрыт от LLM) | `store_id`, `date` (`YYYY-MM-DD`) | `weather_condition`, `is_holiday`, `demand_multiplier`, `available` |
| `calculate_reorder_amount` | `product_id`, `store_id` | `reorder_amount`, `current_stock`, `min_stock`, `avg_daily_sales`, `avg_daily_window_days`, `shelf_life_days`, `replenishment_days`, `lead_time_days`, `horizon_demand`, `target_stock`, `pack_size`, `packs`, `expected_impact` |
| `suggest_price` | `product_id`, `store_id` | `best_price`, `best_impact`, `base_cost`, `current_price`, `avg_daily_sales`, `demand_multiplier`, `total_stock`, `at_risk_quantity`, `candidates[]` |
| `calculate_margin_impact` (скрыт от LLM) | `product_id`, `store_id`, `new_price` | `base_cost`, `current_price`, `new_price`, `forecast_sales`, `total_stock`, `at_risk_quantity`, `expected_impact` |
| `calculate_write_off_impact` | `product_id`, `store_id` | `expired_quantity`, `expired_batches[]`, `unit_cost`, `expected_impact` |

Ошибки инструментов возвращаются словарём `{error_code, message}` и попадают
в контекст LLM: `TOOL_NOT_ALLOWED`, `TOOL_BAD_ARGUMENTS`, `TOOL_TIMEOUT`,
`PRODUCT_NOT_FOUND`, `PRICE_NOT_FOUND`, `BAD_DATE`.

## 4. Формат ответа агента

Финальный ответ — строгий JSON, валидируемый
`AIRecommendationResponse` (`backend/app/schemas/ai.py`, SDD §6.1). Модель
предлагает действия; `reasoning` и `expected_impact` заполняет система:

```json
{
  "actions": [
    {"action_type": "write_off", "recommended_value": 4},
    {"action_type": "reorder", "recommended_value": 12},
    {"action_type": "price_change", "recommended_value": 99.9}
  ],
  "tool_calls_used": [
    "get_stock_level",
    "get_sales_trend",
    "calculate_reorder_amount",
    "calculate_write_off_impact",
    "suggest_price",
    "calculate_margin_impact"
  ]
}
```

Правила:

| Поле | Требование |
|---|---|
| `actions` | до 3 действий на товар, без повторов `action_type`; пустой массив, если делать нечего |
| `action_type` | `price_change` \| `reorder` \| `write_off` |
| `recommended_value` | числом: `best_price` из `suggest_price`, объём закупки или списания из tools; деньги — 1 знак после запятой |
| `reasoning` | формируется в Python из факторов tools: факт, действие, понятное пояснение без формул и итогового эффекта; ≤ 500 символов |
| `expected_impact` | из tools: `margin_impact` для цены, `(current_price − base_cost) × reorder_amount` для `reorder`, убыток по себестоимости для `write_off` |
| `tool_calls_used` | заполняется парсером фактическими вызовами, не памятью LLM |

Действия не исключают друг друга: просроченные партии списываются, дефицит
пополняется, а цена меняется отдельно. Направление цены определяет
`suggest_price`: он перебирает кандидатов и выбирает максимум маржи с учётом
спроса и риска истечения. Если `best_price` равен текущей цене, действие
не сохраняется; `write_off` только для уже просроченных партий.

`expected_impact` цены учитывает не только маржу, но и списание партий, которые
истекают в горизонте прогноза: скидка может быть выгодной, даже если маржа на
проданную единицу меньше. Отрицательный эффект показывается как убыток, а не
прикрывается текстом об «успешном повышении».

Парсер `parse_recommendation` терпим к markdown-обёртке ```` ```json ````.
Числовые поля, пришедшие объектами tools, приводит к числу и округляет деньги
до 1 знака; `reasoning` длиннее 500 символов обрезает. Битый JSON или
остальные невалидные поля запускают repair-retry: модели отправляется ошибка
валидации и требование вернуть только JSON.

## 5. Цикл Tool Calling

Диаграмма: `docs/diagrams/ai_tool_calling_loop.md`.

1. Системный промпт + короткое user-сообщение (товар, `store_id`, дата) → LLM
   с компактной whitelist из 5 инструментов.
2. Модель вызывает независимые `get_stock_level`, `get_sales_trend`,
   `calculate_reorder_amount`, `calculate_write_off_impact`, `suggest_price`
   одним блоком. `calculate_margin_impact` считает Python-fallback после
   финального ответа. Результаты в историю LLM попадают проекцией ключевых
   полей, а полный ответ остаётся в `facts`.
3. На последней итерации tools не передаются; если модель всё же вернёт
   `tool_calls`, они игнорируются, а берётся только текст финального JSON.
4. Ответ парсится и валидируется; при ошибке — до 3 попыток парсинга
   (2 дополнительных запроса с коротким repair-промптом без tools).
5. `tool_calls_used` перезаписывается фактическим списком вызовов, включая
   fallback-вызовы `suggest_price`/`calculate_margin_impact`.

Независимые tools выполняются параллельно в отдельных сессиях БД (до 5
одновременно). Повторные вызовы одного инструмента хранятся все; для цены
берётся результат с совпадающей `new_price`.

Лимиты: `MAX_TOOL_ITERATIONS = 8`, `TOOL_TIMEOUT_SECONDS = 10`,
`MAX_REPAIR_ATTEMPTS = 2`, `LLM_TIMEOUT_SECONDS = 60`,
`LLM_TOTAL_TIMEOUT_SECONDS = 180`, `LLM_MAX_RETRIES = 3`.
Сетевые ошибки и 5xx LLM повторяет клиент; битый JSON не вызывает сетевой retry.
`429` провайдера отдаётся как `503 LLM_RATE_LIMITED`, другие ошибки API — как
`502 LLM_ERROR`.

Вызовы пишутся в stdout API JSON-строками с `timestamp`, `level`, `logger`,
`message`, `request_id`; `make logs` показывает читаемую таблицу вызовов,
`make logs-json` — те же события в сыром JSON. По умолчанию берутся последние
200 строк контейнера и выводятся не более 100 событий; лимиты меняются через
`make logs LOG_TAIL=500 LOG_LIMIT=0` (`0` — без лимита), access-log uvicorn
отключён.

`llm_call` (этап, статус,
длительность, токены, `error_code`), `tool_call` (имя, аргументы, результат,
длительность, `error_code`), `llm_analysis` и `recommendation_error`.
`request_id` приходит из `X-Request-ID` и связывает записи одного запроса;
полные промпты и ключи не логируются, текст ошибок проходит `safe_error_message`
(маскирует `gsk_*`, `sk-or-v1-*`, `sk-*`, `Bearer` и `api_key`). Для Groq с
`openai/gpt-oss-*` запросы идут с `reasoning_effort=low` и
`include_reasoning=false`, чтобы не платить за длинные рассуждения модели. Превышение итераций — `RuntimeError`; таймаут инструмента —
`TOOL_TIMEOUT` в результате.

## 6. Жизненный цикл рекомендации

1. **Триггер.** Кнопка «Анализ» (`POST /recommendations/generate`) или событие
   `quantity < min_stock`, `expiry_date < 3 дней`.
2. **Кандидаты.** Pipeline отбирает товары по алертам (истекающий срок,
   остаток ниже `min_stock`); направление цены решает `suggest_price`, а не
   сам факт истечения.
3. **Анализ.** Для каждого кандидата агент вызывает tools и получает готовые
   числа.
4. **Сохранение.** Каждое действие пишется отдельной строкой в
   `price_recommendations` со статусом `pending`; пустой `actions` означает
   «ничего не менять» и не создаёт записей.
5. **Решение владельца.**
   - `accept`: для `price_change` обновляется цена в `store_products` и
     создаётся запись в `price_history` с `recommendation_id`; для `reorder` и
     `write_off` меняется только статус (D-08).
   - `reject`: статус `rejected` без изменения цены (D-09).
6. **Повторный анализ.** Пакетный `generate` пропускает товары, по которым в
   магазине уже есть `pending`-рекомендации, и берёт следующих кандидатов по
   `id` до нужного числа успешных результатов; целевой анализ по `product_id`
   доступен всегда. Учёт отклонённых как сигнала для другой формы рекомендации —
   **план** (см. `docs/TODO.md`).

## 7. Текущее состояние и план

**Реализовано:**

- 7 инструментов в реестре, 5 доступны LLM через `AGENT_TOOLS`;
- цикл tool calling и repair-retry в `agent.py`;
- Pydantic-схема ответа с набором действий и парсер;
- unit-тесты инструментов, расчётов и цикла агента;
- `POST /recommendations/generate` с базовым pipeline по алертам;
- `GET /recommendations`, `accept`, `reject` (D-08/D-09);
- интеграционный тест «API → агент» с моком LLM (B-04).

**Не реализовано:**

- учёт отклонённых рекомендаций;
- расширенный pipeline кандидатов (высокий спрос/низкий остаток).

## 8. Тесты

- `tests/unit/test_ai_tools.py` — аргументы, whitelist, timeout, ошибки данных.
- `tests/unit/test_calculations.py` — формулы и округление.
- `tests/unit/test_agent.py` — цикл, парсер, repair-retry, мок LLM.
- `tests/integration/test_recommendations_api.py` — API → агент с `mock_llm`;
- `tests/conftest.py` — autouse `no_real_llm`: тесты не ходят в сеть.

## 9. Системный промпт и безопасность AI-модуля

- **Системный промпт** — `backend/app/services/ai/prompts.py` (правила и триггеры вызова — §2, §6).
- **Безопасность:** инструменты read-only (§3); запись цены только через `POST /recommendations/{id}/accept`, никогда из tools.
