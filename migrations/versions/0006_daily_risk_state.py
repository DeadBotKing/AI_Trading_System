"""Persist daily account equity and drawdown baselines.

Revision ID: 0006_daily_risk_state
Revises: 0005_risk_approval_tokens
"""

import sqlalchemy as sa
from alembic import op

revision = "0006_daily_risk_state"
down_revision = "0005_risk_approval_tokens"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "daily_risk_states",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("account_login", sa.String(length=32), nullable=False),
        sa.Column("account_server", sa.String(length=128), nullable=False),
        sa.Column("trading_date", sa.Date(), nullable=False),
        sa.Column("opening_balance", sa.Numeric(24, 8), nullable=False),
        sa.Column("opening_equity", sa.Numeric(24, 8), nullable=False),
        sa.Column("peak_equity", sa.Numeric(24, 8), nullable=False),
        sa.Column("last_equity", sa.Numeric(24, 8), nullable=False),
        sa.Column("updated_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "account_login",
            "account_server",
            "trading_date",
            name="uq_daily_risk_account_day",
        ),
        sa.CheckConstraint("opening_balance > 0", name="ck_daily_risk_opening_balance"),
        sa.CheckConstraint("opening_equity > 0", name="ck_daily_risk_opening_equity"),
        sa.CheckConstraint("peak_equity >= opening_equity", name="ck_daily_risk_peak_equity"),
        sa.CheckConstraint("last_equity > 0", name="ck_daily_risk_last_equity"),
    )


def downgrade() -> None:
    op.drop_table("daily_risk_states")
