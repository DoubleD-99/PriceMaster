"""Создание пользователя в БД без паролей в переменных окружения."""

import argparse
import asyncio
import getpass
import sys

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from backend.app.core.passwords import hash_password
from backend.app.core.roles import Role
from backend.app.core.users import (
    MIN_PASSWORD_LENGTH,
    normalize_username,
    validate_role_store,
)
from backend.app.db.session import Base, SessionLocal, engine
from backend.app.models import Store, User


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Создать пользователя PriceMaster")
    parser.add_argument("--username", required=True, help="логин пользователя")
    parser.add_argument(
        "--role",
        required=True,
        choices=[role.value for role in Role],
        help="роль пользователя",
    )
    parser.add_argument(
        "--store-id", type=int, help="ID магазина для storekeeper/store_admin"
    )
    parser.add_argument(
        "--password-stdin",
        action="store_true",
        help="прочитать пароль из stdin вместо интерактивного ввода",
    )
    return parser.parse_args(argv)


def _read_password(password_stdin: bool) -> str:
    if password_stdin:
        password = sys.stdin.readline().rstrip("\r\n")
    else:
        password = getpass.getpass("Пароль: ")
        confirmation = getpass.getpass("Повторите пароль: ")
        if password != confirmation:
            raise ValueError("Пароли не совпадают")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Пароль должен быть не короче {MIN_PASSWORD_LENGTH} символов")
    return password


async def create_user(
    username: str, role: Role, store_id: int | None, password: str
) -> None:
    name = normalize_username(username)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with SessionLocal() as db:
        existing = await db.scalar(
            select(User.id).where(func.lower(User.username) == name)
        )
        if existing is not None:
            raise ValueError(f"Пользователь {name} уже существует")
        if store_id is not None and await db.get(Store, store_id) is None:
            raise ValueError(f"Магазин {store_id} не найден")
        db.add(
            User(
                username=name,
                password_hash=hash_password(password),
                role=role.value,
                store_id=store_id,
                is_active=True,
            )
        )
        await db.commit()


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    try:
        role = Role(args.role)
        validate_role_store(role, args.store_id)
        password = _read_password(args.password_stdin)
        asyncio.run(create_user(args.username, role, args.store_id, password))
    except (ValueError, IntegrityError) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(f"Пользователь {args.username.strip().casefold()} ({role.value}) создан в БД")


if __name__ == "__main__":
    main()
