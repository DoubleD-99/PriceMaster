"""Каталог товаров — чтение справочников для `/products` и `/barcodes` (SDD §3.1).

- list_products      — весь каталог по алфавиту;
- get_price          — активная цена товара в магазине;
- get_price_history  — история цен товара в магазине, новые сверху;
- find_by_barcode    — товар по штрихкоду.

Не зависит от HTTP: отсутствие записи возвращается как `None`, роутер сам
формирует 404 в формате SDD §6.2.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models import Barcode, PriceHistory, Product, StoreProduct


async def list_products(db: AsyncSession) -> list[Product]:
    """Каталог товаров по алфавиту."""
    return list((await db.scalars(select(Product).order_by(Product.name))).all())


async def get_price(
    db: AsyncSession, *, store_id: int, product_id: int
) -> StoreProduct | None:
    """Активная цена товара в магазине или `None`."""
    return await db.scalar(
        select(StoreProduct).where(
            StoreProduct.product_id == product_id,
            StoreProduct.store_id == store_id,
            StoreProduct.is_active.is_(True),
        )
    )


async def get_price_history(
    db: AsyncSession, *, store_id: int, product_id: int
) -> list[PriceHistory]:
    """История цен товара в магазине; новые изменения сверху."""
    return list(
        (
            await db.scalars(
                select(PriceHistory)
                .where(
                    PriceHistory.product_id == product_id,
                    PriceHistory.store_id == store_id,
                )
                .order_by(PriceHistory.changed_at.desc(), PriceHistory.id.desc())
            )
        ).all()
    )


async def find_by_barcode(db: AsyncSession, code: str) -> Product | None:
    """Товар по штрихкоду или `None`, если код не зарегистрирован."""
    return await db.scalar(
        select(Product)
        .join(Barcode, Barcode.product_id == Product.id)
        .where(Barcode.code == code)
    )
