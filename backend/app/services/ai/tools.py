"""Инструменты (Tools) агента — SDD §3.2.2, §3.2.3.

Единственный способ получить числа для LLM: агент вызывает эти функции и
вставляет готовые значения в контекст. Самостоятельно LLM не вычисляет
ничего (docs/agents.md, правило 2).

Реестр декораторный (Tool Registry Pattern, §3.2.2): функция, оформленная
@tool, попадает в REGISTRY. LLM видит только AGENT_TOOLS (§3.2.5), а
скрытые инструменты остаются доступны Python-fallback. Сигнатуры —
Pydantic-модели (ADR-03); OpenAI-совместимый API получает компактную
JSON Schema через openai_tools_schema().

Список (§3.2.3):
- get_stock_level            — остатки по партиям + дни до истечения;
- get_sales_trend            — средний спрос и тренд за N дней;
- check_external_factors     — погода, праздник, demand_multiplier;
- calculate_reorder_amount   — объём закупки (calculations.py);
- suggest_price              — цена с максимальной маржой (calculations.py);
- calculate_margin_impact    — ожидаемый эффект смены цены (calculations.py);
- calculate_write_off_impact — просроченные партии и убыток по себестоимости.

Все запросы к БД — read-only SELECT с фильтрацией по store_id (изоляция
магазинов, §3.4); данные инъецируются снаружи (db: AsyncSession), чтобы
эндпоинт /recommendations/generate (Итерация 2) переиспользовал сессию.
"""

import asyncio
import logging
import time
from collections.abc import Callable, Coroutine
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.logging import safe_error_message
from backend.app.models import ExternalFactor, Inventory, Product, SalesHistory
from backend.app.models import StoreProduct as StoreProductModel
from backend.app.services import calculations

# Hard limit на выполнение одного tool call (SDD §3.2.5).
TOOL_TIMEOUT_SECONDS = 10.0

logger = logging.getLogger(__name__)


class ToolSpec:
    """Описание одного инструмента: имя, промпт-описание, Pydantic-аргументы."""

    def __init__(
        self,
        name: str,
        description: str,
        args_schema: type[BaseModel],
        func: Callable[..., Coroutine[Any, Any, dict]],
    ) -> None:
        self.name = name
        self.description = description
        self.args_schema = args_schema
        self.func = func

    def openai_schema(self) -> dict:
        """Компактная JSON Schema: контекстные поля подставляет агент."""
        parameters = self.args_schema.model_json_schema()
        parameters["required"] = [
            field
            for field in parameters.get("required", [])
            if field not in CONTEXT_FIELDS.get(self.name, ())
        ]

        def strip_metadata(node: object) -> None:
            if isinstance(node, dict):
                node.pop("title", None)
                node.pop("description", None)
                for value in node.values():
                    strip_metadata(value)
            elif isinstance(node, list):
                for value in node:
                    strip_metadata(value)

        strip_metadata(parameters)
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": parameters,
            },
        }


REGISTRY: dict[str, ToolSpec] = {}

AGENT_TOOLS = frozenset(
    {
        "get_stock_level",
        "get_sales_trend",
        "calculate_reorder_amount",
        "suggest_price",
        "calculate_write_off_impact",
    }
)

CONTEXT_FIELDS: dict[str, tuple[str, ...]] = {
    "get_stock_level": ("product_id", "store_id"),
    "get_sales_trend": ("product_id", "store_id"),
    "check_external_factors": ("store_id", "date"),
    "calculate_reorder_amount": ("product_id", "store_id"),
    "suggest_price": ("product_id", "store_id"),
    "calculate_margin_impact": ("product_id", "store_id", "new_price"),
    "calculate_write_off_impact": ("product_id", "store_id"),
}


