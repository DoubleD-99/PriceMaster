"""Аналитика - GET /analytics/sales."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Query

from backend.app.api.deps import DbDep, StoreDep, UserDep
from backend.app.api.errors import ApiError
from backend.app.core.roles import Permission, has_permission
from backend.app.schemas import ErrorResponse, SalesAnalyticsOut
from backend.app.services import analytics as service

router = APIRouter(tags=["Аналитика"])


@router.get(
    "/analytics/sales",
    response_model=SalesAnalyticsOut,
    summary="Агрегация продаж",
    description=(
        "Возвращает выручку, прибыль, продажи по дням, товарам и категориям. "
        "scope=store — выбранный магазин (X-Store-ID), scope=all — все магазины "
        "из токена (только администратор сети)."
    ),
    responses={
        400: {"model": ErrorResponse, "description": "Некорректные параметры запроса"},
        401: {"model": ErrorResponse, "description": "Требуется аутентификация"},
        403: {"model": ErrorResponse, "description": "Нет доступа к магазину"},
    },
)
async def get_sales_analytics(
    db: DbDep,
    user: UserDep,
    store_id: StoreDep,
    date_from: date | None = Query(  # noqa: B008
        default=None, description="Начало периода (YYYY-MM-DD, включительно)"
    ),
    date_to: date | None = Query(  # noqa: B008
        default=None, description="Конец периода (YYYY-MM-DD, включительно)"
    ),
    product_id: int | None = Query(default=None, description="Фильтр по товару"),
    category: str | None = Query(
        default=None, description="Фильтр по категории товара"
    ),
    scope: Literal["store", "all"] = Query(
        default="store",
        description="store — текущий магазин, all — все магазины из токена",
    ),
) -> SalesAnalyticsOut:
    if date_from and date_to and date_from > date_to:
        raise ApiError(
            "INVALID_DATE_RANGE",
            "date_from не может быть позже date_to",
            status_code=400,
        )
    if scope == "all" and not has_permission(user.role, Permission.MANAGE_SCOPE):
        raise ApiError(
            "SCOPE_FORBIDDEN",
            "Изменение масштаба доступно только администратору сети",
            status_code=403,
        )
    result = await service.get_sales_analytics(
        db,
        store_id=store_id,
        store_ids=user.store_ids,
        scope=scope,
        date_from=date_from,
        date_to=date_to,
        product_id=product_id,
        category=category,
    )
    return SalesAnalyticsOut.model_validate(result)
