"""Preserve MT5 tick-volume and spread fields on market bars.

Revision ID: 0002_m3_bar_fields
Revises: 0001_m2
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_m3_bar_fields"
down_revision = "0001_m2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "market_records",
        sa.Column("tick_volume", sa.BigInteger(), nullable=True),
    )
    op.add_column(
        "market_records",
        sa.Column("spread_points", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("market_records", "spread_points")
    op.drop_column("market_records", "tick_volume")
