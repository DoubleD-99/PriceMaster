"""JWT-аутентификация (SDD, раздел 3.4, Приложение A, раздел 11).

- create_access_token / create_refresh_token — HS256-токены с claim `type`,
  `ver`, `iss` и `aud`;
- decode_access_token / decode_refresh_token — проверка подписи, срока жизни,
  типа, issuer/audience и версии; при любой ошибке — AuthError (401).

Секрет — settings.JWT_SECRET_KEY (никогда не коммитится, см. .env.example).
Вход — логин и пароль пользователя из таблицы users через POST /auth/login,
обновление — POST /auth/refresh с refresh-токеном в HttpOnly-cookie.
"""

import uuid
from datetime import UTC, datetime, timedelta

import jwt

from backend.app.core.config import settings
from backend.app.core.roles import Role

ALGORITHM = "HS256"
ACCESS_TOKEN_TYPE = "access"
REFRESH_TOKEN_TYPE = "refresh"
TOKEN_ISSUER = "pricemaster"
TOKEN_AUDIENCE = "pricemaster-api"


class AuthError(Exception):
    """Невалидный или отсутствующий JWT (в роутерах -> 401)."""


class TokenPayload:
    """Декодированный payload токена."""

    __slots__ = (
        "role",
        "store_id",
        "store_ids",
        "token_version",
        "user_id",
        "username",
    )

    def __init__(
        self,
        user_id: int,
        username: str,
        role: Role,
        store_id: int | None,
        store_ids: list[int],
        token_version: int,
    ) -> None:
        self.user_id = user_id
        self.username = username
        self.role = role
        self.store_id = store_id
        self.store_ids = store_ids
        self.token_version = token_version


def _create_token(
    user_id: int,
    username: str,
    role: Role,
    store_id: int | None,
    store_ids: list[int],
    token_type: str,
    ttl: timedelta,
    token_version: int,
) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "username": username,
        "role": role.value,
        "store_id": store_id,
        "store_ids": store_ids,
        "type": token_type,
        "jti": uuid.uuid4().hex,
        "ver": token_version,
        "iat": now,
        "exp": now + ttl,
        "iss": TOKEN_ISSUER,
        "aud": TOKEN_AUDIENCE,
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=ALGORITHM)


def _decode_token(token: str, expected_type: str) -> TokenPayload:
    try:
        data = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[ALGORITHM],
            issuer=TOKEN_ISSUER,
            audience=TOKEN_AUDIENCE,
            options={"require": ["exp", "iat", "sub", "type", "ver", "iss", "aud"]},
        )
        if data.get("type") != expected_type:
            raise ValueError("wrong token type")
        user_id = int(data["sub"])
        username = str(data["username"])
        role = Role(data["role"])
        raw_store_id = data.get("store_id")
        store_id = int(raw_store_id) if raw_store_id is not None else None
        store_ids = [int(s) for s in data.get("store_ids", [])]
        token_version = int(data["ver"])
    except (jwt.PyJWTError, KeyError, ValueError, TypeError) as exc:
        raise AuthError("Невалидный или просроченный токен") from exc
    return TokenPayload(
        user_id=user_id,
        username=username,
        role=role,
        store_id=store_id,
        store_ids=store_ids,
        token_version=token_version,
    )


def create_access_token(
    user_id: int,
    username: str,
    role: Role,
    store_id: int | None,
    store_ids: list[int],
    token_version: int = 0,
) -> str:
    """Выдать access-токен с коротким TTL."""
    return _create_token(
        user_id,
        username,
        role,
        store_id,
        store_ids,
        ACCESS_TOKEN_TYPE,
        timedelta(minutes=settings.ACCESS_TOKEN_TTL_MINUTES),
        token_version,
    )


def create_refresh_token(
    user_id: int,
    username: str,
    role: Role,
    store_id: int | None,
    store_ids: list[int],
    token_version: int = 0,
) -> str:
    """Выдать refresh-токен для тихого обновления сессии."""
    return _create_token(
        user_id,
        username,
        role,
        store_id,
        store_ids,
        REFRESH_TOKEN_TYPE,
        timedelta(days=settings.REFRESH_TOKEN_TTL_DAYS),
        token_version,
    )


def decode_access_token(token: str) -> TokenPayload:
    """Раскрыть access-токен; refresh-токен не принимается."""
    return _decode_token(token, ACCESS_TOKEN_TYPE)


def decode_refresh_token(token: str) -> TokenPayload:
    """Раскрыть refresh-токен; access-токен не принимается."""
    return _decode_token(token, REFRESH_TOKEN_TYPE)
