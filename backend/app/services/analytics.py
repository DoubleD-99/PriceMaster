"""Аналитическая агрегация продаж - SDD, раздел 3.5, модуль services/."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models import Product, SalesHistory

ZERO = Decimal("0.00")
CENT = Decimal("0.01")

StoreScope = Literal["store", "all"]


def _money(value: Decimal | float | None) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT)


def _day_bounds(day_from: date | None, day_to: date | None):
    start = datetime.combine(day_from, time.min, tzinfo=UTC) if day_from else None
    end = (
        datetime.combine(day_to + timedelta(days=1), time.min, tzinfo=UTC)
        if day_to
        else None
    )
    return start, end


def _as_day(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    raise TypeError(f"Не удалось преобразовать дату: {value!r}")


async def get_sales_analytics(
    db: AsyncSession,
    *,
    store_id: int,
    store_ids: list[int] | None = None,
    scope: StoreScope = "store",
    date_from: date | None = None,
    date_to: date | None = None,
    product_id: int | None = None,
    category: str | None = None,
) -> dict:
    scope_store_ids = (
        [store_id] if scope == "store" else list(dict.fromkeys(store_ids or [store_id]))
    )
    filters = [SalesHistory.store_id.in_(scope_store_ids)]
    start, end = _day_bounds(date_from, date_to)
    if start is not None:
        filters.append(SalesHistory.sale_date >= start)
    if end is not None:
        filters.append(SalesHistory.sale_date < end)
    if product_id is not None:
        filters.append(SalesHistory.product_id == product_id)
    if category is not None:
        filters.append(Product.category == category)

    revenue_expr = func.coalesce(
        func.sum(SalesHistory.quantity_sold * SalesHistory.sale_price), 0
    )
    profit_expr = func.coalesce(
        func.sum(
            (SalesHistory.sale_price - Product.base_cost) * SalesHistory.quantity_sold
        ),
        0,
    )
    quantity_expr = func.coalesce(func.sum(SalesHistory.quantity_sold), 0)
    count_expr = func.count(SalesHistory.id)

    summary_row = (
        await db.execute(
            select(
                revenue_expr.label("revenue"),
                profit_expr.label("profit"),
                quantity_expr.label("quantity"),
                count_expr.label("sales_count"),
            )
            .join(Product, SalesHistory.product_id == Product.id)
            .where(*filters)
        )
    ).one()
    total_revenue = _money(summary_row.revenue)
    total_profit = _money(summary_row.profit)
    total_quantity = int(summary_row.quantity or 0)
    sales_count = int(summary_row.sales_count or 0)
    average_check = _money(total_revenue / sales_count) if sales_count else ZERO

    day_expr = func.date(SalesHistory.sale_date).label("day")
    by_day_rows = (
        await db.execute(
            select(
                day_expr,
                revenue_expr.label("revenue"),
                profit_expr.label("profit"),
                quantity_expr.label("quantity"),
                count_expr.label("sales_count"),
            )
            .join(Product, SalesHistory.product_id == Product.id)
            .where(*filters)
            .group_by(day_expr)
            .order_by(day_expr)
        )
    ).all()
    by_day = []
    for row in by_day_rows:
        day_revenue = _money(row.revenue)
        day_count = int(row.sales_count or 0)
        by_day.append(
            {
                "date": _as_day(row.day),
                "revenue": day_revenue,
                "profit": _money(row.profit),
                "quantity": int(row.quantity or 0),
                "sales_count": day_count,
                "average_check": _money(day_revenue / day_count) if day_count else ZERO,
            }
        )

    by_product_rows = (
        await db.execute(
            select(
                SalesHistory.product_id.label("product_id"),
                Product.category.label("category"),
                revenue_expr.label("revenue"),
                profit_expr.label("profit"),
                quantity_expr.label("quantity"),
                count_expr.label("sales_count"),
            )
            .join(Product, SalesHistory.product_id == Product.id)
            .where(*filters)
            .group_by(SalesHistory.product_id, Product.category)
            .order_by(revenue_expr.desc(), SalesHistory.product_id)
        )
    ).all()
    by_product = []
    for row in by_product_rows:
        product_revenue = _money(row.revenue)
        product_count = int(row.sales_count or 0)
        by_product.append(
            {
                "product_id": int(row.product_id),
                "category": str(row.category),
                "revenue": product_revenue,
                "profit": _money(row.profit),
                "quantity": int(row.quantity or 0),
                "sales_count": product_count,
                "average_check": (
                    _money(product_revenue / product_count) if product_count else ZERO
                ),
            }
        )

    by_category_rows = (
        await db.execute(
            select(
                Product.category.label("category"),
                revenue_expr.label("revenue"),
                profit_expr.label("profit"),
                quantity_expr.label("quantity"),
                count_expr.label("sales_count"),
            )
            .join(Product, SalesHistory.product_id == Product.id)
            .where(*filters)
            .group_by(Product.category)
            .order_by(revenue_expr.desc(), Product.category)
        )
    ).all()
    by_category = []
    for row in by_category_rows:
        category_revenue = _money(row.revenue)
        category_count = int(row.sales_count or 0)
        by_category.append(
            {
                "category": str(row.category),
                "revenue": category_revenue,
                "profit": _money(row.profit),
                "quantity": int(row.quantity or 0),
                "sales_count": category_count,
                "average_check": (
                    _money(category_revenue / category_count)
                    if category_count
                    else ZERO
                ),
            }
        )

    return {
        "summary": {
            "total_revenue": total_revenue,
            "total_profit": total_profit,
            "total_quantity": total_quantity,
            "sales_count": sales_count,
            "average_check": average_check,
        },
        "by_day": by_day,
        "by_product": by_product,
        "by_category": by_category,
    }
