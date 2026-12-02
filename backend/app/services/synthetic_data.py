"""Генерация синтетических данных для заполнения БД (seed).

Функции возвращают ORM-объекты (без id — проставит seed_db.py после flush):
- make_stores / make_products / make_barcodes — справочники;
- make_store_products — цены магазинов (base_cost × наценка категории + профиль магазина);
- make_inventory — партии с остатками под цель товара: дефицит, истечение,
  списание или докупка; каждый товар попадает в алерт WMS;
- make_price_changes — 10 изменений цены на пару «магазин/товар» за 6 месяцев;
- make_sales — продажи за HISTORY_DAYS дней включительно с текущим днём:
  тренд по цели товара, сезонная волна, циклы по дням недели и праздники;
- make_price_history — ORM-строки из make_price_changes.

Все 20 товаров имеют сценарий-триггер: большинство ведут к изменению цены
(спрос растёт/падает или партия истекает), остальные — к докупке или списанию.
Данные детерминированы (random.Random(42)) — воспроизводимы между запусками.
Используется seed_db.py.
"""

import math
import random
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal, NamedTuple

from backend.app.models import (
    Barcode,
    Inventory,
    PriceHistory,
    Product,
    SalesHistory,
    Store,
    StoreProduct,
)
from backend.app.services.calculations import round_money
from backend.app.services.external_factors import (
    demand_multiplier_for,
    is_public_holiday,
    weather_for,
)

RNG_SEED = 42
HISTORY_DAYS = 180
PRICE_CHANGES_PER_PAIR = 10

SeedGoal = Literal["price_up", "price_down", "write_off", "reorder"]
SalesTrend = Literal["rising", "falling", "flat"]
PRICE_GOALS: frozenset[SeedGoal] = frozenset({"price_up", "price_down"})


MIN_STOCK_DAYS = 5
MIN_MIN_STOCK = 5


def min_stock_for(shelf_life_days: int) -> int:
    """Минимальный запас — около 20% срока годности, но не меньше 5 шт."""
    return max(MIN_MIN_STOCK, math.ceil(shelf_life_days / MIN_STOCK_DAYS))


@dataclass(frozen=True)
class CatalogItem:
    """Строка каталога: сценарий-триггер агента и тренд продаж."""

    name: str
    category: str
    base_cost: str
    shelf_life_days: int
    demand_weight: int
    goal: SeedGoal
    sales_trend: SalesTrend

    @property
    def min_stock(self) -> int:
        return min_stock_for(self.shelf_life_days)


class StoreProfile(NamedTuple):
    """Профиль магазина: доля дней с продажами, размер позиции в чеке, цена."""

    activity: float
    basket_size: float
    price_factor: Decimal


STORES = [
    ("Магазин «На Лесной»", "ул. Лесная, 12", "Москва"),
    ("Магазин «У Фонтанки»", "наб. Фонтанки, 34", "Санкт-Петербург"),
    ("Магазин «На Баумана»", "ул. Баумана, 8", "Казань"),
]

STORE_PROFILES = (
    StoreProfile(0.75, 1.55, Decimal("0.04")),
    StoreProfile(1.00, 1.00, Decimal("0.00")),
    StoreProfile(1.30, 0.70, Decimal("-0.04")),
)