def tool(
    name: str, description: str, args_schema: type[BaseModel]
) -> Callable[..., Coroutine[Any, Any, dict]]:
    """Декоратор регистрации инструмента (Tool Registry, §3.2.2)."""

    def decorator(func: Coroutine | Callable) -> Callable:
        REGISTRY[name] = ToolSpec(name, description, args_schema, func)
        return func

    return decorator


# --------------------------------------------------------------------- аргументы


class GetStockLevelArgs(BaseModel):
    product_id: int = Field(description="ID товара")
    store_id: int = Field(description="ID магазина")


class GetSalesTrendArgs(BaseModel):
    product_id: int = Field(description="ID товара")
    store_id: int = Field(description="ID магазина")
    days: int = Field(default=calculations.FORECAST_DAYS, ge=1, le=365)


class CheckExternalFactorsArgs(BaseModel):
    store_id: int = Field(description="ID магазина")
    date: str = Field(description="Дата анализа в формате YYYY-MM-DD")


class CalculateReorderAmountArgs(BaseModel):
    product_id: int = Field(description="ID товара")
    store_id: int = Field(description="ID магазина")


class SuggestPriceArgs(BaseModel):
    product_id: int = Field(description="ID товара")
    store_id: int = Field(description="ID магазина")


class CalculateMarginImpactArgs(BaseModel):
    product_id: int = Field(description="ID товара")
    store_id: int = Field(description="ID магазина")
    new_price: float = Field(description="Предлагаемая новая цена")


class CalculateWriteOffImpactArgs(BaseModel):
    product_id: int = Field(description="ID товара")
    store_id: int = Field(description="ID магазина")


# --------------------------------------------------------------------- вызов


def _log_tool_call(
    name: str,
    args: dict,
    started: float,
    *,
    status: str,
    result: dict | None = None,
    error_code: str | None = None,
    error: BaseException | None = None,
) -> None:
    payload: dict[str, object] = {
        "event": "tool_call",
        "tool": name,
        "status": status,
        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        "tool_args": args,
    }
    if result is not None:
        payload["result"] = result
    if error_code is not None:
        payload["error_code"] = error_code
    if error is not None:
        payload["error"] = safe_error_message(error)
    logger.info("tool call", extra=payload)


async def call_tool(name: str, args: dict, db: AsyncSession) -> dict:
    """Выполнить инструмент из whitelist: валидация аргументов + timeout.

    Ошибка данных (нет товара и т.п.) возвращается словарём с error_code,
    чтобы LLM увидела её в tool-результате и не домысливала цифры.
    """
    started = time.perf_counter()
    spec = REGISTRY.get(name)
    if spec is None:
        result = {
            "error_code": "TOOL_NOT_ALLOWED",
            "message": f"Инструмент '{name}' не в whitelist",
        }
        _log_tool_call(name, args, started, status="error", result=result)
        return result
    try:
        parsed = spec.args_schema.model_validate(args)
    except ValidationError as exc:
        result = {"error_code": "TOOL_BAD_ARGUMENTS", "message": str(exc)}
        _log_tool_call(name, args, started, status="error", result=result)
        return result
    safe_args = parsed.model_dump()
    try:
        result = await asyncio.wait_for(
            spec.func(parsed, db), timeout=TOOL_TIMEOUT_SECONDS
        )
    except TimeoutError:
        result = {
            "error_code": "TOOL_TIMEOUT",
            "message": f"Инструмент '{name}' не уложился в {TOOL_TIMEOUT_SECONDS} c",
        }
        _log_tool_call(name, safe_args, started, status="error", result=result)
        return result
    except Exception as exc:
        _log_tool_call(
            name,
            safe_args,
            started,
            status="error",
            error_code=type(exc).__name__,
            error=exc,
        )
        raise
    _log_tool_call(name, safe_args, started, status="ok", result=result)
    return result


def openai_tools_schema() -> list[dict]:
    """Whitelist инструментов для LLM; остальные остаются доступны Python."""
    return [REGISTRY[name].openai_schema() for name in AGENT_TOOLS if name in REGISTRY]


