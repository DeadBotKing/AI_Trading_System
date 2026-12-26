"""Bind immutable Agent 5 forecasts to their exact Agent 2 feature snapshots.

Revision ID: 0007_forecast_provenance
Revises: 0006_daily_risk_state
"""

import sqlalchemy as sa
from alembic import op

revision = "0007_forecast_provenance"
down_revision = "0006_daily_risk_state"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("forecasts", sa.Column("source_snapshot_id", sa.BigInteger(), nullable=True))
    op.add_column(
        "forecasts", sa.Column("source_feature_set_id", sa.BigInteger(), nullable=True)
    )
    op.add_column("forecasts", sa.Column("timeframe", sa.String(length=8), nullable=True))
    op.add_column("forecasts", sa.Column("forecast_kind", sa.String(length=24), nullable=True))
    op.add_column("forecasts", sa.Column("horizon_bars", sa.Integer(), nullable=True))
    op.add_column("forecasts", sa.Column("forecast_sha256", sa.String(length=64), nullable=True))

    op.create_foreign_key(
        "fk_forecasts_source_snapshot",
        "forecasts",
        "dataset_snapshots",
        ["source_snapshot_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_forecasts_source_feature_set",
        "forecasts",
        "feature_sets",
        ["source_feature_set_id"],
        ["id"],
    )
    op.create_unique_constraint("uq_forecast_sha256", "forecasts", ["forecast_sha256"])
    op.create_check_constraint(
        "ck_forecast_horizon_bars_positive",
        "forecasts",
        "horizon_bars IS NULL OR horizon_bars > 0",
    )
    op.create_check_constraint(
        "ck_forecast_kind",
        "forecasts",
        "forecast_kind IS NULL OR forecast_kind IN ('technical','scenario','statistical')",
    )
    op.create_check_constraint(
        "ck_forecast_timeframe",
        "forecasts",
        "timeframe IS NULL OR timeframe IN ('M1','M5','M15','M30','H1','H4','D1','W1')",
    )
    op.create_check_constraint(
        "ck_forecast_provenance_complete",
        "forecasts",
        "(source_snapshot_id IS NULL AND source_feature_set_id IS NULL "
        "AND timeframe IS NULL AND forecast_kind IS NULL AND horizon_bars IS NULL "
        "AND forecast_sha256 IS NULL) OR "
        "(source_snapshot_id IS NOT NULL AND source_feature_set_id IS NOT NULL "
        "AND timeframe IS NOT NULL AND forecast_kind IS NOT NULL "
        "AND horizon_bars IS NOT NULL AND forecast_sha256 IS NOT NULL)",
    )
    op.create_index(
        "ix_forecasts_source_snapshot",
        "forecasts",
        ["source_snapshot_id", "timeframe", "issued_at_utc"],
    )
    op.execute(
        """
        CREATE TRIGGER trg_forecasts_append_only
        BEFORE UPDATE OR DELETE ON forecasts
        FOR EACH ROW EXECUTE FUNCTION reject_immutable_row_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_forecasts_append_only ON forecasts")
    op.drop_index("ix_forecasts_source_snapshot", table_name="forecasts")
    op.drop_constraint("ck_forecast_provenance_complete", "forecasts", type_="check")
    op.drop_constraint("ck_forecast_timeframe", "forecasts", type_="check")
    op.drop_constraint("ck_forecast_kind", "forecasts", type_="check")
    op.drop_constraint("ck_forecast_horizon_bars_positive", "forecasts", type_="check")
    op.drop_constraint("uq_forecast_sha256", "forecasts", type_="unique")
    op.drop_constraint("fk_forecasts_source_feature_set", "forecasts", type_="foreignkey")
    op.drop_constraint("fk_forecasts_source_snapshot", "forecasts", type_="foreignkey")
    op.drop_column("forecasts", "forecast_sha256")
    op.drop_column("forecasts", "horizon_bars")
    op.drop_column("forecasts", "forecast_kind")
    op.drop_column("forecasts", "timeframe")
    op.drop_column("forecasts", "source_feature_set_id")
    op.drop_column("forecasts", "source_snapshot_id")