CATALOG = [
    CatalogItem(
        "Сыр «Гауда», 300 г", "Молочные", "320.00", 45, 10, "price_down", "rising"
    ),
    CatalogItem("Гречка, 900 г", "Бакалея", "75.00", 365, 10, "price_down", "rising"),
    CatalogItem(
        "Макароны спагетти, 450 г", "Бакалея", "60.00", 365, 10, "price_down", "rising"
    ),
    CatalogItem(
        "Вода питьевая, 1.5 л", "Напитки", "35.00", 300, 25, "price_down", "rising"
    ),
    CatalogItem(
        "Чай чёрный, 25 пакетиков",
        "Горячие напитки",
        "120.00",
        365,
        10,
        "price_down",
        "rising",
    ),
    CatalogItem(
        "Кофе молотый, 250 г", "Горячие напитки", "320.00", 365, 8, "price_up", "rising"
    ),
    CatalogItem(
        "Какао, 400 г", "Горячие напитки", "180.00", 365, 8, "price_down", "rising"
    ),
    CatalogItem(
        "Печенье овсяное, 300 г",
        "Кондитерские",
        "85.00",
        90,
        12,
        "price_down",
        "rising",
    ),
    CatalogItem(
        "Шоколад молочный, 100 г",
        "Кондитерские",
        "80.00",
        180,
        12,
        "price_down",
        "rising",
    ),
    CatalogItem(
        "Пряники медовые, 400 г",
        "Кондитерские",
        "120.00",
        60,
        8,
        "price_down",
        "rising",
    ),
    CatalogItem(
        "Суп-пюре грибной, 500 г", "Бакалея", "130.00", 180, 8, "price_down", "falling"
    ),
    CatalogItem(
        "Лимонад классический, 1 л",
        "Напитки",
        "55.00",
        120,
        15,
        "price_down",
        "rising",
    ),
    CatalogItem(
        "Молоко 3.2%, 900 мл", "Молочные", "65.00", 14, 20, "price_down", "rising"
    ),
    CatalogItem(
        "Кефир 2.5%, 900 мл", "Молочные", "60.00", 10, 15, "price_down", "falling"
    ),
    CatalogItem("Хлеб бородинский", "Хлеб", "45.00", 3, 15, "price_down", "rising"),
    CatalogItem(
        "Филе куриное, охлаждённое", "Мясо", "260.00", 5, 12, "price_down", "falling"
    ),
    CatalogItem(
        "Сельдь слабосолёная, 300 г",
        "Праздничные",
        "220.00",
        10,
        8,
        "write_off",
        "falling",
    ),
    CatalogItem(
        "Клубника, 500 г", "Овощи и фрукты", "180.00", 5, 10, "price_down", "falling"
    ),
    CatalogItem(
        "Горошек зелёный, 400 г",
        "Праздничные",
        "70.00",
        365,
        10,
        "price_down",
        "falling",
    ),
    CatalogItem(
        "Икра красная, 140 г", "Праздничные", "650.00", 180, 4, "reorder", "flat"
    ),
]

GOAL_BY_NAME = {item.name: item.goal for item in CATALOG}
TREND_BY_NAME = {item.name: item.sales_trend for item in CATALOG}
DEMAND_WEIGHT_BY_NAME = {item.name: item.demand_weight for item in CATALOG}

PACK_SIZE_BY_CATEGORY = {
    "Молочные": 6,
    "Яйца": 10,
    "Хлеб": 6,
    "Мясо": 4,
    "Бакалея": 12,
    "Овощи и фрукты": 6,
    "Напитки": 6,
    "Горячие напитки": 6,
    "Праздничные": 12,
    "Кондитерские": 12,
}


def pack_size_for(category: str) -> int:
    """Кратность оптовой упаковки для категории (по умолчанию 1 шт.)."""
    return PACK_SIZE_BY_CATEGORY.get(category, 1)


CATEGORY_MARKUP = {
    "Молочные": Decimal("1.35"),
    "Яйца": Decimal("1.40"),
    "Хлеб": Decimal("1.50"),
    "Мясо": Decimal("1.40"),
    "Бакалея": Decimal("1.45"),
    "Овощи и фрукты": Decimal("1.50"),
    "Напитки": Decimal("1.60"),
    "Горячие напитки": Decimal("1.55"),
    "Праздничные": Decimal("1.55"),
    "Кондитерские": Decimal("1.50"),
}

CATEGORY_WEATHER_DEMAND = {
    "Мороженое": {
        "sunny": Decimal("1.70"),
        "rain": Decimal("0.55"),
        "snow": Decimal("0.35"),
    },
    "Напитки": {
        "sunny": Decimal("1.35"),
        "rain": Decimal("0.85"),
        "snow": Decimal("0.75"),
    },
    "Горячие напитки": {
        "sunny": Decimal("0.80"),
        "rain": Decimal("1.20"),
        "snow": Decimal("1.40"),
    },
    "Овощи и фрукты": {
        "sunny": Decimal("1.15"),
        "rain": Decimal("0.95"),
        "snow": Decimal("0.90"),
    },
    "Кондитерские": {
        "sunny": Decimal("0.95"),
        "rain": Decimal("1.10"),
        "snow": Decimal("1.05"),
    },
    "Хлеб": {
        "sunny": Decimal("1.00"),
        "rain": Decimal("1.05"),
        "snow": Decimal("1.05"),
    },
    "Бакалея": {
        "sunny": Decimal("1.00"),
        "rain": Decimal("1.00"),
        "snow": Decimal("1.05"),
    },
}