def prepare_tool_args(
    name: str,
    args: dict,
    *,
    product_id: int,
    store_id: int,
    today: str | None = None,
    suggested_price: float | None = None,
) -> dict:
    """Подставить контекст анализа и запретить запрос к другому товару/магазину.

    Провайдер принимает вызовы без product_id/store_id/date/new_price: эти поля
    помечены необязательными в JSON Schema, но агент заполняет их сам.
    """
    prepared = dict(args)
    spec = REGISTRY.get(name)
    if spec is None:
        return prepared
    fields = spec.args_schema.model_fields
    if "product_id" in fields:
        prepared["product_id"] = product_id
    if "store_id" in fields:
        prepared["store_id"] = store_id
    if "date" in fields:
        prepared.setdefault("date", today or datetime.now(UTC).date().isoformat())
    if "new_price" in fields:
        if suggested_price is None:
            raise ValueError("new_price должен быть best_price из suggest_price")
        prepared["new_price"] = suggested_price
    return prepared


# --------------------------------------------------------------------- данные


async def _avg_daily_sales(
    db: AsyncSession, product_id: int, store_id: int, days: int
) -> Decimal:
    """Средний дневной спрос за последние days дней (0 — продаж нет)."""
    today = datetime.now(UTC).date()
    since = today.fromordinal(today.toordinal() - days)
    rows = (
        await db.scalars(
            select(SalesHistory.quantity_sold).where(
                SalesHistory.product_id == product_id,
                SalesHistory.store_id == store_id,
                SalesHistory.sale_date >= since,
            )
        )
    ).all()
    if not rows:
        return Decimal(0)
    return Decimal(sum(rows)) / days


async def _total_stock(db: AsyncSession, product_id: int, store_id: int) -> int:
    """Суммарный остаток по всем непустым партиям товара в магазине."""
    rows = (
        await db.scalars(
            select(Inventory.quantity).where(
                Inventory.product_id == product_id,
                Inventory.store_id == store_id,
                Inventory.quantity > 0,
            )
        )
    ).all()
    return sum(rows)


async def _demand_multiplier(db: AsyncSession, store_id: int, day: date) -> Decimal:
    """Множитель спроса на дату; если записи нет — 1.0 (без фантазий)."""
    row = await db.scalar(
        select(ExternalFactor.demand_multiplier).where(
            ExternalFactor.store_id == store_id,
            ExternalFactor.date == day,
        )
    )
    return row if row is not None else Decimal(1)


async def _expiry_risk(
    db: AsyncSession, product_id: int, store_id: int, today: date
) -> tuple[int, int]:
    """Всего в наличии и сколько партий истекает в горизонте прогноза."""
    rows = (
        await db.execute(
            select(Inventory.quantity, Inventory.expiry_date).where(
                Inventory.product_id == product_id,
                Inventory.store_id == store_id,
                Inventory.quantity > 0,
            )
        )
    ).all()
    horizon_end = today + timedelta(days=calculations.FORECAST_DAYS)
    total = sum(quantity for quantity, _ in rows)
    at_risk = sum(
        quantity for quantity, expiry in rows if today <= expiry <= horizon_end
    )
    return total, at_risk


# --------------------------------------------------------------------- tools


@tool(
    name="get_stock_level",
    description="Остатки по партиям: количество, даты годности, дни до истечения.",
    args_schema=GetStockLevelArgs,
)
async def get_stock_level(args: GetStockLevelArgs, db: AsyncSession) -> dict:
    rows = (
        await db.execute(
            select(Inventory.quantity, Inventory.batch_date, Inventory.expiry_date)
            .where(
                Inventory.product_id == args.product_id,
                Inventory.store_id == args.store_id,
                Inventory.quantity > 0,
            )
            .order_by(Inventory.expiry_date)
        )
    ).all()
    today = datetime.now(UTC).date()
    batches = [
        {
            "batch_id": idx,
            "quantity": quantity,
            "batch_date": batch_date.isoformat(),
            "expiry_date": expiry.isoformat(),
            "days_to_expiry": (expiry - today).days,
        }
        for idx, (quantity, batch_date, expiry) in enumerate(rows, start=1)
    ]
    return {
        "product_id": args.product_id,
        "store_id": args.store_id,
        "total_quantity": sum(b["quantity"] for b in batches),
        "batches": batches,
        "min_days_to_expiry": min((b["days_to_expiry"] for b in batches), default=None),
    }


