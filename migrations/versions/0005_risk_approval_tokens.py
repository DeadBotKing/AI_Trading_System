"""Add single-use, proposal-bound risk approval tokens.

Revision ID: 0005_risk_approval_tokens
Revises: 0004_quant_feature_immutability
"""

import sqlalchemy as sa
from alembic import op

revision = "0005_risk_approval_tokens"
down_revision = "0004_quant_feature_immutability"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "risk_approval_tokens",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column(
            "proposal_sha256",
            sa.String(length=64),
            sa.ForeignKey("trade_proposals.proposal_sha256"),
            nullable=False,
        ),
        sa.Column("account_login", sa.String(length=32), nullable=False),
        sa.Column("account_server", sa.String(length=128), nullable=False),
        sa.Column("instrument", sa.String(length=32), nullable=False),
        sa.Column("side", sa.String(length=16), nullable=False),
        sa.Column("volume", sa.Numeric(24, 8), nullable=False),
        sa.Column("created_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at_utc", sa.DateTime(timezone=True)),
        sa.CheckConstraint("expires_at_utc > created_at_utc", name="ck_risk_token_expiry"),
        sa.CheckConstraint(
            "consumed_at_utc IS NULL OR consumed_at_utc >= created_at_utc",
            name="ck_risk_token_consumed_time",
        ),
    )
    op.create_index(
        "ix_risk_tokens_proposal_expiry",
        "risk_approval_tokens",
        ["proposal_sha256", "expires_at_utc"],
    )


def downgrade() -> None:
    op.drop_index("ix_risk_tokens_proposal_expiry", table_name="risk_approval_tokens")
    op.drop_table("risk_approval_tokens")
