"""Скрипт наполнения БД синтетическими данными (seed).

Запуск:  python -m backend.seed_db   (из корня репозитория)

Что делает (через services/synthetic_data.py и external_factors.py):
1. Создаёт схему таблиц (Base.metadata.create_all);
2. Очищает таблицы данных (идемпотентность: повторный запуск
   пересоздаёт набор, а не удваивает его);
3. Заполняет 3 магазина, каталог из 20 товаров, цены, остатки партиями;
   каждый товар имеет сценарий-триггер для агента (изменение цены — приоритет,
   докупка, списание) и попадает в алерт WMS;
4. Генерирует продажи за 6 месяцев (180 дней, включая текущий) с трендами,
   сезонной волной, циклами по дням недели и demand_multiplier, разбросом
   по среднему чеку и магазинам;
5. Генерирует 10 изменений цены на каждый товар в каждом магазине и
   external_factors на исторический период + будущие 2 недели;
6. Сохраняет пользователей (Individuals store_id временно снимается и
   восстанавливается после пересоздания магазинов) и гарантирует наличие
   `network_admin`; если его нет — создаёт и печатает сгенерированный пароль;
7. Рекомендации не создаются (генерируются через POST /recommendations/generate).

Данные детерминированы (seed=42) — воспроизводимы между запусками.
"""

import asyncio
import secrets
from datetime import UTC, datetime

from sqlalchemy import delete, func, select, text

from backend.app.core.passwords import hash_password
from backend.app.core.roles import Role
from backend.app.core.users import NETWORK_ADMIN_USERNAME
from backend.app.db.session import Base, SessionLocal, engine
from backend.app.models import (
    Barcode,
    ExternalFactor,
    Inventory,
    PriceHistory,
    PriceRecommendation,
    Product,
    SalesHistory,
    Store,
    StoreProduct,
    User,
)
from backend.app.services import external_factors, synthetic_data

# Дочерние таблицы — перед родительскими (FK restrict).
CLEANUP_ORDER = [
    PriceHistory,
    PriceRecommendation,
    Inventory,
    SalesHistory,
    ExternalFactor,
    StoreProduct,
    Barcode,
    Product,
    Store,
]

COUNTED = [
    Store,
    Product,
    Barcode,
    StoreProduct,
    Inventory,
    SalesHistory,
    PriceHistory,
    ExternalFactor,
    PriceRecommendation,
]


async def seed() -> tuple[dict[str, int], str | None]:
    """Пересоздать синтетические данные; вернуть счётчики и пароль admin при создании."""
    today = datetime.now(UTC).date()
    generated_password: str | None = None

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with SessionLocal() as db:
        user_refs = list(
            (
                await db.execute(
                    select(User.id, User.store_id).where(User.store_id.is_not(None))
                )
            ).all()
        )
        is_postgres = db.get_bind().dialect.name == "postgresql"
        fk_name = None
        if is_postgres:
            fk_name = await db.scalar(
                text(
                    """
                    SELECT c.conname
                    FROM pg_constraint c
                    JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey)
                    WHERE c.conrelid = 'users'::regclass
                      AND c.contype = 'f'
                      AND a.attname = 'store_id'
                    LIMIT 1
                    """
                )
            )
            if fk_name:
                await db.execute(text(f'ALTER TABLE users DROP CONSTRAINT "{fk_name}"'))
            if user_refs:
                await db.execute(
                    text("UPDATE users SET store_id = NULL WHERE store_id IS NOT NULL")
                )

        for model in CLEANUP_ORDER:
            await db.execute(delete(model))
            # Сброс serial-последовательностей: повторный seed даёт те же id
            # (важно для токенов, выданных до пересоздания данных).
            if is_postgres:
                await db.execute(
                    text("SELECT setval(pg_get_serial_sequence(:tbl, 'id'), 1, false)"),
                    {"tbl": model.__tablename__},
                )

        stores = synthetic_data.make_stores()
        db.add_all(stores)
        await db.flush()

        products = synthetic_data.make_products()
        db.add_all(products)
        await db.flush()

        db.add_all(synthetic_data.make_barcodes(products))
        await db.flush()

        store_products = synthetic_data.make_store_products(stores, products)
        db.add_all(store_products)
        await db.flush()
        prices = {
            (sp.store_id, sp.product_id): sp.current_price for sp in store_products
        }

        db.add_all(synthetic_data.make_inventory(stores, products, today=today))
        await db.flush()

        price_changes = synthetic_data.make_price_changes(
            stores, products, prices, today=today
        )
        db.add_all(
            synthetic_data.make_sales(
                stores, products, prices, today=today, price_changes=price_changes
            )
        )
        await db.flush()

        db.add_all(synthetic_data.make_price_history(price_changes))
        await db.flush()

        db.add_all(external_factors.generate([s.id for s in stores], today=today))
        await db.flush()

        store_ids = {s.id for s in stores}
        for user_id, old_store_id in user_refs:
            user = await db.get(User, user_id)
            if user is not None and old_store_id in store_ids:
                user.store_id = old_store_id
        if is_postgres and fk_name:
            await db.execute(
                text(
                    f'ALTER TABLE users ADD CONSTRAINT "{fk_name}" '
                    "FOREIGN KEY (store_id) REFERENCES stores(id) ON DELETE RESTRICT "
                    "NOT VALID"
                )
            )
            await db.execute(text(f'ALTER TABLE users VALIDATE CONSTRAINT "{fk_name}"'))

        has_admin = await db.scalar(
            select(User.id).where(
                func.lower(User.username) == NETWORK_ADMIN_USERNAME,
                User.role == Role.NETWORK_ADMIN.value,
            )
        )
        if has_admin is None:
            generated_password = secrets.token_urlsafe(18)
            db.add(
                User(
                    username=NETWORK_ADMIN_USERNAME,
                    password_hash=hash_password(generated_password),
                    role=Role.NETWORK_ADMIN.value,
                    store_id=None,
                    is_active=True,
                )
            )
        await db.commit()

        counts: dict[str, int] = {}
        for model in COUNTED:
            total = (
                await db.execute(select(func.count()).select_from(model))
            ).scalar_one()
            counts[model.__tablename__] = int(total)
        counts["users"] = int(
            (await db.execute(select(func.count()).select_from(User))).scalar_one()
        )
        return counts, generated_password


def main() -> None:
    counts, generated_password = asyncio.run(seed())
    width = max(len(name) for name in counts)
    print("Seed выполнен:")
    for name, total in counts.items():
        print(f"  {name.ljust(width)}  {total}")
    if generated_password:
        print(
            f"  network_admin создан: {NETWORK_ADMIN_USERNAME} / {generated_password}"
        )


if __name__ == "__main__":
    main()
