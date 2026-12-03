# Известные дефекты

Только подтверждённые дефекты кода и поведения. Задачи на развитие и
тестовые пробелы — `docs/TODO.md`, обоснования решений —
`docs/project-decision.md`, контракты — `docs/SDD.md`.

**Статусы:** `открыт` — воспроизводится; `в работе` — есть исполнитель;
`исправлен` — закрыт с проверкой.

## Сводка

| ID | Дефект | Приоритет | Статус |
|---|---|---|---|
| BUG-01 | Типы фронтенда не соответствуют backend | P1 | исправлен |
| BUG-02 | `VITE_API_URL` ломает single-origin | P1 | исправлен |
| BUG-03 | Нет эндпоинта алертов | P1 | исправлен |
| BUG-04 | Алёрты теряют товары и имеют неверный тип | P2 | исправлен |
| BUG-05 | Экран выбора магазина недоступен | P2 | исправлен |
| BUG-06 | Истёкший JWT и отсутствие refresh | P1 | исправлен |
| BUG-07 | PWA выглядит рабочей без сети | P2 | исправлен |
| BUG-08 | У `web` нет healthcheck | P2 | исправлен |
| BUG-09 | Небезопасные дефолты секретов | P1 | исправлен |
| BUG-10 | Нет общего лимита запросов и защиты cookie-эндпоинтов | P1 | исправлен |
| BUG-11 | Ключи провайдеров и `X-Request-ID` попадают в логи/ответы | P2 | исправлен |

---

## BUG-01. Типы фронтенда не соответствуют backend

**Где:** `web/src/types/api.ts`.

**Симптом.** Типы `Store`, `Product`, `InventoryItem`, `Recommendation`,
`ApiError` описывают другую схему: `sku`, `barcode`, `brand`, `purchase_price`,
`qty_on_hand`, `reason_code`, статусы `NEW/ACCEPTED/...`. Backend возвращает
`base_cost`, `min_stock`, `quantity`, `batch_date`, `expiry_date`,
`action_type`, `recommended_value`, `reasoning`, `status = pending|accepted|rejected`.

**Влияние.** Экраны нельзя подключить к реальному API без ручных преобразований;
ошибки WMS (`error_code/message/details`) не типизированы.

**Что сделано.** Типы приведены к схемам `backend/app/schemas/`: `StoreOut`,
`ProductOut`, `InventoryOut`, `RecommendationOut`, WMS и аналитика. Денежные
поля (`Decimal`) описаны строками и форматируются на клиенте; объект ошибки —
`{error_code, message, details}`. Поле `tool_calls_used` добавлено в
`Recommendation` (`web/src/types/api.ts`).

---

## BUG-02. `VITE_API_URL` ломает single-origin

**Где:** `web/.env.example`, `web/src/api/client.ts`.

**Симптом.** Пример предлагает `VITE_API_URL=http://localhost:8000`. При
копировании `.env` фронт идёт напрямую на другой origin, а `CORSMiddleware`
не настроен → запросы падают с CORS-ошибкой.

**Влияние.** Локальный запуск по инструкции не работает; ломается D-11
(single-origin).

**Что сделать.** Убрать/опустошить `VITE_API_URL` в примере; для dev
использовать `VITE_API_TARGET` (цель прокси Vite). Либо добавить
`CORSMiddleware` с allowlist, но это противоречит выбранному single-origin.

---

## BUG-03. Нет эндпоинта алертов

**Где:** `backend/app/services/wms.py::alerts`, `backend/app/api/v1/`.

**Симптом.** Сервис `alerts()` считает истекающие партии и остатки ниже
`min_stock`, но роутера нет. `GET /inventory/alerts` отсутствует.

**Влияние.** Dashboard Home не может показать алёрты; решение D-10 не
реализовано.

**Что сделать.** Добавить `GET /inventory/alerts` с `X-Store-ID`, отдавать
результат `wms.alerts()`, покрыть integration-тестом.

---