@tool(
    name="get_sales_trend",
    description="Продажи за N дней: сумма, средний дневной спрос, тренд.",
    args_schema=GetSalesTrendArgs,
)
async def get_sales_trend(args: GetSalesTrendArgs, db: AsyncSession) -> dict:
    today = datetime.now(UTC).date()
    since = today.fromordinal(today.toordinal() - args.days)
    rows = (
        await db.execute(
            select(SalesHistory.sale_date, SalesHistory.quantity_sold).where(
                SalesHistory.product_id == args.product_id,
                SalesHistory.store_id == args.store_id,
                SalesHistory.sale_date >= since,
            )
        )
    ).all()
    mid = args.days / 2
    first_half = sum(
        qty for sale_date, qty in rows if (sale_date.date() - since).days < mid
    )
    second_half = sum(
        qty for sale_date, qty in rows if (sale_date.date() - since).days >= mid
    )
    total = first_half + second_half
    if first_half > 0:
        change_pct = round((second_half - first_half) / first_half * 100, 1)
        if change_pct > 10:
            trend = "rising"
        elif change_pct < -10:
            trend = "falling"
        else:
            trend = "flat"
    else:
        change_pct = None
        trend = "no_data" if total == 0 else "flat"
    return {
        "product_id": args.product_id,
        "store_id": args.store_id,
        "days": args.days,
        "total_sold": total,
        "avg_daily_sales": round(total / args.days, 2),
        "trend": trend,
        "change_pct": change_pct,
    }


@tool(
    name="check_external_factors",
    description="Погода, праздник и множитель спроса на дату.",
    args_schema=CheckExternalFactorsArgs,
)
async def check_external_factors(
    args: CheckExternalFactorsArgs, db: AsyncSession
) -> dict:
    try:
        day = date.fromisoformat(args.date)
    except ValueError:
        return {
            "error_code": "BAD_DATE",
            "message": f"Дата '{args.date}' не в формате YYYY-MM-DD",
        }
    row = (
        await db.execute(
            select(
                ExternalFactor.weather_condition,
                ExternalFactor.is_holiday,
                ExternalFactor.demand_multiplier,
            ).where(
                ExternalFactor.store_id == args.store_id,
                ExternalFactor.date == day,
            )
        )
    ).first()
    if row is None:
        return {
            "store_id": args.store_id,
            "date": args.date,
            "available": False,
            "demand_multiplier": 1.0,
            "note": "Нет данных за дату — считай множитель равным 1.0",
        }
    weather, is_holiday, multiplier = row
    return {
        "store_id": args.store_id,
        "date": args.date,
        "available": True,
        "weather_condition": weather,
        "is_holiday": is_holiday,
        "demand_multiplier": float(multiplier),
    }


