# PriceMaster

**Система агентного динамического ценообразования и складского учёта для малого ритейла.**

LLM-агент анализирует остатки, продажи и внешние факторы (погода, праздники),
формирует рекомендации по ценам, пополнению склада и списаниям. Клиент —
mobile-first PWA: сканирование штрихкодов, приёмка и списание, работа с
рекомендациями. Расчёты выполняет Python, LLM — только выбирает действие и
объясняет решение.

## Стек

| Слой | Технология | Почему |
|---|---|---|
| Язык | Python 3.11 | быстрый старт, экосистема ТЗ |
| Backend | FastAPI + SQLAlchemy 2.0 (async) | async, автодокументация `/docs` |
| БД | PostgreSQL 16 | decimal, `TIMESTAMPTZ`, JSON |
| Миграции | Alembic | версионирование схемы |
| LLM | внешний OpenAI-совместимый API | нет GPU на VPS, смена модели через env |
| Клиент | React + Vite + TypeScript (PWA) | единая кодовая база для ПК и мобилок |
| Сканер | html5-qrcode | камера браузера без нативных сборок |
| Инфраструктура | Docker Compose (db, api, web) | воспроизводимый запуск |
| Тесты | pytest (+ httpx), `tsc -b`, `oxlint` | unit по расчётам, integration по API |

## Быстрый старт

### Всё сразу — Docker

```bash
cp .env.example .env   # заполнить секреты
make dc-up             # docker compose up --build
make create-user USERNAME=admin ROLE=network_admin
```

Пароль запрашивается с клавиатуры и сохраняется только в БД как argon2-хеш.
Для ролей `storekeeper` и `store_admin` добавьте `STORE_ID=1`.
API — http://localhost:8000 (`/docs`), PWA — http://localhost:8080.
Остановка — Ctrl+C; `make dc-down`; полный сброс БД — `docker compose down -v`.

### Локально: API и БД в Docker, фронт из исходников

```bash
make dc-up
make create-user USERNAME=admin ROLE=network_admin
make web-install
make web        # http://localhost:8080, proxy /api → :8000 (останавливает web-контейнер)
```

Нужны Docker, Node.js 20+ и `make` (Windows: Chocolatey, WSL или Git Bash);
Python 3.11+ нужен только для локального ruff/форматирования.

## Команды

```bash
make help             # список целей
make install          # зависимости backend
make db               # только PostgreSQL (для кастомного DATABASE_URL)
make db-down          # остановить PostgreSQL (данные сохраняются)
make seed             # синтетические данные внутри api-контейнера
make create-user      # пользователь в БД внутри api (USERNAME, ROLE, STORE_ID)
make api              # FastAPI локально :8000 (для кастомного DATABASE_URL)
make test             # pytest в Docker (БД доступна как db:5432)
make web-install      # npm install в web/
make web              # Vite :8080 (останавливает web-контейнер)
make web-build        # сборка web/dist
make web-test         # автотесты фронтенда (Vitest)
make web-lint         # линт фронтенда (oxlint)
make dc-up            # все сервисы Docker
make dc-down          # остановить Docker-сервисы
```

Линт и формат: `ruff check .`, `ruff format --check .`. CI — `.github/workflows/ci.yml`.

### Деплой на VPS

`scripts/deploy.ps1` собирает образы локально, закачивает их по `ssh pm-demo`
и пересоздаёт `api`/`web` на VPS **без сборки на сервере**. Текущие теги
читаются из `.env` на VPS и увеличиваются на patch-версию; их можно задать
явно параметрами `-ApiTag` / `-WebTag`. Бэкап `.env` создаётся на сервере
автоматически. Флаг `-RemoveOldImages` удаляет старые теги образов после
успешного деплоя.

```powershell
.\scripts\deploy.ps1
.\scripts\deploy.ps1 -ApiTag v1.0.5 -WebTag v1.0.8 -RemoveOldImages
.\scripts\deploy.ps1 -SkipBuild   # если образы уже собраны
```

## Документация

| Документ | Содержание |
|---|---|
| .env.example | Переменные окружения и секреты |
| docs/SDD.md | проектные контракты, алгоритмы, тестирование |
| docs/agents.md | роль LLM-агента, tools, JSON-контракт, лимиты |
| docs/project-decision.md | принятые решения и обоснования (ADR) |
| docs/TODO.md | план итераций и открытый бэклог |
| docs/BUGS.md | известные дефекты |
