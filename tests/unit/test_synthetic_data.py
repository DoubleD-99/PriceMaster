"""Проверки seed-каталога, сценариев-триггеров и профилей спроса."""

from datetime import UTC, date, timedelta
from decimal import Decimal

from backend.app.models import Product, Store
from backend.app.services.external_factors import (
    is_holiday,
    is_public_holiday,
    weather_for,
)
from backend.app.services.synthetic_data import (
    CATALOG,
    CATEGORY_MARKUP,
    PRICE_CHANGES_PER_PAIR,
    PRICE_GOALS,
    make_inventory,
    make_price_changes,
    make_price_history,
    make_products,
    make_sales,
    make_store_products,
    min_stock_for,
    pack_size_for,
    product_demand_multiplier,
)

TODAY = date(2026, 10, 19)


def _product(category: str) -> Product:
    return Product(
        name=f"Тест {category}",
        category=category,
        base_cost=Decimal("10.00"),
        shelf_life_days=30,
        min_stock=10,
    )


def _day_with_weather(month: int, weather: str) -> date:
    for day_number in range(1, 29):
        day = date(2026, month, day_number)
        if weather_for(day) == weather:
            return day
    raise AssertionError(f"Нет дня с погодой {weather} в месяце {month}")


def _seed_data(today: date = TODAY) -> tuple[list[Store], list[Product], dict]:
    stores = [
        Store(id=index, name=f"Магазин {index}", address="ул. Тестовая", city="Москва")
        for index in (1, 2, 3)
    ]
    products = make_products()
    for index, product in enumerate(products, start=1):
        product.id = index
    store_products = make_store_products(stores, products)
    prices = {
        (row.store_id, row.product_id): row.current_price for row in store_products
    }
    return stores, products, prices


def _sales_by_day(rows, store_id: int, product_id: int) -> dict[date, int]:
    result: dict[date, int] = {}
    for row in rows:
        if row.store_id == store_id and row.product_id == product_id:
            day = row.sale_date.astimezone(UTC).date()
            result[day] = result.get(day, 0) + row.quantity_sold
    return result


def test_catalog_has_20_products_with_price_change_priority() -> None:
    goals = [item.goal for item in CATALOG]
    trends = [item.sales_trend for item in CATALOG]
    assert len(CATALOG) == 20
    assert {item.category for item in CATALOG} <= set(CATEGORY_MARKUP)
    assert sum(goal in PRICE_GOALS for goal in goals) >= 16
    assert set(goals) == {"price_up", "price_down", "write_off", "reorder"}
    assert sum(trend == "rising" for trend in trends) >= 12
    assert sum(trend == "falling" for trend in trends) >= 5
    assert {"Напитки", "Горячие напитки", "Праздничные"} <= {
        item.category for item in CATALOG
    }
    assert all(pack_size_for(item.category) > 1 for item in CATALOG)
    assert all(product.pack_size > 1 for product in make_products())


def test_min_stock_follows_shelf_life() -> None:
    products = {product.name: product for product in make_products()}

    assert min_stock_for(3) == 5
    assert min_stock_for(365) == 73
    assert all(
        product.min_stock == min_stock_for(product.shelf_life_days)
        for product in products.values()
    )
    assert (
        products["Хлеб бородинский"].min_stock
        < products["Сыр «Гауда», 300 г"].min_stock
    )
    assert (
        products["Молоко 3.2%, 900 мл"].min_stock < products["Гречка, 900 г"].min_stock
    )


def test_ice_cream_demand_is_higher_on_sunny_day() -> None:
    ice_cream = _product("Мороженое")
    sunny = _day_with_weather(7, "sunny")
    rainy = _day_with_weather(7, "rain")
    assert product_demand_multiplier(sunny, ice_cream) > product_demand_multiplier(
        rainy, ice_cream
    )


def test_hot_drinks_demand_is_higher_on_snowy_day() -> None:
    hot_drink = _product("Горячие напитки")
    snowy = _day_with_weather(1, "snow")
    sunny = _day_with_weather(1, "sunny")
    assert product_demand_multiplier(snowy, hot_drink) > product_demand_multiplier(
        sunny, hot_drink
    )


def test_holiday_products_spike_on_public_holiday() -> None:
    holiday_product = _product("Праздничные")
    staple = _product("Бакалея")
    new_year = date(2026, 1, 3)
    assert is_public_holiday(new_year)
    assert product_demand_multiplier(
        new_year, holiday_product
    ) > product_demand_multiplier(new_year, staple)


def test_regular_weekend_is_not_public_holiday() -> None:
    weekend = date(2026, 1, 17)
    assert is_holiday(weekend)
    assert not is_public_holiday(weekend)