CATEGORY_HOLIDAY_DEMAND = {
    "Праздничные": Decimal("1.80"),
    "Напитки": Decimal("1.25"),
    "Кондитерские": Decimal("1.20"),
    "Мясо": Decimal("1.15"),
    "Овощи и фрукты": Decimal("1.10"),
    "Горячие напитки": Decimal("1.10"),
    "Молочные": Decimal("1.05"),
    "Хлеб": Decimal("1.05"),
}


def price_for(base_cost: Decimal, category: str) -> Decimal:
    """Розничная цена = себестоимость × наценка категории (1 знак)."""
    return round_money(base_cost * CATEGORY_MARKUP[category])


def product_demand_multiplier(day: date, product: Product) -> Decimal:
    """Спрос товара: общий множитель магазина × погода × праздник категории."""
    weather = weather_for(day)
    multiplier = demand_multiplier_for(day, weather)
    multiplier *= CATEGORY_WEATHER_DEMAND.get(product.category, {}).get(
        weather, Decimal("1.00")
    )
    if is_public_holiday(day):
        multiplier *= CATEGORY_HOLIDAY_DEMAND.get(product.category, Decimal("1.00"))
    return multiplier


def goal_for(product: Product) -> SeedGoal:
    """Сценарий-триггер товара из каталога (по умолчанию — докупка)."""
    return GOAL_BY_NAME.get(product.name, "reorder")


def sales_trend_for(product: Product) -> SalesTrend:
    """Тренд продаж товара из каталога (по умолчанию — стабильный)."""
    return TREND_BY_NAME.get(product.name, "flat")


def demand_weight_for(product: Product) -> int:
    """Интенсивность продаж из каталога (не зависит от минимального остатка)."""
    return DEMAND_WEIGHT_BY_NAME.get(product.name, max(1, product.min_stock))


def make_stores() -> list[Store]:
    """2–3 магазина сети (Приложение A, раздел 7)."""
    return [
        Store(name=name, address=address, city=city) for name, address, city in STORES
    ]


def make_products() -> list[Product]:
    """Каталог из 20 товаров, у каждого свой сценарий для агента."""
    return [
        Product(
            name=item.name,
            category=item.category,
            base_cost=round_money(Decimal(item.base_cost)),
            shelf_life_days=item.shelf_life_days,
            min_stock=item.min_stock,
            pack_size=pack_size_for(item.category),
        )
        for item in CATALOG
    ]


def make_barcodes(products: list[Product]) -> list[Barcode]:
    """Один EAN-подобный штрихкод на товар (уникальный, 13 цифр)."""
    return [
        Barcode(product_id=product.id, code=f"46{index:011d}")
        for index, product in enumerate(products, start=1)
    ]


def make_store_products(
    stores: list[Store],
    products: list[Product],
    rng: random.Random | None = None,
) -> list[StoreProduct]:
    """Цены магазинов: наценка категории + профиль магазина и разброс ±2%."""
    rng = rng or random.Random(RNG_SEED)
    rows: list[StoreProduct] = []
    for store_index, store in enumerate(stores):
        profile = STORE_PROFILES[store_index % len(STORE_PROFILES)]
        for product in products:
            base = price_for(product.base_cost, product.category)
            factor = profile.price_factor + Decimal(
                str(round(rng.uniform(-0.02, 0.02), 4))
            )
            rows.append(
                StoreProduct(
                    store_id=store.id,
                    product_id=product.id,
                    current_price=round_money(base * (1 + factor)),
                    is_active=True,
                )
            )
    return rows


