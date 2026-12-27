"""Preserve append-only point-in-time broker contract specifications.

Revision ID: 0008_instrument_contract_history
Revises: 0007_forecast_provenance
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008_instrument_contract_history"
down_revision = "0007_forecast_provenance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "instrument_contract_revisions",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "instrument_id",
            sa.Integer(),
            sa.ForeignKey("instruments.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("revision_no", sa.Integer(), nullable=False),
        sa.Column("broker_symbol", sa.String(length=64), nullable=True),
        sa.Column("base_currency", sa.String(length=12), nullable=True),
        sa.Column("quote_currency", sa.String(length=12), nullable=True),
        sa.Column(
            "contract_spec",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
        ),
        sa.Column("contract_sha256", sa.String(length=64), nullable=True),
        sa.Column("observed_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_at_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(length=128), nullable=False),
        sa.CheckConstraint(
            "revision_no >= 1",
            name="ck_instrument_contract_revision_positive",
        ),
        sa.CheckConstraint(
            "contract_sha256 IS NULL OR length(contract_sha256) = 64",
            name="ck_instrument_contract_hash_length",
        ),
        sa.UniqueConstraint(
            "instrument_id",
            "revision_no",
            name="uq_instrument_contract_revision",
        ),
        sa.UniqueConstraint(
            "instrument_id",
            "observed_at_utc",
            name="uq_instrument_contract_observed_at",
        ),
    )
    op.create_index(
        "ix_instrument_contract_pit",
        "instrument_contract_revisions",
        ["instrument_id", "observed_at_utc", "revision_no"],
    )
    op.execute(
        """
        INSERT INTO instrument_contract_revisions (
            instrument_id, revision_no, broker_symbol, base_currency, quote_currency,
            contract_spec, contract_sha256, observed_at_utc, recorded_at_utc, source
        )
        SELECT
            id, 1, broker_symbol, base_currency, quote_currency,
            contract_spec, NULL, effective_from_utc, effective_from_utc,
            'legacy_instrument_snapshot'
        FROM instruments
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_instrument_contract_revisions_append_only
        BEFORE UPDATE OR DELETE ON instrument_contract_revisions
        FOR EACH ROW EXECUTE FUNCTION reject_immutable_row_mutation();
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_instrument_contract_revisions_append_only "
        "ON instrument_contract_revisions"
    )
    op.drop_index(
        "ix_instrument_contract_pit",
        table_name="instrument_contract_revisions",
    )
    op.drop_table("instrument_contract_revisions")
