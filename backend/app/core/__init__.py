"""Ядро конфигурации приложения (SDD, раздел 3.1, модуль core/).

- config.py — pydantic-settings: DATABASE_URL, LLM_*, JWT_SECRET_KEY,
  пароли стартовых пользователей, API_HOST / API_PORT; все настройки в одном месте.
- roles.py / passwords.py — роли, разрешения и хеширование паролей.
"""