def test_every_product_triggers_a_wms_alert() -> None:
    stores, products, _ = _seed_data()
    inventory = make_inventory(stores, products, today=TODAY)
    min_stock = {product.id: product.min_stock for product in products}

    for store in stores:
        stock: dict[int, int] = {}
        expiring: set[int] = set()
        for row in inventory:
            if row.store_id != store.id:
                continue
            stock[row.product_id] = stock.get(row.product_id, 0) + row.quantity
            if 0 <= (row.expiry_date - TODAY).days <= 3:
                expiring.add(row.product_id)
        low_stock = {
            product_id
            for product_id, quantity in stock.items()
            if quantity < min_stock[product_id]
        }
        assert len(low_stock) < 5
        assert expiring | low_stock == set(min_stock)


def test_price_history_has_ten_changes_per_store_product() -> None:
    stores, products, prices = _seed_data()
    changes = make_price_changes(stores, products, prices, today=TODAY)
    rows = make_price_history(changes)

    assert len(rows) == len(stores) * len(products) * PRICE_CHANGES_PER_PAIR
    assert all(len(items) == PRICE_CHANGES_PER_PAIR for items in changes.values())
    assert max(row.changed_at.date() for row in rows) == TODAY
    for items in changes.values():
        assert items[-1][0] == TODAY
        assert all(
            items[index][2] == items[index + 1][1] for index in range(len(items) - 1)
        )


def test_sales_include_current_day_and_show_sales_trends() -> None:
    stores, products, prices = _seed_data()
    changes = make_price_changes(stores, products, prices, today=TODAY)
    rows = make_sales(stores, products, prices, today=TODAY, price_changes=changes)
    days = {row.sale_date.astimezone(UTC).date() for row in rows}
    assert min(days) == TODAY.fromordinal(TODAY.toordinal() - 179)
    assert TODAY in days

    by_name = {product.name: product.id for product in products}
    store_id = stores[1].id
    rising = _sales_by_day(rows, store_id, by_name["Кофе молотый, 250 г"])
    falling = _sales_by_day(rows, store_id, by_name["Кефир 2.5%, 900 мл"])
    start = TODAY.fromordinal(TODAY.toordinal() - 29)

    early_days = [start.fromordinal(start.toordinal() + offset) for offset in range(15)]
    late_days = [
        start.fromordinal(start.toordinal() + offset) for offset in range(15, 30)
    ]
    rising_early = sum(rising.get(day, 0) for day in early_days)
    rising_late = sum(rising.get(day, 0) for day in late_days)
    falling_early = sum(falling.get(day, 0) for day in early_days)
    falling_late = sum(falling.get(day, 0) for day in late_days)

    assert rising_late > rising_early
    assert falling_late < falling_early


def test_sales_have_more_rising_than_falling_products() -> None:
    stores, products, prices = _seed_data()
    changes = make_price_changes(stores, products, prices, today=TODAY)
    rows = make_sales(stores, products, prices, today=TODAY, price_changes=changes)

    early_start = TODAY - timedelta(days=59)
    late_start = TODAY - timedelta(days=29)
    early: dict[int, int] = {}
    late: dict[int, int] = {}
    early_total = 0
    late_total = 0
    for row in rows:
        day = row.sale_date.astimezone(UTC).date()
        quantity = row.quantity_sold
        if early_start <= day < late_start:
            early[row.product_id] = early.get(row.product_id, 0) + quantity
            early_total += quantity
        if late_start <= day <= TODAY:
            late[row.product_id] = late.get(row.product_id, 0) + quantity
            late_total += quantity

    rising = sum(1 for product_id in early if late[product_id] > early[product_id])
    assert rising >= 10
    assert late_total > early_total


def test_sales_have_weekday_peaks() -> None:
    stores, products, prices = _seed_data()
    changes = make_price_changes(stores, products, prices, today=TODAY)
    rows = make_sales(stores, products, prices, today=TODAY, price_changes=changes)
    product_id = next(
        product.id for product in products if product.name == "Горошек зелёный, 400 г"
    )
    by_weekday: dict[int, list[int]] = {}
    for row in rows:
        if row.store_id == stores[1].id and row.product_id == product_id:
            by_weekday.setdefault(row.sale_date.weekday(), []).append(row.quantity_sold)
    saturday = sum(by_weekday[5]) / len(by_weekday[5])
    tuesday = sum(by_weekday[1]) / len(by_weekday[1])
    assert saturday > tuesday


def test_average_check_differs_between_stores() -> None:
    stores, products, prices = _seed_data()
    changes = make_price_changes(stores, products, prices, today=TODAY)
    rows = make_sales(stores, products, prices, today=TODAY, price_changes=changes)
    by_store: dict[int, list[Decimal]] = {}
    for row in rows:
        by_store.setdefault(row.store_id, []).append(
            Decimal(row.quantity_sold) * row.sale_price
        )
    checks = {
        store_id: sum(amounts) / len(amounts) for store_id, amounts in by_store.items()
    }
    assert max(checks.values()) > min(checks.values()) * Decimal("1.2")
