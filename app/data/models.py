"""Relational persistence models for the ten v1 data domains."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import JSON

JsonDocument = JSON().with_variant(JSONB(), "postgresql")
BigIntId = BigInteger().with_variant(Integer, "sqlite")


class Base(DeclarativeBase):
    pass


class Instrument(Base):
    __tablename__ = "instruments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    internal_symbol: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    broker_symbol: Mapped[str | None] = mapped_column(String(64))
    asset_class: Mapped[str] = mapped_column(String(32), nullable=False)
    base_currency: Mapped[str | None] = mapped_column(String(12))
    quote_currency: Mapped[str | None] = mapped_column(String(12))
    contract_spec: Mapped[dict[str, Any]] = mapped_column(
        JsonDocument, nullable=False, default=dict
    )
    effective_from_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    effective_to_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InstrumentContractRevision(Base):
    __tablename__ = "instrument_contract_revisions"
    __table_args__ = (
        UniqueConstraint("instrument_id", "revision_no", name="uq_instrument_contract_revision"),
        UniqueConstraint(
            "instrument_id", "observed_at_utc", name="uq_instrument_contract_observed_at"
        ),
        CheckConstraint("revision_no >= 1", name="ck_instrument_contract_revision_positive"),
        CheckConstraint(
            "contract_sha256 IS NULL OR length(contract_sha256) = 64",
            name="ck_instrument_contract_hash_length",
        ),
        Index(
            "ix_instrument_contract_pit",
            "instrument_id",
            "observed_at_utc",
            "revision_no",
        ),
    )
    id: Mapped[int] = mapped_column(BigIntId, primary_key=True)
    instrument_id: Mapped[int] = mapped_column(
        BigIntId,
        ForeignKey("instruments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    revision_no: Mapped[int] = mapped_column(Integer, nullable=False)
    broker_symbol: Mapped[str | None] = mapped_column(String(64))
    base_currency: Mapped[str | None] = mapped_column(String(12))
    quote_currency: Mapped[str | None] = mapped_column(String(12))
    contract_spec: Mapped[dict[str, Any]] = mapped_column(JsonDocument, nullable=False)
    contract_sha256: Mapped[str | None] = mapped_column(String(64))
    observed_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(128), nullable=False)


class MarketRecord(Base):
    __tablename__ = "market_records"
    __table_args__ = (
        UniqueConstraint("record_key", "revision_no", name="uq_market_record_revision"),
        CheckConstraint("revision_no >= 1", name="ck_market_revision_positive"),
        CheckConstraint("record_kind IN ('tick','bar')", name="ck_market_record_kind"),
        CheckConstraint(
            "available_at_utc >= event_time_utc", name="ck_market_available_after_event"
        ),
        CheckConstraint(
            "(bid IS NULL OR ask IS NULL OR ask >= bid)", name="ck_market_quote_spread"
        ),
        CheckConstraint("(high IS NULL OR low IS NULL OR high >= low)", name="ck_market_bar_range"),
        Index("ix_market_pit", "instrument", "timeframe", "event_time_utc", "available_at_utc"),
    )
    id: Mapped[int] = mapped_column(BigIntId, primary_key=True)
    record_key: Mapped[str] = mapped_column(String(160), nullable=False)
    revision_no: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    record_kind: Mapped[str] = mapped_column(String(8), nullable=False)
    instrument: Mapped[str] = mapped_column(String(32), nullable=False)
    timeframe: Mapped[str | None] = mapped_column(String(8))
    event_time_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    available_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    bid: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    ask: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    open: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    high: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    low: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    close: Mapped[Decimal | None] = mapped_column(Numeric(24, 10))
    volume: Mapped[Decimal | None] = mapped_column(Numeric(28, 10))
    tick_volume: Mapped[int | None] = mapped_column(BigInteger)
    spread_points: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(128), nullable=False)
    quality_flags: Mapped[list[str]] = mapped_column(JsonDocument, nullable=False, default=list)
    source_metadata: Mapped[dict[str, Any]] = mapped_column(
        JsonDocument, nullable=False, default=dict
    )


class NewsSource(Base):
    __tablename__ = "news_sources"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    provider: Mapped[str] = mapped_column(String(128), nullable=False)
    terms_reference: Mapped[str | None] = mapped_column(Text)
    reliability_metadata: Mapped[dict[str, Any]] = mapped_column(
        JsonDocument, nullable=False, default=dict
    )


class NewsArticleRevision(Base):
    __tablename__ = "news_article_revisions"
    __table_args__ = (
        UniqueConstraint("article_key", "revision_no", name="uq_news_article_revision"),
        CheckConstraint("revision_no >= 1", name="ck_news_revision_positive"),
        CheckConstraint(
            "ingested_at_utc >= published_at_utc", name="ck_news_ingested_after_published"
        ),
        Index("ix_news_pit", "article_key", "published_at_utc", "ingested_at_utc"),
    )
    id: Mapped[int] = mapped_column(BigIntId, primary_key=True)
    article_key: Mapped[str] = mapped_column(String(256), nullable=False)
    revision_no: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    source_id: Mapped[int] = mapped_column(ForeignKey("news_sources.id"), nullable=False)
    published_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ingested_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    corrected_at_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    language: Mapped[str | None] = mapped_column(String(12))
    url: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    content_reference: Mapped[str | None] = mapped_column(Text)


class NewsAssessment(Base):
    __tablename__ = "news_assessments"
    __table_args__ = (
        Index(
            "ix_news_assessment_revision_model_created",
            "article_revision_id",
            "model_version",
            "created_at_utc",
            "id",
        ),
    )
    id: Mapped[int] = mapped_column(BigIntId, primary_key=True)
    article_revision_id: Mapped[int] = mapped_column(
        ForeignKey("news_article_revisions.id"), nullable=False
    )
    model_version: Mapped[str] = mapped_column(String(128), nullable=False)
    assessment: Mapped[dict[str, Any]] = mapped_column(JsonDocument, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class DatasetSnapshot(Base):
    __tablename__ = "dataset_snapshots"
    id: Mapped[int] = mapped_column(BigIntId, primary_key=True)
    snapshot_key: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    snapshot_sha256: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    as_of_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    query_spec: Mapped[dict[str, Any]] = mapped_column(JsonDocument, nullable=False)
    member_manifest: Mapped[list[dict[str, Any]]] = mapped_column(
        JsonDocument, nullable=False, default=list
    )


class FeatureSet(Base):
    __tablename__ = "feature_sets"
    __table_args__ = (
        UniqueConstraint(
            "source_snapshot_id",
            "instrument",
            "timeframe",
            "feature_version",
            name="uq_feature_set_snapshot_identity",
        ),
    )
    id: Mapped[int] = mapped_column(BigIntId, primary_key=True)
    instrument: Mapped[str] = mapped_column(String(32), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    as_of_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    feature_version: Mapped[str] = mapped_column(String(128), nullable=False)
    source_snapshot_id: Mapped[int] = mapped_column(
        ForeignKey("dataset_snapshots.id"), nullable=False
    )
    feature_values: Mapped[dict[str, Any]] = mapped_column(
        "feature_values", JsonDocument, nullable=False
    )


class Forecast(Base):
    __tablename__ = "forecasts"
    __table_args__ = (
        UniqueConstraint("forecast_sha256", name="uq_forecast_sha256"),
        Index(
            "ix_forecasts_source_snapshot",
            "source_snapshot_id",
            "timeframe",
            "issued_at_utc",
        ),
        CheckConstraint(
            "horizon_bars IS NULL OR horizon_bars > 0",
            name="ck_forecast_horizon_bars_positive",
        ),
        CheckConstraint(
            "forecast_kind IS NULL OR forecast_kind IN ('technical','scenario','statistical')",
            name="ck_forecast_kind",
        ),
        CheckConstraint(
            "timeframe IS NULL OR timeframe IN ('M1','M5','M15','M30','H1','H4','D1','W1')",
            name="ck_forecast_timeframe",
        ),
        CheckConstraint(
            "(source_snapshot_id IS NULL AND source_feature_set_id IS NULL "
            "AND timeframe IS NULL AND forecast_kind IS NULL AND horizon_bars IS NULL "
            "AND forecast_sha256 IS NULL) OR "
            "(source_snapshot_id IS NOT NULL AND source_feature_set_id IS NOT NULL "
            "AND timeframe IS NOT NULL AND forecast_kind IS NOT NULL "
            "AND horizon_bars IS NOT NULL AND forecast_sha256 IS NOT NULL)",
            name="ck_forecast_provenance_complete",
        ),
    )
    id: Mapped[int] = mapped_column(BigIntId, primary_key=True)
    instrument: Mapped[str] = mapped_column(String(32), nullable=False)
    horizon: Mapped[str] = mapped_column(String(32), nullable=False)
    issued_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    target_time_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    model_version: Mapped[str] = mapped_column(String(128), nullable=False)
    forecast_values: Mapped[dict[str, Any]] = mapped_column(
        "forecast_values", JsonDocument, nullable=False
    )
    source_snapshot_id: Mapped[int | None] = mapped_column(
        ForeignKey("dataset_snapshots.id"), nullable=True
    )
    source_feature_set_id: Mapped[int | None] = mapped_column(
        ForeignKey("feature_sets.id"), nullable=True
    )
    timeframe: Mapped[str | None] = mapped_column(String(8), nullable=True)
    forecast_kind: Mapped[str | None] = mapped_column(String(24), nullable=True)
    horizon_bars: Mapped[int | None] = mapped_column(Integer, nullable=True)
    forecast_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)


class TradeProposalRecord(Base):
    __tablename__ = "trade_proposals"
    id: Mapped[int] = mapped_column(BigIntId, primary_key=True)
    correlation_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    proposal_sha256: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    instrument: Mapped[str] = mapped_column(String(32), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JsonDocument, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RiskDecisionRecord(Base):
    __tablename__ = "risk_decisions"
    id: Mapped[int] = mapped_column(BigIntId, primary_key=True)
    proposal_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    approved: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reason_codes: Mapped[list[str]] = mapped_column(JsonDocument, nullable=False, default=list)
    payload: Mapped[dict[str, Any]] = mapped_column(JsonDocument, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class DailyRiskState(Base):
    __tablename__ = "daily_risk_states"
    __table_args__ = (
        UniqueConstraint(
            "account_login", "account_server", "trading_date", name="uq_daily_risk_account_day"
        ),
        CheckConstraint("opening_balance > 0", name="ck_daily_risk_opening_balance"),
        CheckConstraint("opening_equity > 0", name="ck_daily_risk_opening_equity"),
        CheckConstraint("peak_equity >= opening_equity", name="ck_daily_risk_peak_equity"),
        CheckConstraint("last_equity > 0", name="ck_daily_risk_last_equity"),
    )
    id: Mapped[int] = mapped_column(BigIntId, primary_key=True)
    account_login: Mapped[str] = mapped_column(String(32), nullable=False)
    account_server: Mapped[str] = mapped_column(String(128), nullable=False)
    trading_date: Mapped[date] = mapped_column(Date, nullable=False)
    opening_balance: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    opening_equity: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    peak_equity: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    last_equity: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RiskApprovalToken(Base):
    __tablename__ = "risk_approval_tokens"
    __table_args__ = (
        CheckConstraint("expires_at_utc > created_at_utc", name="ck_risk_token_expiry"),
        CheckConstraint(
            "consumed_at_utc IS NULL OR consumed_at_utc >= created_at_utc",
            name="ck_risk_token_consumed_time",
        ),
        Index("ix_risk_tokens_proposal_expiry", "proposal_sha256", "expires_at_utc"),
    )
    id: Mapped[int] = mapped_column(BigIntId, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    proposal_sha256: Mapped[str] = mapped_column(
        ForeignKey("trade_proposals.proposal_sha256"), nullable=False
    )
    account_login: Mapped[str] = mapped_column(String(32), nullable=False)
    account_server: Mapped[str] = mapped_column(String(128), nullable=False)
    instrument: Mapped[str] = mapped_column(String(32), nullable=False)
    side: Mapped[str] = mapped_column(String(16), nullable=False)
    volume: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TradingEvent(Base):
    __tablename__ = "trading_events"
    id: Mapped[int] = mapped_column(BigIntId, primary_key=True)
    event_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    broker_ticket: Mapped[str | None] = mapped_column(String(64))
    correlation_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    occurred_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JsonDocument, nullable=False)


class ResearchArtifact(Base):
    __tablename__ = "research_artifacts"
    id: Mapped[int] = mapped_column(BigIntId, primary_key=True)
    artifact_kind: Mapped[str] = mapped_column(String(24), nullable=False)
    version_key: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    parent_version_key: Mapped[str | None] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JsonDocument, nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"
    id: Mapped[int] = mapped_column(BigIntId, primary_key=True)
    run_key: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    dataset_snapshot_id: Mapped[int] = mapped_column(
        ForeignKey("dataset_snapshots.id"), nullable=False
    )
    protocol_version: Mapped[str] = mapped_column(String(128), nullable=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JsonDocument, nullable=False)


class FrozenPrediction(Base):
    __tablename__ = "frozen_predictions"
    __table_args__ = (
        UniqueConstraint(
            "evaluation_run_id", "prediction_hash", name="uq_frozen_prediction_run_hash"
        ),
    )
    id: Mapped[int] = mapped_column(BigIntId, primary_key=True)
    evaluation_run_id: Mapped[int] = mapped_column(ForeignKey("evaluation_runs.id"), nullable=False)
    prediction_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    frozen_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JsonDocument, nullable=False)


class CycleCheckpointRecord(Base):
    __tablename__ = "cycle_checkpoints"
    __table_args__ = (CheckConstraint("version >= 0", name="ck_cycle_checkpoint_version"),)
    correlation_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    last_event: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)


class DurableJob(Base):
    __tablename__ = "durable_jobs"
    __table_args__ = (
        Index("ix_durable_jobs_claim", "status", "available_at_utc"),
        CheckConstraint("attempts >= 0", name="ck_durable_job_attempts"),
    )
    id: Mapped[int] = mapped_column(BigIntId, primary_key=True)
    job_type: Mapped[str] = mapped_column(String(96), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    available_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    locked_until_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    payload: Mapped[dict[str, Any]] = mapped_column(JsonDocument, nullable=False)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(BigIntId, primary_key=True)
    actor: Mapped[str] = mapped_column(String(96), nullable=False)
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    correlation_id: Mapped[str | None] = mapped_column(String(128), index=True)
    occurred_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JsonDocument, nullable=False)


class SupervisorRecord(Base):
    __tablename__ = "supervisor_records"
    __table_args__ = (
        UniqueConstraint(
            "record_kind",
            "decision_snapshot_hash",
            "stage",
            "content_hash",
            name="uq_supervisor_record_stage_hash",
        ),
    )
    id: Mapped[int] = mapped_column(BigIntId, primary_key=True)
    record_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    decision_snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    stage: Mapped[str] = mapped_column(String(24), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JsonDocument, nullable=False)