def make_inventory(
    stores: list[Store],
    products: list[Product],
    *,
    today: date,
    rng: random.Random | None = None,
) -> list[Inventory]:
    """Партии остатков, сгруппированные по сценарию товара.

    - price_up: дефицит при растущем спросе, без риска истечения;
    - price_down: большой остаток с партией, истекающей в течение 3 дней;
    - write_off: просроченная партия и малый остаток;
    - reorder: дефицит при стабильном спросе и длинном сроке годности.

    Ниже минимального остатка — не больше четырёх товаров на магазин.
    """
    rng = rng or random.Random(RNG_SEED + 1)
    rows: list[Inventory] = []

    for store in stores:
        for product in products:
            goal = goal_for(product)
            min_stock = product.min_stock

            if goal == "price_down":
                batches = (
                    (
                        today + timedelta(days=rng.randint(1, 3)),
                        max(4, min_stock * rng.randint(2, 3)),
                    ),
                    (
                        today + timedelta(days=product.shelf_life_days),
                        max(2, min_stock // 2),
                    ),
                )
                for expiry_date, quantity in batches:
                    batch_date = expiry_date - timedelta(days=product.shelf_life_days)
                    rows.append(
                        Inventory(
                            store_id=store.id,
                            product_id=product.id,
                            quantity=quantity,
                            batch_date=batch_date,
                            expiry_date=expiry_date,
                        )
                    )
                continue

            if goal == "write_off":
                expired_expiry = today - timedelta(days=rng.randint(1, 3))
                batches = (
                    (
                        expired_expiry,
                        rng.randint(2, 4),
                    ),
                    (
                        today + timedelta(days=rng.randint(1, 3)),
                        max(1, min_stock // 5),
                    ),
                )
                for expiry_date, quantity in batches:
                    batch_date = expiry_date - timedelta(days=product.shelf_life_days)
                    rows.append(
                        Inventory(
                            store_id=store.id,
                            product_id=product.id,
                            quantity=quantity,
                            batch_date=batch_date,
                            expiry_date=expiry_date,
                        )
                    )
                continue

            share = (
                rng.uniform(0.35, 0.60)
                if goal == "price_up"
                else rng.uniform(0.25, 0.50)
            )
            quantity = max(1, int(min_stock * share))
            age = rng.randint(0, min(10, max(0, product.shelf_life_days // 3)))
            batch_date = today - timedelta(days=age)
            rows.append(
                Inventory(
                    store_id=store.id,
                    product_id=product.id,
                    quantity=quantity,
                    batch_date=batch_date,
                    expiry_date=batch_date + timedelta(days=product.shelf_life_days),
                )
            )
    return rows


def _price_levels(
    current: Decimal, goal: SeedGoal, rng: random.Random
) -> list[Decimal]:
    """Начальная цена плюс 10 уровней: рост, снижение или стабильность."""
    if goal == "price_up":
        start_factor = rng.uniform(0.78, 0.86)
    elif goal in ("price_down", "write_off"):
        start_factor = rng.uniform(1.16, 1.24)
    else:
        start_factor = rng.uniform(0.98, 1.02)

    start = round_money(current * Decimal(str(start_factor)))
    levels = [start]
    for step in range(1, PRICE_CHANGES_PER_PAIR):
        progress = Decimal(step) / Decimal(PRICE_CHANGES_PER_PAIR)
        base = start + (current - start) * progress
        jitter = base * Decimal(str(rng.uniform(-0.01, 0.01)))
        levels.append(round_money(base + jitter))
    levels.append(round_money(current))
    return levels


def make_price_changes(
    stores: list[Store],
    products: list[Product],
    prices: dict[tuple[int, int], Decimal],
    *,
    today: date,
    rng: random.Random | None = None,
) -> dict[tuple[int, int], list[tuple[date, Decimal, Decimal]]]:
    """10 дат и пар old_price/new_price на каждый товар в каждом магазине."""
    rng = rng or random.Random(RNG_SEED + 3)
    start = today - timedelta(days=HISTORY_DAYS - 1)
    result: dict[tuple[int, int], list[tuple[date, Decimal, Decimal]]] = {}

    for store in stores:
        for product in products:
            levels = _price_levels(
                prices[(store.id, product.id)], goal_for(product), rng
            )
            offsets = sorted(
                rng.sample(range(HISTORY_DAYS - 1), PRICE_CHANGES_PER_PAIR - 1)
            )
            offsets.append(HISTORY_DAYS - 1)
            result[(store.id, product.id)] = [
                (
                    start + timedelta(days=offset),
                    levels[index],
                    levels[index + 1],
                )
                for index, offset in enumerate(offsets)
            ]
    return result


def price_on(
    day: date,
    changes: list[tuple[date, Decimal, Decimal]],
    default: Decimal,
) -> Decimal:
    """Цена, действующая на дату: последнее изменение не позже дня продажи."""
    price = default
    for changed_at, _, new_price in changes:
        if changed_at > day:
            break
        price = new_price
    return price


def make_price_history(
    price_changes: dict[tuple[int, int], list[tuple[date, Decimal, Decimal]]],
) -> list[PriceHistory]:
    """ORM-строки истории цен из make_price_changes."""
    return [
        PriceHistory(
            store_id=store_id,
            product_id=product_id,
            old_price=old_price,
            new_price=new_price,
            changed_at=datetime.combine(changed_at, time(10), tzinfo=UTC),
            recommendation_id=None,
        )
        for (store_id, product_id), changes in price_changes.items()
        for changed_at, old_price, new_price in changes
    ]


def _sales_trend_multiplier(day_offset: int, trend: SalesTrend) -> Decimal:
    """Тренд спроса: ускорение в конце периода, чтобы был виден за 30 дней."""
    progress = Decimal(day_offset) / Decimal(HISTORY_DAYS - 1)
    if trend == "rising":
        return Decimal("0.40") + Decimal("1.70") * progress**2
    if trend == "falling":
        return Decimal("1.30") - Decimal("0.50") * progress**2
    return Decimal("1.00") + Decimal("0.05") * Decimal(
        str(math.sin(float(progress) * 2 * math.pi))
    )


def _seasonal_multiplier(day: date) -> Decimal:
    """Плавная годовая волна спроса с пиком летом."""
    angle = 2 * math.pi * (day.timetuple().tm_yday - 172) / 365
    return Decimal("1.00") + Decimal("0.10") * Decimal(str(math.sin(angle)))


def make_sales(
    stores: list[Store],
    products: list[Product],
    prices: dict[tuple[int, int], Decimal],
    *,
    today: date,
    rng: random.Random | None = None,
    price_changes: dict[tuple[int, int], list[tuple[date, Decimal, Decimal]]]
    | None = None,
) -> list[SalesHistory]:
    """Продажи за 180 дней включительно с сегодняшним днём.

    Спрос = недельный/праздничный цикл из external_factors × сезонная волна ×
    тренд продаж товара × небольшой шум. Текущий день всегда присутствует.
    """
    rng = rng or random.Random(RNG_SEED + 2)
    price_changes = price_changes or make_price_changes(
        stores, products, prices, today=today
    )
    rows: list[SalesHistory] = []
    start = today - timedelta(days=HISTORY_DAYS - 1)

    for store_index, store in enumerate(stores):
        profile = STORE_PROFILES[store_index % len(STORE_PROFILES)]
        for product in products:
            base_daily = max(
                1, round(demand_weight_for(product) / 4 * profile.basket_size)
            )
            trend = sales_trend_for(product)
            changes = price_changes[(store.id, product.id)]

            for day_offset in range(HISTORY_DAYS):
                day = start + timedelta(days=day_offset)
                if day_offset < HISTORY_DAYS - 1 and rng.random() > profile.activity:
                    continue

                multiplier = (
                    product_demand_multiplier(day, product)
                    * _sales_trend_multiplier(day_offset, trend)
                    * _seasonal_multiplier(day)
                )
                noise = Decimal(str(round(rng.uniform(0.94, 1.06), 3)))
                quantity = max(1, int(base_daily * multiplier * noise))
                sale_price = price_on(day, changes, prices[(store.id, product.id)])
                rows.append(
                    SalesHistory(
                        store_id=store.id,
                        product_id=product.id,
                        quantity_sold=quantity,
                        sale_price=sale_price,
                        sale_date=datetime.combine(day, time(12), tzinfo=UTC),
                    )
                )
    return rows