## BUG-04. Алёрты теряют товары и имеют неверный тип

**Где:** `backend/app/services/wms.py::alerts`.

**Симптом.**
- Аннотация возврата `dict[list[dict]]` неверна, корректно — `dict[str, list[dict]]`.
- `low_stock` строится только по товарам, у которых есть строки в `inventory`.
  Товар с нулевым остатком (нет строк) не попадёт в алёрты, хотя он ниже
  `min_stock`.

**Влияние.** Часть критичных остатков не показывается; статические проверки
типов вводят в заблуждение.

**Что сделать.** Исправить аннотацию; строить `low_stock` по активным товарам
магазина (left join / отдельный запрос), а не только по существующим партиям;
добавить тест на товар без остатков.

---

## BUG-05. Экран выбора магазина недоступен

**Где:** `web/src/App.tsx`, `web/src/screens/StoreSelector.tsx`,
`web/src/components/StoreSelect.tsx`.

**Симптом.** Маршрут `/select-store` открывается только сразу после логина.
Из навигации входа нет; дропдаун в топбаре дублирует выбор магазина.

**Влияние.** Если `storeId` не выбран, приватные запросы уходят без
`X-Store-ID` и получают 400. Пользователь не понимает, как вернуться к выбору.

**Что сделано.** Маршруты прикладных экранов защищены `RequireStore`, поэтому
при `storeId = null` пользователя переводит на `/select-store` вместо запросов
без `X-Store-ID`. После логина и тихого refresh сохранённый магазин
перезаписывается значением из `UserInfo` (для администратора сети — `null`),
поэтому старый выбор не просачивается после F5. Кнопки «Сменить магазин» в
настройках нет по требованию ролевой модели: выбор доступен в топбаре только
`network_admin`.

---

## BUG-06. Истёкший JWT и отсутствие refresh

**Где:** `web/src/stores/authStore.ts`, `web/src/api/client.ts`,
`backend/app/api/v1/auth.py`, `backend/app/core/security.py`.

**Симптом.** После F5 на защищённом экране Requests уходили без `Authorization`
или с истёкшим access-токеном: часть параллельных запросов получала
`401 UNAUTHORIZED`, сессия очищалась, пользователь видел JSON ошибки вместо
карточки товара.

**Причина.** Access-токен хранился только в `sessionStorage`, refresh-токена не
было; при истечении TTL или после перезагрузки без тихого обновления интерсептор
сразу выставлял `sessionExpired`.

**Решение.** Access-токен TTL 15 минут остаётся в `sessionStorage` (D-07);
refresh-токен TTL 30 дней живёт в `HttpOnly; SameSite=Lax; Path=/auth`-cookie
(`Secure` включается через `AUTH_COOKIE_SECURE`). `POST /auth/refresh` выдаёт
новую пару токенов, `POST /auth/logout` очищает cookie. `App` ждёт тихий refresh
до рендера защищённых маршрутов; response-интерсептор при `UNAUTHORIZED` делает
одну попытку refresh и повторяет исходный запрос, а при неудаче переводит на
`/login`.

**Риски.** `Secure` требует HTTPS; access-токен по-прежнему очищается при
закрытии вкладки, но refresh-cookie позволяет восстановить сессию в новой
вкладке того же origin. Отзыв реализован через `users.token_version`: смена
пароля и logout инкрементируют версию, прежние токены отклоняются.

**Тесты.** `test_api.py`: refresh без cookie → 401, валидная cookie → новый
access, access-токен не принимается как refresh, logout удаляет cookie;
`client.test.ts`: refresh и retry, expiry после неудачного refresh, логин не
сбрасывает сессию.

---

## BUG-07. PWA выглядит рабочей без сети

**Где:** service worker (`web/vite.config.ts`), `web/src/screens/AuthScreen.tsx`.

**Симптом.** Service worker кэширует статику, поэтому при выключенном backend
интерфейс рисуется, но API-запросы падают. Баннера «нет связи» нет; на логине
показывается общее «Сервер недоступен».

