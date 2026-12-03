"""Общие зависимости FastAPI (dependency injection)."""

from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.errors import ApiError
from backend.app.core.roles import Permission, has_permission
from backend.app.core.security import TokenPayload
from backend.app.db.session import get_db
from backend.app.models import User

DbDep = Annotated[AsyncSession, Depends(get_db)]


async def get_current_user(request: Request, db: DbDep) -> TokenPayload:
    payload: TokenPayload | None = getattr(request.state, "user", None)
    if payload is None:
        raise ApiError("UNAUTHORIZED", "Требуется аутентификация", status_code=401)
    user = await db.get(User, payload.user_id)
    if (
        user is None
        or not user.is_active
        or user.token_version != payload.token_version
    ):
        raise ApiError("UNAUTHORIZED", "Сессия недействительна", status_code=401)
    return payload


async def get_store_id(
    user: Annotated[TokenPayload, Depends(get_current_user)],
    x_store_id: Annotated[str | None, Header(alias="X-Store-ID")] = None,
) -> int:
    if x_store_id is None:
        raise ApiError(
            "MISSING_STORE_ID",
            "Заголовок X-Store-ID обязателен",
            status_code=400,
        )
    try:
        store_id = int(x_store_id)
    except ValueError as exc:
        raise ApiError(
            "INVALID_STORE_ID",
            "X-Store-ID должен быть целым числом",
            status_code=400,
        ) from exc
    if store_id not in user.store_ids:
        raise ApiError(
            "STORE_FORBIDDEN",
            "Магазин не входит в список доступных для токена",
            status_code=403,
        )
    return store_id


UserDep = Annotated[TokenPayload, Depends(get_current_user)]
StoreDep = Annotated[int, Depends(get_store_id)]


def require_permission(permission: Permission):
    async def dependency(user: UserDep) -> TokenPayload:
        if not has_permission(user.role, permission):
            raise ApiError(
                "ROLE_FORBIDDEN",
                "Недостаточно прав для выполнения операции",
                status_code=403,
                details={"permission": permission.value},
            )
        return user

    return dependency


AnalyzerDep = Annotated[TokenPayload, Depends(require_permission(Permission.ANALYZE))]
DeciderDep = Annotated[
    TokenPayload, Depends(require_permission(Permission.DECIDE_RECOMMENDATION))
]
ScopeManagerDep = Annotated[
    TokenPayload, Depends(require_permission(Permission.MANAGE_SCOPE))
]
NetworkAdminDep = Annotated[
    TokenPayload, Depends(require_permission(Permission.MANAGE_USERS))
]
