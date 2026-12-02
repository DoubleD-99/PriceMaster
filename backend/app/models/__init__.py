"""ORM-модели (SQLAlchemy 2.0) — 10 таблиц (SDD, Приложение A, раздел 12).

Модели:
- User             -> users               (логины, роли и привязка к магазину)
- Store            -> stores              (магазины, 2–3 шт.)
- Product          -> products            (общий каталог товаров)
- Barcode          -> barcodes            (штрихкоды товаров)
- StoreProduct     -> store_products      (цены и min_stock на магазин)
- Inventory        -> inventory           (остатки, партии batch_date/expiry_date)
- SalesHistory     -> sales_history       (история продаж)
- PriceHistory     -> price_history       (история изменений цен)
- ExternalFactor   -> external_factors    (погода/праздник/demand_multiplier)
- PriceRecommendation -> price_recommendations (рекомендации агента)

Колонки, типы и связи — строго по SDD, Приложение A, раздел 12:
- store_id (FK) во всех транзакционных таблицах: inventory, sales_history,
  price_history, price_recommendations (изоляция магазинов — раздел 7);
- price_history.recommendation_id — FK на price_recommendations, nullable
  (ручное изменение цены оставляет поле пустым).
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.core.roles import Role
from backend.app.db.session import Base


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('storekeeper', 'store_admin', 'network_admin')",
            name="ck_users_role_valid",
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20))
    store_id: Mapped[int | None] = mapped_column(
        ForeignKey("stores.id", ondelete="restrict"), nullable=True, index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    token_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    @property
    def role_enum(self) -> Role:
        return Role(self.role)


class Store(Base):
    __tablename__ = "stores"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    address: Mapped[str] = mapped_column(String(255))
    city: Mapped[str] = mapped_column(String(100))


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("pack_size >= 1", name="ck_products_pack_size_positive"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    category: Mapped[str] = mapped_column(String(100))
    base_cost: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    shelf_life_days: Mapped[int] = mapped_column(Integer)
    min_stock: Mapped[int] = mapped_column(Integer, default=0)
    pack_size: Mapped[int] = mapped_column(Integer, default=1)


class StoreProduct(Base):
    __tablename__ = "store_products"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="restrict")
    )
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id", ondelete="restrict"))
    current_price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Barcode(Base):
    __tablename__ = "barcodes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="restrict")
    )
    code: Mapped[str] = mapped_column(String(50), unique=True, index=True)


class Inventory(Base):
    __tablename__ = "inventory"
    __table_args__ = (
        CheckConstraint("quantity >= 0", name="ck_inventory_quantity_non_negative"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="restrict"), index=True
    )
    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="restrict"), index=True
    )
    quantity: Mapped[int] = mapped_column(Integer)
    batch_date: Mapped[date] = mapped_column(Date, index=True)
    expiry_date: Mapped[date] = mapped_column(Date)


class SalesHistory(Base):
    __tablename__ = "sales_history"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="restrict"), index=True
    )
    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="restrict"), index=True
    )
    quantity_sold: Mapped[int] = mapped_column(Integer)
    sale_price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    sale_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class PriceHistory(Base):
    __tablename__ = "price_history"
    __table_args__ = (
        Index("ix_price_history_store_id", "store_id"),
        Index("ix_price_history_product_id", "product_id"),
        Index("ix_price_history_changed_at", "changed_at"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="restrict")
    )
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id", ondelete="restrict"))
    old_price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    new_price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    recommendation_id: Mapped[int | None] = mapped_column(
        ForeignKey("price_recommendations.id"), nullable=True
    )


class ExternalFactor(Base):
    __tablename__ = "external_factors"
    __table_args__ = (
        Index("ix_external_factors_store_id", "store_id"),
        Index("ix_external_factors_date", "date"),
        Index("ix_external_factors_store_date", "store_id", "date"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id", ondelete="restrict"))
    date: Mapped[date] = mapped_column(Date)
    weather_condition: Mapped[str] = mapped_column(String(50))
    is_holiday: Mapped[bool] = mapped_column(Boolean, default=False)
    demand_multiplier: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=1.0)


class PriceRecommendation(Base):
    __tablename__ = "price_recommendations"
    __table_args__ = (
        Index("ix_price_recommendations_store_id", "store_id"),
        Index("ix_price_recommendations_store_status", "store_id", "status"),
        Index("ix_price_recommendations_created_at", "created_at"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="restrict")
    )
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id", ondelete="restrict"))
    action_type: Mapped[str] = mapped_column(String(50))
    recommended_value: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    reasoning: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    expected_impact: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