@tool(
    name="calculate_reorder_amount",
    description="Объём закупки в штуках на срок поставки.",
    args_schema=CalculateReorderAmountArgs,
)
async def calculate_reorder_amount(
    args: CalculateReorderAmountArgs, db: AsyncSession
) -> dict:
    product = await db.get(Product, args.product_id)
    if product is None:
        return {
            "error_code": "PRODUCT_NOT_FOUND",
            "message": f"Товар id={args.product_id} не найден",
        }
    avg_daily = await _avg_daily_sales(
        db, args.product_id, args.store_id, calculations.FORECAST_DAYS
    )
    stock = await _total_stock(db, args.product_id, args.store_id)
    price_row = await db.scalar(
        select(StoreProductModel.current_price).where(
            StoreProductModel.product_id == args.product_id,
            StoreProductModel.store_id == args.store_id,
            StoreProductModel.is_active.is_(True),
        )
    )
    horizon_days = max(
        calculations.LEAD_TIME_DAYS,
        min(calculations.FORECAST_DAYS, product.shelf_life_days),
    )
    pack_size = max(product.pack_size or 1, 1)
    amount = calculations.reorder_amount(
        avg_daily,
        stock,
        min_stock=product.min_stock,
        lead_time_days=calculations.LEAD_TIME_DAYS,
        pack_size=pack_size,
        horizon_days=horizon_days,
    )
    unit_margin = (
        calculations.round_money(price_row - product.base_cost) if price_row else 0
    )
    return {
        "product_id": args.product_id,
        "store_id": args.store_id,
        "reorder_amount": amount,
        "unit": "шт",
        "current_stock": stock,
        "min_stock": product.min_stock,
        "avg_daily_sales": float(avg_daily),
        "avg_daily_window_days": calculations.FORECAST_DAYS,
        "shelf_life_days": product.shelf_life_days,
        "replenishment_days": horizon_days,
        "lead_time_days": calculations.LEAD_TIME_DAYS,
        "horizon_demand": float(calculations.round_money(avg_daily * horizon_days)),
        "target_stock": stock + amount,
        "pack_size": pack_size,
        "packs": amount // pack_size,
        "current_price": float(calculations.round_money(price_row or 0)),
        "base_cost": float(calculations.round_money(product.base_cost)),
        "unit_margin": float(unit_margin),
        "expected_impact": float(calculations.round_money(unit_margin * amount)),
    }


@tool(
    name="suggest_price",
    description="Лучшая цена по марже за горизонт прогноза — брать из best_price.",
    args_schema=SuggestPriceArgs,
)
async def suggest_price(args: SuggestPriceArgs, db: AsyncSession) -> dict:
    product = await db.get(Product, args.product_id)
    if product is None:
        return {
            "error_code": "PRODUCT_NOT_FOUND",
            "message": f"Товар id={args.product_id} не найден",
        }
    price_row = await db.scalar(
        select(StoreProductModel.current_price).where(
            StoreProductModel.product_id == args.product_id,
            StoreProductModel.store_id == args.store_id,
            StoreProductModel.is_active.is_(True),
        )
    )
    if price_row is None:
        return {
            "error_code": "PRICE_NOT_FOUND",
            "message": (
                f"Для товара id={args.product_id} в магазине "
                f"id={args.store_id} нет активной цены"
            ),
        }
    avg_daily = await _avg_daily_sales(
        db, args.product_id, args.store_id, calculations.FORECAST_DAYS
    )
    today = datetime.now(UTC).date()
    multiplier = await _demand_multiplier(db, args.store_id, today)
    total_stock, at_risk_quantity = await _expiry_risk(
        db, args.product_id, args.store_id, today
    )
    best_price, best_impact, scored = calculations.suggest_price(
        product.base_cost,
        price_row,
        avg_daily,
        multiplier,
        total_stock=total_stock,
        at_risk_quantity=at_risk_quantity,
    )
    top = sorted(scored, key=lambda item: item["expected_impact"], reverse=True)[:3]
    return {
        "product_id": args.product_id,
        "store_id": args.store_id,
        "base_cost": float(calculations.round_money(product.base_cost)),
        "current_price": float(calculations.round_money(price_row)),
        "best_price": float(best_price),
        "best_impact": float(best_impact),
        "avg_daily_sales": float(avg_daily),
        "demand_multiplier": float(multiplier),
        "forecast_days": calculations.FORECAST_DAYS,
        "total_stock": total_stock,
        "at_risk_quantity": at_risk_quantity,
        "candidates": [
            {
                "price": float(item["price"]),
                "expected_impact": float(item["expected_impact"]),
            }
            for item in top
        ],
    }


