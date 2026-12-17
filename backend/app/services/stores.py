"""Магазины — чтение справочника для `/stores` (SDD §3.1).

Не зависит от HTTP: возвращает ORM-строки, роутер маппит их в схему.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models import Store


async def list_stores(db: AsyncSession, *, store_ids: list[int]) -> list[Store]:
    """Магазины из списка доступных пользователю, по возрастанию id."""
    return list(
        (
            await db.scalars(
                select(Store).where(Store.id.in_(store_ids)).order_by(Store.id)
            )
        ).all()
    )
