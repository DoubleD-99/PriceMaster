"""Аутентификация: POST /auth/login, /auth/refresh, /auth/password, /auth/logout.

Refresh и logout проверяют Origin; logout и смена пароля инкрементируют
users.token_version и отзывают прежние токены (SDD §3.4).
"""

from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import func, select

from backend.app.api.deps import DbDep, UserDep
from backend.app.api.errors import ApiError
from backend.app.core.config import settings
from backend.app.core.passwords import DUMMY_HASH, hash_password, verify_password
from backend.app.core.rate_limit import client_ip, login_limiter
from backend.app.core.roles import Role
from backend.app.core.security import (
    AuthError,
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
)
from backend.app.models import Store, User
from backend.app.schemas import (
    ErrorResponse,
    LoginRequest,
    PasswordChangeRequest,
    TokenResponse,
    UserInfo,
)

router = APIRouter(tags=["Аутентификация"])

REFRESH_COOKIE_NAME = "pricemaster_refresh"


def _check_origin(request: Request) -> None:
    """Защитить cookie-эндпоинты от кросс-сайтовых POST."""
    origin = request.headers.get("origin")
    if not origin:
        referer = request.headers.get("referer")
        if referer:
            parts = urlsplit(referer)
            origin = f"{parts.scheme}://{parts.netloc}"
    if not origin:
        return
    if origin.rstrip("/") not in settings.allowed_origins:
        raise ApiError("CSRF_FORBIDDEN", "Недопустимый Origin запроса", status_code=403)


def _auth_response(result: TokenResponse, refresh_token: str) -> JSONResponse:
    response = JSONResponse(content=result.model_dump(mode="json"))
    response.set_cookie(
        REFRESH_COOKIE_NAME,
        refresh_token,
        max_age=settings.REFRESH_TOKEN_TTL_DAYS * 24 * 60 * 60,
        path="/auth",
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite=settings.AUTH_COOKIE_SAMESITE.lower(),
    )
    return response


def _invalid_credentials() -> ApiError:
    return ApiError("INVALID_CREDENTIALS", "Неверный логин или пароль", status_code=401)


async def _store_ids(db, user: User) -> list[int]:
    if user.role_enum is Role.NETWORK_ADMIN:
        return list((await db.scalars(select(Store.id).order_by(Store.id))).all())
    return [user.store_id] if user.store_id is not None else []


def _user_info(user: User, store_ids: list[int]) -> UserInfo:
    return UserInfo(
        user_id=user.id,
        username=user.username,
        role=user.role_enum,
        store_id=user.store_id,
        store_ids=store_ids,
    )


def _tokens(user: User, store_ids: list[int]) -> tuple[str, TokenResponse]:
    info = _user_info(user, store_ids)
    access = create_access_token(
        user_id=user.id,
        username=user.username,
        role=user.role_enum,
        store_id=user.store_id,
        store_ids=store_ids,
        token_version=user.token_version,
    )
    refresh = create_refresh_token(
        user_id=user.id,
        username=user.username,
        role=user.role_enum,
        store_id=user.store_id,
        store_ids=store_ids,
        token_version=user.token_version,
    )
    return refresh, TokenResponse(token=access, user_info=info)


@router.post(
    "/auth/login",
    response_model=TokenResponse,
    summary="Вход по логину и паролю",
    description="Проверяет пользователя в БД, выдаёт JWT и refresh-токен в HttpOnly-cookie.",
    responses={
        401: {"model": ErrorResponse, "description": "Неверный логин или пароль"},
        429: {"model": ErrorResponse, "description": "Слишком много попыток входа"},
    },
)
async def login(body: LoginRequest, db: DbDep, request: Request) -> JSONResponse:
    username = body.username.strip().casefold()
    key = f"{client_ip(request)}:{username}"
    retry_after = login_limiter.check(key)
    if retry_after is not None:
        raise ApiError(
            "RATE_LIMITED",
            "Слишком много попыток входа. Попробуйте позже.",
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )

    user = await db.scalar(select(User).where(func.lower(User.username) == username))
    password_hash = user.password_hash if user is not None else DUMMY_HASH
    valid_password = verify_password(body.password, password_hash)
    if user is None or not user.is_active or not valid_password:
        retry_after = login_limiter.register_failure(key)
        if retry_after is not None:
            raise ApiError(
                "RATE_LIMITED",
                "Слишком много попыток входа. Попробуйте позже.",
                status_code=429,
                headers={"Retry-After": str(retry_after)},
            )
        raise _invalid_credentials()

    login_limiter.register_success(key)
    store_ids = await _store_ids(db, user)
    refresh, result = _tokens(user, store_ids)
    return _auth_response(result, refresh)


@router.post(
    "/auth/refresh",
    response_model=TokenResponse,
    summary="Обновить access-токен",
    description="Проверяет refresh-токен в HttpOnly-cookie и выдаёт новую пару токенов.",
    responses={
        401: {"model": ErrorResponse, "description": "Нет валидного refresh-токена"}
    },
)
async def refresh(db: DbDep, request: Request) -> JSONResponse:
    _check_origin(request)
    refresh_token = request.cookies.get(REFRESH_COOKIE_NAME)
    if not refresh_token:
        raise ApiError("UNAUTHORIZED", "Нет refresh-токена", status_code=401)
    try:
        payload = decode_refresh_token(refresh_token)
    except AuthError as exc:
        raise ApiError("UNAUTHORIZED", str(exc), status_code=401) from exc

    user = await db.get(User, payload.user_id)
    if user is None or not user.is_active:
        raise ApiError("UNAUTHORIZED", "Пользователь не активен", status_code=401)
    if user.token_version != payload.token_version:
        raise ApiError("UNAUTHORIZED", "Сессия отозвана", status_code=401)
    store_ids = await _store_ids(db, user)
    refresh, result = _tokens(user, store_ids)
    return _auth_response(result, refresh)


@router.post(
    "/auth/password",
    response_model=None,
    summary="Сменить свой пароль",
    description="Проверяет текущий пароль и сохраняет новый хеш для вошедшего пользователя.",
    responses={
        400: {"model": ErrorResponse, "description": "Неверный текущий пароль"},
        401: {"model": ErrorResponse, "description": "Требуется аутентификация"},
    },
)
async def change_password(
    body: PasswordChangeRequest, db: DbDep, user: UserDep
) -> dict[str, str]:
    db_user = await db.get(User, user.user_id)
    if db_user is None or not db_user.is_active:
        raise ApiError("UNAUTHORIZED", "Пользователь не активен", status_code=401)
    if not verify_password(body.current_password, db_user.password_hash):
        raise ApiError(
            "INVALID_CURRENT_PASSWORD",
            "Неверный текущий пароль",
            status_code=400,
        )
    db_user.password_hash = hash_password(body.new_password)
    db_user.token_version += 1
    await db.commit()
    return {"status": "ok"}


@router.post(
    "/auth/logout",
    summary="Выйти",
    description="Отзывает refresh-токен и очищает cookie.",
)
async def logout(db: DbDep, request: Request) -> JSONResponse:
    _check_origin(request)
    refresh_token = request.cookies.get(REFRESH_COOKIE_NAME)
    if refresh_token:
        try:
            payload = decode_refresh_token(refresh_token)
        except AuthError:
            payload = None
        if payload is not None:
            user = await db.get(User, payload.user_id)
            if user is not None and user.token_version == payload.token_version:
                user.token_version += 1
                await db.commit()
    response = JSONResponse(content={"status": "ok"})
    response.delete_cookie(REFRESH_COOKIE_NAME, path="/auth")
    return response
