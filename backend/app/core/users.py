"""Общие правила работы с пользователями."""

from backend.app.core.roles import Role

NETWORK_ADMIN_USERNAME = "network_admin"
MIN_PASSWORD_LENGTH = 8


def normalize_username(username: str) -> str:
    name = username.strip().casefold()
    if not name:
        raise ValueError("Логин не может быть пустым")
    return name


def validate_role_store(role: Role, store_id: int | None) -> None:
    if role is Role.NETWORK_ADMIN:
        if store_id is not None:
            raise ValueError("network_admin не привязывается к магазину")
    elif store_id is None:
        raise ValueError(f"Для роли {role.value} нужен ID магазина")
