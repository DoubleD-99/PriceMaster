# Переменные окружения подтягиваются из .env.
# Активировать venv вручную не нужно и нельзя: каждый рецепт make —
# отдельный процесс, активация не «переживает» его. Поэтому вызываем
# интерпретатор venv напрямую через PY.

.DEFAULT_GOAL := help

-include .env

ifdef OS
PY      ?= .venv\Scripts\python.exe
else
PY      ?= .venv/bin/python
endif
LOG_TAIL ?= 200
LOG_LIMIT ?= 100

.PHONY: help install db db-down api seed create-user test web web-install web-build web-test web-lint dc-up dc-down logs logs-json

define _HELP_MESSAGE
  Available commands:
    help        Show this help
    install     Install dependencies (runtime + dev)
    db          Start PostgreSQL only in Docker (for local development)
    db-down     Stop the PostgreSQL container (data is kept)
    seed        Fill DB with synthetic data (inside api container)
    create-user Create DB user inside api container (USERNAME, ROLE, STORE_ID)
    api         Run FastAPI locally with auto-reload (port 8000)
    test        Run unit + integration tests inside Docker (db:5432)
    web-install Install frontend dependencies (npm install)
    web         Run Vite dev server (port 5173, proxy /api -> :8000)
    web-build   Build frontend static assets (web/dist)
    web-test    Run frontend unit tests (Vitest)
    web-lint    Lint frontend sources (oxlint)
    dc-up       Start all Docker services (db, api, web)
    dc-down     Stop Docker services
    logs        Show last $(LOG_LIMIT) LLM/tool calls as a readable table
    logs-json   Show the same events as raw JSON
endef

help:
	@$(info $(_HELP_MESSAGE))
	@cd .

install: ## Установить зависимости (рантайм + dev)
	$(PY) -m pip install -r requirements-dev.txt

db: ## Поднять только PostgreSQL в Docker (для локальной разработки)
	docker compose up -d db

db-down: ## Остановить контейнер PostgreSQL (данные сохраняются)
	docker compose stop db

api: ## Запустить FastAPI локально с автоперезагрузкой (порт 8000)
	$(PY) -m uvicorn backend.app.main:app --host $(API_HOST) --port $(API_PORT) --reload --no-access-log

seed: ## Заполнить БД синтетическими данными внутри api-контейнера
	docker compose run --rm api python -m backend.seed_db

create-user: ## Создать пользователя в БД внутри api-контейнера (пароль с клавиатуры)
	docker compose run --rm api python -m backend.create_user --username "$(USERNAME)" --role "$(ROLE)" $(if $(STORE_ID),--store-id "$(STORE_ID)",)

test: ## Прогнать unit + integration тесты внутри Docker (БД как db:5432)
	docker compose --profile test run --rm test

web-install: ## Установить зависимости фронтенда (npm install)
	npm --prefix web install

web: ## Vite dev-сервер на :8080 (останавливает web-контейнер, proxy /api -> :8000)
	docker compose stop web
	npm --prefix web run dev -- --port 8080 --strictPort

web-build: ## Собрать статику фронтенда (web/dist)
	npm --prefix web run build

web-test: ## Прогнать автотесты фронтенда (Vitest)
	npm --prefix web test

web-lint: ## Проверить линтером код фронтенда (oxlint)
	npm --prefix web run lint

dc-up: ## Поднять все сервисы в Docker (db, api, web)
	docker compose up --build

dc-down: ## Остановить Docker-сервисы
	docker compose down

logs: ## Показать последние LLM/tool-вызовы в читаемом виде
	docker compose logs --no-log-prefix --tail $(LOG_TAIL) -f api | $(PY) scripts/format_llm_logs.py --limit $(LOG_LIMIT)

logs-json: ## Показать последние LLM/tool-вызовы в сыром JSON
	docker compose logs --no-log-prefix --tail $(LOG_TAIL) -f api | $(PY) scripts/format_llm_logs.py --raw --limit $(LOG_LIMIT)