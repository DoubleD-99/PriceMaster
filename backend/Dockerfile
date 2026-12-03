# Образ для сервисов api и test. Сборка: docker compose build api
FROM python:3.11-slim AS base

# Рабочая папка и PYTHONPATH: контекст сборки — корень репозитория,
# чтобы были доступны пакеты backend (см. docker-compose.yml).
WORKDIR /app

# Общие зависимости рантайма
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Исходники проекта
COPY . .
EXPOSE 8000

FROM base AS test

COPY requirements-dev.txt .
RUN pip install --no-cache-dir -r requirements-dev.txt
CMD ["python", "-m", "pytest", "-q"]

FROM base AS api

# API слушает порт 8000
# Запуск FastAPI: перед стартом применяются миграции схемы (alembic upgrade
# head), затем uvicorn. Seed и пользователи — вручную:
# docker compose run --rm api python -m backend.seed_db
# docker compose run --rm api python -m backend.create_user --username ... --role ...
CMD ["sh", "-c", "python -m alembic -c backend/alembic.ini upgrade head && exec python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --no-access-log"]
