"""Управление пользователями для администратора сети."""

from fastapi import APIRouter, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.deps import DbDep, NetworkAdminDep
from backend.app.api.errors import ApiError
from backend.app.core.passwords import hash_password
from backend.app.core.roles import Role
from backend.app.core.users import normalize_username, validate_role_store
from backend.app.models import Store, User
from backend.app.schemas import ErrorResponse, UserCreate, UserOut, UserUpdate

router = APIRouter(tags=["Пользователи"])


async def _active_admins(db: AsyncSession) -> int:
    return int(
        await db.scalar(
            select(func.count())
            .select_from(User)
            .where(
                User.role == Role.NETWORK_ADMIN.value,
                User.is_active.is_(True),
            )
        )
        or 0
    )


async def _check_store(db: AsyncSession, store_id: int | None) -> None:
    if store_id is not None and await db.get(Store, store_id) is None:
        raise ApiError("NOT_FOUND", "Магазин не найден", status_code=404)


@router.get(
    "/users",
    response_model=list[UserOut],
    summary="Список пользователей",
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
    },
)
async def list_users(db: DbDep, _admin: NetworkAdminDep) -> list[User]:
    return list((await db.scalars(select(User).order_by(User.id))).all())


@router.post(
    "/users",
    response_model=UserOut,
    status_code=201,
    summary="Создать пользователя",
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
)
async def create_user(body: UserCreate, db: DbDep, _admin: NetworkAdminDep) -> User:
    username = normalize_username(body.username)
    validate_role_store(body.role, body.store_id)
    exists = await db.scalar(
        select(User.id).where(func.lower(User.username) == username)
    )
    if exists is not None:
        raise ApiError("CONFLICT", "Пользователь уже существует", status_code=409)
    await _check_store(db, body.store_id)

    user = User(
        username=username,
        password_hash=hash_password(body.password),
        role=body.role.value,
        store_id=body.store_id,
        is_active=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@router.patch(
    "/users/{user_id}",
    response_model=UserOut,
    summary="Изменить роль, магазин или статус пользователя",
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
)
async def update_user(
    user_id: int, body: UserUpdate, db: DbDep, _admin: NetworkAdminDep
) -> User:
    if not body.model_fields_set:
        raise ApiError("VALIDATION_ERROR", "Нет полей для обновления", status_code=400)
    user = await db.get(User, user_id)
    if user is None:
        raise ApiError("NOT_FOUND", "Пользователь не найден", status_code=404)

    role = body.role if "role" in body.model_fields_set else user.role_enum
    store_id = body.store_id if "store_id" in body.model_fields_set else user.store_id
    if role is Role.NETWORK_ADMIN and "store_id" not in body.model_fields_set:
        store_id = None
    validate_role_store(role, store_id)
    await _check_store(db, store_id)

    new_active = (
        body.is_active if "is_active" in body.model_fields_set else user.is_active
    )
    if user.role_enum is Role.NETWORK_ADMIN and user.is_active and new_active is False:
        raise ApiError(
            "CONFLICT",
            "Нельзя заблокировать активного администратора сети",
            status_code=409,
        )
    if (
        user.role_enum is Role.NETWORK_ADMIN
        and user.is_active
        and role is not Role.NETWORK_ADMIN
        and await _active_admins(db) <= 1
    ):
        raise ApiError(
            "CONFLICT",
            "Нельзя понизить последнего администратора сети",
            status_code=409,
        )

    user.role = role.value
    user.store_id = store_id
    user.is_active = bool(new_active)
    user.token_version += 1
    await db.commit()
    await db.refresh(user)
    return user


@router.delete(
    "/users/{user_id}",
    status_code=204,
    summary="Удалить пользователя",
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
)
async def delete_user(user_id: int, db: DbDep, admin: NetworkAdminDep) -> Response:
    user = await db.get(User, user_id)
    if user is None:
        raise ApiError("NOT_FOUND", "Пользователь не найден", status_code=404)
    if user.id == admin.user_id:
        raise ApiError("CONFLICT", "Нельзя удалить себя", status_code=409)
    if (
        user.role_enum is Role.NETWORK_ADMIN
        and user.is_active
        and await _active_admins(db) <= 1
    ):
        raise ApiError(
            "CONFLICT",
            "Нельзя удалить последнего администратора сети",
            status_code=409,
        )
    await db.delete(user)
    await db.commit()
    return Response(status_code=204)
