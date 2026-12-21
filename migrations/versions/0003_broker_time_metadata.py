"""Persist original MT5 broker-time provenance on market records.

Revision ID: 0003_broker_time_metadata
Revises: 0002_m3_bar_fields
"""

import sqlalchemy as sa
from alembic import op

revision = "0003_broker_time_metadata"
down_revision = "0002_m3_bar_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "market_records",
        sa.Column("source_metadata", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
    )


def downgrade() -> None:
    op.drop_column("market_records", "source_metadata")