**Влияние.** На демо выглядит как «приложение живое, но данные не грузятся»;
пользователь не понимает причину.

**Что сделано.** `useNetworkStatus` пингует `GET /health` при старте, фокусе,
событиях online/offline и раз в минуту. При отсутствии связи показывается
баннер, а мутирующие запросы отклоняются интерсептором с внятным сообщением.
`/health` добавлен в прокси Vite и nginx. Service worker в dev отключён
настройкой `vite-plugin-pwa` по умолчанию.

---

## BUG-08. У `web` нет healthcheck

**Где:** `docker-compose.yml`.

**Симптом.** У `db` и `api` healthcheck есть, у `web` — нет; `depends_on`
не отражает готовность API.

**Влияние.** Оркестратор считает `web` готовым раньше, чем API; production-like
compose неполный.

**Что сделано.** Добавлен healthcheck для `web` и `depends_on` на
`api: condition: service_healthy`.

---

## BUG-09. Небезопасные дефолты секретов

**Где:** `backend/app/core/config.py`.

**Симптом.** `JWT_SECRET_KEY` по умолчанию `"FORTUNA812"`, `ACCESS_KEY` —
`"secret"`. Если `.env` не заполнен, приложение стартует с известными секретами.

**Влияние.** Компрометация токенов и входа в прод-окружении.

**Что сделать.** Сделать секреты обязательными (без дефолтов) и падать при
старте, если они не заданы; в `.env.example` оставить только плейсхолдеры.

**Статус.** Исправлено: `JWT_SECRET_KEY` обязателен и валидируется при старте;
пароли пользователей задаются через `python -m backend.create_user` и не
передаются в env; обход валидации через `PRICEMASTER_ALLOW_INSECURE_SECRETS`
удалён; `SameSite=none` запрещён; `ACCESS_KEY` удалён вместе с входом по
мастер-ключу (см. `docs/requirements.md` §5–6).

---

## BUG-10. Нет общего лимита запросов и защиты cookie-эндпоинтов

**Где:** `backend/app/core/rate_limit.py`, `backend/app/api/middleware.py`,
`backend/app/api/v1/auth.py`, `web/nginx.conf`, `docker-compose.yml`.

**Симптом.** Лимитер был только на `/auth/login`; `/auth/refresh`,
`/barcodes/{code}` и особенно `/recommendations/generate` могли вызываться
без ограничения. За nginx IP клиента определялся как IP прокси, а
cookie-эндпоинты не проверяли `Origin`.

**Что сделано.** Добавлен `RateLimitMiddleware` с отдельными квотами для
refresh/generate и общей для остальных маршрутов, 429 + `Retry-After`; nginx
получил `limit_req`, таймаут для generate и security-заголовки.
`TRUST_PROXY_HEADERS` включается в compose, API слушает только
`127.0.0.1:8000`, порт БД не публикуется. `/auth/refresh` и `/auth/logout`
проверяют `Origin` против `ALLOWED_ORIGINS`; `SameSite=none` запрещён.

**Тесты.** `tests/integration/test_security_hardening.py`: квота generate →
429, чужой `Origin` → 403, точное совпадение публичных путей, валидация
`X-Request-ID`.

---

## BUG-11. Ключи провайдеров и `X-Request-ID` попадают в логи/ответы

**Где:** `backend/app/core/logging.py`, `backend/app/api/middleware.py`.

**Симптом.** Маскировка покрывала `sk-*`, но не ключи Groq `gsk_*` и
OpenRouter `sk-or-v1-*`. Заголовок `X-Request-ID` принимался без проверки и
отражался в ответе.

**Что сделано.** Расширены паттерны `safe_error_message`; `X-Request-ID`
проверяется regex `^[A-Za-z0-9._-]{1,128}$`, иначе генерируется UUID.

**Тесты.** `test_safe_error_message_masks_provider_keys`,
`test_request_id_is_validated`.
