"""Protect append-only Agent 4 news assessments.

Revision ID: 0009_news_assessment_immutable
Revises: 0008_instrument_contract_history
"""

from alembic import op

revision = "0009_news_assessment_immutable"
down_revision = "0008_instrument_contract_history"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_news_assessment_revision_model_created",
        "news_assessments",
        ["article_revision_id", "model_version", "created_at_utc", "id"],
    )
    op.execute(
        """
        CREATE TRIGGER trg_news_assessments_append_only
        BEFORE UPDATE OR DELETE ON news_assessments
        FOR EACH ROW EXECUTE FUNCTION reject_immutable_row_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_news_assessments_append_only ON news_assessments")
    op.drop_index(
        "ix_news_assessment_revision_model_created",
        table_name="news_assessments",
    )
