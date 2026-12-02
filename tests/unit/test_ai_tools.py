"""Unit-тесты инструментов агента (SDD §3.2.2–3.2.3; §7.1 — без LLM).

Проверяют на тестовой БД (фикстура shop):
- get_stock_level: сумма партий, сортировка по expiry, min_days_to_expiry;
- get_sales_trend: сумма/среднее/тренд по двум половинам окна;
- check_external_factors: данные есть/нет, битая дата;
- calculate_reorder_amount / calculate_margin_impact: числа приходят из
  calculations.py, не от LLM;
- call_tool: whitelist (Tool Registry) и валидация аргументов.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from backend.app.db.session import SessionLocal
from backend.app.models import ExternalFactor, Inventory, SalesHistory
from backend.app.models import StoreProduct as StoreProductModel
from backend.app.services.ai import tools
from backend.app.services.calculations import FORECAST_DAYS

TODAY = datetime.now(UTC).date()


async def _seed_store_data(store_id: int, product_id: int) -> None:
    """Остатки, продажи, цена и внешний фактор для пары (магазин, товар)."""
    async with SessionLocal() as session:
        session.add_all(
            [
                Inventory(
                    product_id=product_id,
                    store_id=store_id,
                    quantity=50,
                    batch_date=TODAY - timedelta(days=5),
                    expiry_date=TODAY + timedelta(days=10),
                ),
                Inventory(
                    product_id=product_id,
                    store_id=store_id,
                    quantity=20,
                    batch_date=TODAY - timedelta(days=3),
                    expiry_date=TODAY + timedelta(days=2),
                ),
                StoreProductModel(
                    product_id=product_id,
                    store_id=store_id,
                    current_price=Decimal("89.99"),
                    is_active=True,
                ),
                ExternalFactor(
                    store_id=store_id,
                    date=TODAY,
                    weather_condition="sunny",
                    is_holiday=False,
                    demand_multiplier=Decimal("1.20"),
                ),
            ]
        )
        # 10 продаж x 3 шт за последние FORECAST_DAYS дней -> средний спрос 1.0
        for offset in range(0, FORECAST_DAYS, 3):
            session.add(
                SalesHistory(
                    product_id=product_id,
                    store_id=store_id,
                    quantity_sold=3,
                    sale_price=Decimal("89.99"),
                    sale_date=datetime.now(UTC) - timedelta(days=offset),
                )
            )
        await session.commit()


async def test_get_stock_level(shop) -> None:
    store_id, product_id = shop["store_ids"][0], shop["product_ids"][0]
    await _seed_store_data(store_id, product_id)
    async with SessionLocal() as session:
        result = await tools.get_stock_level(
            tools.GetStockLevelArgs(product_id=product_id, store_id=store_id),
            session,
        )
    assert result["total_quantity"] == 70
    assert len(result["batches"]) == 2
    # партии отсортированы по expiry: ближайшая первая
    assert result["batches"][0]["days_to_expiry"] == 2
    assert result["min_days_to_expiry"] == 2


async def test_get_sales_trend(shop) -> None:
    store_id, product_id = shop["store_ids"][0], shop["product_ids"][0]
    await _seed_store_data(store_id, product_id)
    async with SessionLocal() as session:
        result = await tools.get_sales_trend(
            tools.GetSalesTrendArgs(
                product_id=product_id, store_id=store_id, days=FORECAST_DAYS
            ),
            session,
        )
    assert result["total_sold"] == 30  # 10 x 3
    assert result["avg_daily_sales"] == 1.0
    assert result["trend"] in ("flat", "rising", "falling")


async def test_get_sales_trend_no_data(shop) -> None:
    store_id, product_id = shop["store_ids"][0], shop["product_ids"][0]
    async with SessionLocal() as session:
        result = await tools.get_sales_trend(
            tools.GetSalesTrendArgs(product_id=product_id, store_id=store_id),
            session,
        )
    assert result["total_sold"] == 0
    assert result["trend"] == "no_data"


async def test_check_external_factors(shop) -> None:
    store_id, product_id = shop["store_ids"][0], shop["product_ids"][0]
    await _seed_store_data(store_id, product_id)
    async with SessionLocal() as session:
        result = await tools.check_external_factors(
            tools.CheckExternalFactorsArgs(store_id=store_id, date=TODAY.isoformat()),
            session,
        )
    assert result["available"] is True
    assert result["weather_condition"] == "sunny"
    assert result["demand_multiplier"] == 1.2


async def test_check_external_factors_missing_date(shop) -> None:
    store_id = shop["store_ids"][0]
    async with SessionLocal() as session:
        result = await tools.check_external_factors(
            tools.CheckExternalFactorsArgs(
                store_id=store_id, date=(TODAY + timedelta(days=40)).isoformat()
            ),
            session,
        )
    assert result["available"] is False
    assert result["demand_multiplier"] == 1.0


async def test_check_external_factors_bad_date(shop) -> None:
    async with SessionLocal() as session:
        result = await tools.check_external_factors(
            tools.CheckExternalFactorsArgs(store_id=1, date="вчера"),
            session,
        )
    assert result["error_code"] == "BAD_DATE"


async def test_calculate_reorder_amount(shop) -> None:
    store_id, product_id = shop["store_ids"][0], shop["product_ids"][0]
    await _seed_store_data(store_id, product_id)
    async with SessionLocal() as session:
        result = await tools.calculate_reorder_amount(
            tools.CalculateReorderAmountArgs(product_id=product_id, store_id=store_id),
            session,
        )
    # средний спрос 1.0 x 3 дня + min_stock 10 - остаток 70 -> 0
    assert result["reorder_amount"] == 0
    assert result["current_stock"] == 70
    assert result["min_stock"] == 10
    assert result["avg_daily_sales"] == 1.0
    assert result["avg_daily_window_days"] == 30
    assert result["shelf_life_days"] == 14
    assert result["replenishment_days"] == 14
    assert result["lead_time_days"] == 3
    assert result["horizon_demand"] == 14.0
    assert result["target_stock"] == 70
    assert result["pack_size"] == 1
    assert result["packs"] == 0


async def test_calculate_margin_impact(shop) -> None:
    store_id, product_id = shop["store_ids"][0], shop["product_ids"][0]
    await _seed_store_data(store_id, product_id)
    async with SessionLocal() as session:
        result = await tools.calculate_margin_impact(
            tools.CalculateMarginImpactArgs(
                product_id=product_id, store_id=store_id, new_price=Decimal("99.99")
            ),
            session,
        )
    # new_price 100.0; forecast 36; обе партии истекают в горизонте 30 дней
    assert result["expected_impact"] == -324.3
    assert result["total_stock"] == 70
    assert result["at_risk_quantity"] == 70
    assert result["current_price"] == 90.0
    assert result["new_price"] == 100.0
    assert result["base_cost"] == 65.0


async def test_suggest_price_returns_best_price_not_arbitrary_one(shop) -> None:
    store_id, product_id = shop["store_ids"][0], shop["product_ids"][0]
    await _seed_store_data(store_id, product_id)
    async with SessionLocal() as session:
        result = await tools.suggest_price(
            tools.SuggestPriceArgs(product_id=product_id, store_id=store_id),
            session,
        )
    assert result["current_price"] == 90.0
    assert result["best_price"] == 65.0
    assert result["best_price"] >= result["base_cost"]
    assert result["best_impact"] > -324.3
    assert result["candidates"]


async def test_calculate_write_off_impact(shop) -> None:
    store_id, product_id = shop["store_ids"][0], shop["product_ids"][0]
    await _seed_store_data(store_id, product_id)
    async with SessionLocal() as session:
        session.add(
            Inventory(
                product_id=product_id,
                store_id=store_id,
                quantity=4,
                batch_date=TODAY - timedelta(days=10),
                expiry_date=TODAY - timedelta(days=1),
            )
        )
        await session.commit()
        result = await tools.calculate_write_off_impact(
            tools.CalculateWriteOffImpactArgs(product_id=product_id, store_id=store_id),
            session,
        )
    assert result["expired_quantity"] == 4
    assert result["unit_cost"] == 65.0
    assert result["expected_impact"] == -260.0


async def test_calculate_margin_impact_product_not_found(shop) -> None:
    async with SessionLocal() as session:
        result = await tools.calculate_margin_impact(
            tools.CalculateMarginImpactArgs(
                product_id=999, store_id=1, new_price=Decimal(100)
            ),
            session,
        )
    assert result["error_code"] == "PRODUCT_NOT_FOUND"


async def test_call_tool_whitelist(shop) -> None:
    async with SessionLocal() as session:
        result = await tools.call_tool("rm_rf", {"path": "/"}, session)
    assert result["error_code"] == "TOOL_NOT_ALLOWED"


async def test_call_tool_bad_arguments(shop) -> None:
    async with SessionLocal() as session:
        result = await tools.call_tool(
            "get_stock_level", {"product_id": "abc"}, session
        )
    assert result["error_code"] == "TOOL_BAD_ARGUMENTS"


async def test_call_tool_timeout(shop, monkeypatch) -> None:
    from pydantic import BaseModel

    class _AnyArgs(BaseModel):
        dummy: int | None = None

    async def slow(args, db):
        import asyncio

        await asyncio.sleep(tools.TOOL_TIMEOUT_SECONDS + 0.1)
        return {}

    monkeypatch.setitem(tools.REGISTRY, "slow_tool", None)
    spec = tools.ToolSpec("slow_tool", "тест", _AnyArgs, slow)
    tools.REGISTRY["slow_tool"] = spec
    try:
        async with SessionLocal() as session:
            result = await tools.call_tool("slow_tool", {}, session)
        assert result["error_code"] == "TOOL_TIMEOUT"
    finally:
        del tools.REGISTRY["slow_tool"]


def test_openai_tools_schema_whitelist_only() -> None:
    schema = tools.openai_tools_schema()
    names = {item["function"]["name"] for item in schema}
    assert names == {
        "get_stock_level",
        "get_sales_trend",
        "calculate_reorder_amount",
        "suggest_price",
        "calculate_write_off_impact",
    }
    assert all(item["type"] == "function" for item in schema)


def test_openai_schema_marks_context_fields_optional_and_compact() -> None:
    schema = {
        item["function"]["name"]: item["function"]["parameters"]
        for item in tools.openai_tools_schema()
    }
    assert "store_id" not in schema["suggest_price"]["required"]
    assert "title" not in schema["suggest_price"]
    assert "description" not in schema["suggest_price"]["properties"]["product_id"]


def test_prepare_tool_args_injects_context_and_blocks_other_store() -> None:
    prepared = tools.prepare_tool_args(
        "check_external_factors",
        {"date": "2026-01-01", "store_id": 999},
        product_id=7,
        store_id=1,
        today="2026-11-29",
    )
    assert prepared == {"date": "2026-01-01", "store_id": 1}

    prepared = tools.prepare_tool_args(
        "calculate_margin_impact",
        {},
        product_id=7,
        store_id=1,
        suggested_price=120.5,
    )
    assert prepared == {"product_id": 7, "store_id": 1, "new_price": 120.5}

    prepared = tools.prepare_tool_args(
        "calculate_margin_impact",
        {"new_price": 1.0},
        product_id=7,
        store_id=1,
        suggested_price=120.5,
    )
    assert prepared["new_price"] == 120.5
