"""squashed schema changes: drop confidence, add pack_size, add users

Revision ID: e4f5a6b7c8d9
Revises: a7b8c9d0e1f2
Create Date: 2026-11-30 14:40:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e4f5a6b7c8d9"
down_revision: str | Sequence[str] | None = "a7b8c9d0e1f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_column("price_recommendations", "confidence")
    op.add_column(
        "products",
        sa.Column("pack_size", sa.Integer(), nullable=False, server_default="1"),
    )
    op.create_check_constraint(
        "ck_products_pack_size_positive", "products", "pack_size >= 1"
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(100), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("store_id", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["store_id"], ["stores.id"], ondelete="restrict"),
        sa.CheckConstraint(
            "role IN ('storekeeper', 'store_admin', 'network_admin')",
            name="ck_users_role_valid",
        ),
    )
    op.create_index("ix_users_username", "users", ["username"], unique=True)
    op.create_index("ix_users_store_id", "users", ["store_id"])


def downgrade() -> None:
    op.drop_index("ix_users_store_id", table_name="users")
    op.drop_index("ix_users_username", "users")
    op.drop_table("users")
    op.drop_constraint("ck_products_pack_size_positive", "products", type_="check")
    op.drop_column("products", "pack_size")
    op.add_column(
        "price_recommendations",
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0"),
    )
