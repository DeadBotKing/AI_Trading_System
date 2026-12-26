"""Make quantitative feature outputs immutable and unique per source snapshot.

Revision ID: 0004_quant_feature_immutability
Revises: 0003_broker_time_metadata
"""

from alembic import op

revision = "0004_quant_feature_immutability"
down_revision = "0003_broker_time_metadata"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_feature_set_snapshot_identity",
        "feature_sets",
        ["source_snapshot_id", "instrument", "timeframe", "feature_version"],
    )
    op.execute(
        """
        CREATE TRIGGER trg_feature_sets_append_only
        BEFORE UPDATE OR DELETE ON feature_sets
        FOR EACH ROW EXECUTE FUNCTION reject_immutable_row_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_feature_sets_append_only ON feature_sets")
    op.drop_constraint(
        "uq_feature_set_snapshot_identity",
        "feature_sets",
        type_="unique",
    )
