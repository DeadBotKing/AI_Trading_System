"""Read-only dashboard query layer over immutable application records."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.data.models import (
    AuditEvent,
    CycleCheckpointRecord,
    DailyRiskState,
    DurableJob,
    EvaluationRun,
    Forecast,
    FrozenPrediction,
    MarketRecord,
    NewsArticleRevision,
    NewsAssessment,
    NewsSource,
    ResearchArtifact,
    RiskDecisionRecord,
    SupervisorRecord,
    TradeProposalRecord,
    TradingEvent,
)
from app.data.point_in_time import active_market_record_key_filter


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC).isoformat()
    return value.astimezone(UTC).isoformat()


def _bounded_limit(limit: int) -> int:
    if not 1 <= limit <= 200:
        raise ValueError("limit must be between 1 and 200")
    return limit


def market_records(
    session: Session,
    *,
    instrument: str | None = None,
    timeframe: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    statement = (
        select(MarketRecord)
        .where(active_market_record_key_filter())
        .order_by(
            MarketRecord.available_at_utc.desc(),
            MarketRecord.id.desc(),
        )
    )
    if instrument:
        statement = statement.where(MarketRecord.instrument == instrument.strip())
    if timeframe:
        statement = statement.where(MarketRecord.timeframe == timeframe.strip())
    rows = session.scalars(statement.limit(_bounded_limit(limit))).all()
    return [
        {
            "id": row.id,
            "instrument": row.instrument,
            "timeframe": row.timeframe,
            "record_kind": row.record_kind,
            "event_time_utc": _iso(row.event_time_utc),
            "available_at_utc": _iso(row.available_at_utc),
            "bid": str(row.bid) if row.bid is not None else None,
            "ask": str(row.ask) if row.ask is not None else None,
            "open": str(row.open) if row.open is not None else None,
            "high": str(row.high) if row.high is not None else None,
            "low": str(row.low) if row.low is not None else None,
            "close": str(row.close) if row.close is not None else None,
            "spread_points": row.spread_points,
            "source": row.source,
            "quality_flags": row.quality_flags,
        }
        for row in rows
    ]


def news_revisions(session: Session, *, limit: int = 50) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(NewsArticleRevision)
        .order_by(NewsArticleRevision.ingested_at_utc.desc(), NewsArticleRevision.id.desc())
        .limit(_bounded_limit(limit))
    ).all()
    if not rows:
        return []
    source_ids = {row.source_id for row in rows}
    sources = session.scalars(select(NewsSource).where(NewsSource.id.in_(source_ids))).all()
    source_map = {source.id: source for source in sources}
    revision_ids = [row.id for row in rows]
    assessments = session.scalars(
        select(NewsAssessment)
        .where(NewsAssessment.article_revision_id.in_(revision_ids))
        .order_by(NewsAssessment.created_at_utc.desc(), NewsAssessment.id.desc())
    ).all()
    assessment_map: dict[int, dict[str, Any]] = {}
    for assessment in assessments:
        assessment_map.setdefault(
            assessment.article_revision_id,
            {
                "model_version": assessment.model_version,
                "created_at_utc": _iso(assessment.created_at_utc),
                "assessment": assessment.assessment,
            },
        )
    return [
        {
            "id": row.id,
            "article_key": row.article_key,
            "revision_no": row.revision_no,
            "source_key": source_map[row.source_id].source_key
            if row.source_id in source_map
            else None,
            "provider": source_map[row.source_id].provider if row.source_id in source_map else None,
            "published_at_utc": _iso(row.published_at_utc),
            "ingested_at_utc": _iso(row.ingested_at_utc),
            "language": row.language,
            "url": row.url,
            "status": row.status,
            "content_hash": row.content_hash,
            "assessment": assessment_map.get(row.id),
        }
        for row in rows
    ]


def forecasts(session: Session, *, limit: int = 50) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(Forecast)
        .order_by(Forecast.issued_at_utc.desc(), Forecast.id.desc())
        .limit(_bounded_limit(limit))
    ).all()
    return [
        {
            "id": row.id,
            "instrument": row.instrument,
            "horizon": row.horizon,
            "timeframe": row.timeframe,
            "forecast_kind": row.forecast_kind,
            "horizon_bars": row.horizon_bars,
            "forecast_sha256": row.forecast_sha256,
            "source_snapshot_id": row.source_snapshot_id,
            "source_feature_set_id": row.source_feature_set_id,
            "issued_at_utc": _iso(row.issued_at_utc),
            "target_time_utc": _iso(row.target_time_utc),
            "model_version": row.model_version,
            "forecast_values": row.forecast_values,
        }
        for row in rows
    ]


def decisions(session: Session, *, limit: int = 50) -> list[dict[str, Any]]:
    proposals = session.scalars(
        select(TradeProposalRecord)
        .order_by(TradeProposalRecord.created_at_utc.desc(), TradeProposalRecord.id.desc())
        .limit(_bounded_limit(limit))
    ).all()
    if not proposals:
        return []
    proposal_hashes = [row.proposal_sha256 for row in proposals]
    risk_rows = session.scalars(
        select(RiskDecisionRecord)
        .where(RiskDecisionRecord.proposal_sha256.in_(proposal_hashes))
        .order_by(RiskDecisionRecord.created_at_utc.desc(), RiskDecisionRecord.id.desc())
    ).all()
    risk_map: dict[str, dict[str, Any]] = {}
    for risk in risk_rows:
        risk_map.setdefault(
            risk.proposal_sha256,
            {
                "approved": risk.approved,
                "reason_codes": risk.reason_codes,
                "created_at_utc": _iso(risk.created_at_utc),
                "payload": risk.payload,
            },
        )
    return [
        {
            "id": row.id,
            "correlation_id": row.correlation_id,
            "proposal_sha256": row.proposal_sha256,
            "instrument": row.instrument,
            "decision": row.decision,
            "created_at_utc": _iso(row.created_at_utc),
            "payload": row.payload,
            "risk": risk_map.get(row.proposal_sha256),
        }
        for row in proposals
    ]


def risk_snapshot(session: Session, *, limit: int = 50) -> dict[str, Any]:
    bounded = _bounded_limit(limit)
    daily_rows = session.scalars(
        select(DailyRiskState)
        .order_by(DailyRiskState.updated_at_utc.desc(), DailyRiskState.id.desc())
        .limit(bounded)
    ).all()
    decision_rows = session.scalars(
        select(RiskDecisionRecord)
        .order_by(RiskDecisionRecord.created_at_utc.desc(), RiskDecisionRecord.id.desc())
        .limit(bounded)
    ).all()
    return {
        "daily_states": [
            {
                "account_login": row.account_login,
                "account_server": row.account_server,
                "trading_date": row.trading_date.isoformat(),
                "opening_balance": str(row.opening_balance),
                "opening_equity": str(row.opening_equity),
                "peak_equity": str(row.peak_equity),
                "last_equity": str(row.last_equity),
                "updated_at_utc": _iso(row.updated_at_utc),
            }
            for row in daily_rows
        ],
        "decisions": [
            {
                "proposal_sha256": row.proposal_sha256,
                "approved": row.approved,
                "reason_codes": row.reason_codes,
                "created_at_utc": _iso(row.created_at_utc),
                "payload": row.payload,
            }
            for row in decision_rows
        ],
    }


def execution_events(session: Session, *, limit: int = 50) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(TradingEvent)
        .order_by(TradingEvent.occurred_at_utc.desc(), TradingEvent.id.desc())
        .limit(_bounded_limit(limit))
    ).all()
    return [
        {
            "id": row.id,
            "event_kind": row.event_kind,
            "correlation_id": row.correlation_id,
            "broker_ticket": row.broker_ticket,
            "occurred_at_utc": _iso(row.occurred_at_utc),
            "payload": row.payload,
        }
        for row in rows
    ]


def backtest_runs(session: Session, *, limit: int = 50) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(EvaluationRun).order_by(EvaluationRun.id.desc()).limit(_bounded_limit(limit))
    ).all()
    if not rows:
        return []
    run_ids = [row.id for row in rows]
    prediction_counts: dict[int, int] = {
        evaluation_run_id: prediction_count
        for evaluation_run_id, prediction_count in session.execute(
            select(FrozenPrediction.evaluation_run_id, func.count(FrozenPrediction.id))
            .where(FrozenPrediction.evaluation_run_id.in_(run_ids))
            .group_by(FrozenPrediction.evaluation_run_id)
        ).tuples()
    }
    return [
        {
            "id": row.id,
            "run_key": row.run_key,
            "dataset_snapshot_id": row.dataset_snapshot_id,
            "protocol_version": row.protocol_version,
            "seed": row.seed,
            "status": row.status,
            "frozen_prediction_count": int(prediction_counts.get(row.id, 0)),
            "payload": row.payload,
        }
        for row in rows
    ]


def research_artifacts(session: Session, *, limit: int = 50) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(ResearchArtifact)
        .order_by(ResearchArtifact.created_at_utc.desc(), ResearchArtifact.id.desc())
        .limit(_bounded_limit(limit))
    ).all()
    return [
        {
            "id": row.id,
            "artifact_kind": row.artifact_kind,
            "version_key": row.version_key,
            "artifact_sha256": row.artifact_sha256,
            "parent_version_key": row.parent_version_key,
            "status": row.status,
            "created_at_utc": _iso(row.created_at_utc),
            "payload": row.payload,
        }
        for row in rows
    ]


def supervisor_reviews(session: Session, *, limit: int = 50) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(SupervisorRecord)
        .order_by(SupervisorRecord.created_at_utc.desc(), SupervisorRecord.id.desc())
        .limit(_bounded_limit(limit))
    ).all()
    return [
        {
            "id": row.id,
            "record_kind": row.record_kind,
            "stage": row.stage,
            "decision_snapshot_hash": row.decision_snapshot_hash,
            "content_hash": row.content_hash,
            "created_at_utc": _iso(row.created_at_utc),
            "payload": row.payload,
        }
        for row in rows
    ]


def audit_events(session: Session, *, limit: int = 100) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(AuditEvent)
        .order_by(AuditEvent.occurred_at_utc.desc(), AuditEvent.id.desc())
        .limit(_bounded_limit(limit))
    ).all()
    return [
        {
            "id": row.id,
            "actor": row.actor,
            "event_type": row.event_type,
            "correlation_id": row.correlation_id,
            "occurred_at_utc": _iso(row.occurred_at_utc),
            "payload": row.payload,
        }
        for row in rows
    ]


def agent_activity(session: Session, *, limit: int = 50) -> dict[str, Any]:
    bounded = _bounded_limit(limit)
    jobs = session.execute(
        select(DurableJob.job_type, DurableJob.status, func.count())
        .group_by(DurableJob.job_type, DurableJob.status)
        .order_by(DurableJob.job_type, DurableJob.status)
    ).all()
    checkpoints = session.scalars(
        select(CycleCheckpointRecord)
        .order_by(CycleCheckpointRecord.updated_at_utc.desc())
        .limit(bounded)
    ).all()
    return {
        "durable_job_counts": [
            {"job_type": job_type, "status": status, "count": int(count)}
            for job_type, status, count in jobs
        ],
        "cycle_checkpoints": [
            {
                "correlation_id": row.correlation_id,
                "state": row.state,
                "version": row.version,
                "last_event": row.last_event,
                "updated_at_utc": _iso(row.updated_at_utc),
                "reason": row.reason,
            }
            for row in checkpoints
        ],
        "agent_run_detail": "not_persisted_as_per-agent telemetry yet",
    }


def settings_snapshot(
    environment: Mapping[str, str],
    *,
    enabled_instruments: Sequence[str],
) -> dict[str, Any]:
    """Expose non-secret runtime settings only."""
    return {
        "trading_mode": environment.get("TRADING_MODE", "unknown"),
        "live_trading_enabled": environment.get("LIVE_TRADING_ENABLED", "true").lower()
        not in {"false", "0", "no"},
        "enabled_instruments": list(enabled_instruments),
        "timeframes": [
            item.strip()
            for item in environment.get("MT5_TIMEFRAMES", "").split(",")
            if item.strip()
        ],
        "local_model": environment.get("LOCAL_LLM_MODEL", "not_configured"),
        "local_llm_base_url": "configured" if environment.get("LOCAL_LLM_BASE_URL") else "missing",
        "broker_credentials": "not_exposed",
    }