@tool(
    name="calculate_margin_impact",
    description="Эффект смены цены за горизонт прогноза, включая риск списания партий.",
    args_schema=CalculateMarginImpactArgs,
)
async def calculate_margin_impact(
    args: CalculateMarginImpactArgs, db: AsyncSession
) -> dict:
    product = await db.get(Product, args.product_id)
    if product is None:
        return {
            "error_code": "PRODUCT_NOT_FOUND",
            "message": f"Товар id={args.product_id} не найден",
        }
    price_row = await db.scalar(
        select(StoreProductModel.current_price).where(
            StoreProductModel.product_id == args.product_id,
            StoreProductModel.store_id == args.store_id,
            StoreProductModel.is_active.is_(True),
        )
    )
    if price_row is None:
        return {
            "error_code": "PRICE_NOT_FOUND",
            "message": (
                f"Для товара id={args.product_id} в магазине "
                f"id={args.store_id} нет активной цены"
            ),
        }
    if args.new_price <= 0:
        return {
            "error_code": "TOOL_BAD_ARGUMENTS",
            "message": "Новая цена должна быть больше нуля",
        }
    avg_daily = await _avg_daily_sales(
        db, args.product_id, args.store_id, calculations.FORECAST_DAYS
    )
    today = datetime.now(UTC).date()
    multiplier = await _demand_multiplier(db, args.store_id, today)
    total_stock, at_risk_quantity = await _expiry_risk(
        db, args.product_id, args.store_id, today
    )
    new_price = calculations.round_money(args.new_price)
    impact = calculations.margin_impact(
        product.base_cost,
        price_row,
        new_price,
        avg_daily,
        multiplier,
        total_stock=total_stock,
        at_risk_quantity=at_risk_quantity,
    )
    return {
        "product_id": args.product_id,
        "store_id": args.store_id,
        "base_cost": float(calculations.round_money(product.base_cost)),
        "current_price": float(calculations.round_money(price_row)),
        "new_price": float(new_price),
        "avg_daily_sales": float(avg_daily),
        "demand_multiplier": float(multiplier),
        "forecast_days": calculations.FORECAST_DAYS,
        "forecast_sales": float(calculations.forecast_sales(avg_daily, multiplier)),
        "total_stock": total_stock,
        "at_risk_quantity": at_risk_quantity,
        "expected_impact": float(impact),
    }


@tool(
    name="calculate_write_off_impact",
    description="Просроченные партии и убыток по себестоимости.",
    args_schema=CalculateWriteOffImpactArgs,
)
async def calculate_write_off_impact(
    args: CalculateWriteOffImpactArgs, db: AsyncSession
) -> dict:
    product = await db.get(Product, args.product_id)
    if product is None:
        return {
            "error_code": "PRODUCT_NOT_FOUND",
            "message": f"Товар id={args.product_id} не найден",
        }
    today = datetime.now(UTC).date()
    rows = (
        await db.execute(
            select(Inventory.quantity, Inventory.expiry_date).where(
                Inventory.product_id == args.product_id,
                Inventory.store_id == args.store_id,
                Inventory.quantity > 0,
                Inventory.expiry_date < today,
            )
        )
    ).all()
    expired_quantity = sum(quantity for quantity, _ in rows)
    unit_cost = calculations.round_money(product.base_cost)
    return {
        "product_id": args.product_id,
        "store_id": args.store_id,
        "expired_quantity": expired_quantity,
        "expired_batches": [
            {"quantity": quantity, "expiry_date": expiry.isoformat()}
            for quantity, expiry in rows
        ],
        "unit_cost": float(unit_cost),
        "expected_impact": float(
            calculations.round_money(Decimal(-expired_quantity) * unit_cost)
        ),
    }
