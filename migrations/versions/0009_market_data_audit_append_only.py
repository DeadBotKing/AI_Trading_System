"""Enforce append-only semantics for the operational audit ledger.

Revision ID: 0009_market_data_audit_append_only
Revises: 0008_instrument_contract_history
"""

from alembic import op

revision = "0009_market_data_audit_append_only"
down_revision = "0008_instrument_contract_history"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TRIGGER trg_audit_events_append_only
        BEFORE UPDATE OR DELETE ON audit_events
        FOR EACH ROW EXECUTE FUNCTION reject_immutable_row_mutation();
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_audit_events_append_only ON audit_events"
    )
