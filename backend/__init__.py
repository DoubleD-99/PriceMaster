"""Пакет бэкенда PriceMaster.

Содержит:
- app/   — FastAPI-приложение (структура — SDD, раздел 3.1);
- alembic/ — миграции БД (см. alembic/README.md);
- seed_db.py — скрипт наполнения БД синтетическими данными;
- create_user.py — создание пользователя с паролем из интерактивного ввода.

Пакет (наличие __init__.py) позволяет запускать модули из корня репозитория:
    python -m uvicorn backend.app.main:app --reload
    python -m backend.seed_db
    python -m backend.create_user --username ... --role ... --store-id ...
"""
