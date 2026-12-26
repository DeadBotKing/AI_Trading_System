"""Read-only, evidence-backed dashboard overview queries."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.data.models import (
    AuditEvent,
    EvaluationRun,
    Forecast,
    MarketRecord,
    NewsArticleRevision,
    ResearchArtifact,
    RiskDecisionRecord,
    SupervisorRecord,
    TradeProposalRecord,
    TradingEvent,
)


def _count(session: Session, model: Any) -> int:
    result = session.scalar(select(func.count()).select_from(model))
    return int(result or 0)


def build_dashboard_overview(
    session: Session,
    *,
    environment: Mapping[str, str],
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Summarize persisted records without implying broker or agent readiness."""
    captured_at = now_utc or datetime.now(UTC)
    if captured_at.tzinfo is None or captured_at.utcoffset() != UTC.utcoffset(captured_at):
        raise ValueError("now_utc must be timezone-aware UTC")

    mode = environment.get("TRADING_MODE", "unknown").strip().lower() or "unknown"
    live_raw = environment.get("LIVE_TRADING_ENABLED", "").strip().lower()
    live_enabled = live_raw not in {"false", "0", "no"}
    demo_only_configuration = mode == "demo" and not live_enabled

    counts = {
        "market_records": _count(session, MarketRecord),
        "news_article_revisions": _count(session, NewsArticleRevision),
        "forecasts": _count(session, Forecast),
        "trade_proposals": _count(session, TradeProposalRecord),
        "risk_decisions": _count(session, RiskDecisionRecord),
        "trading_events": _count(session, TradingEvent),
        "evaluation_runs": _count(session, EvaluationRun),
        "research_artifacts": _count(session, ResearchArtifact),
        "supervisor_records": _count(session, SupervisorRecord),
        "audit_events": _count(session, AuditEvent),
    }
    latest_market = session.scalar(
        select(MarketRecord.available_at_utc)
        .order_by(MarketRecord.available_at_utc.desc())
        .limit(1)
    )
    latest_forecast = session.scalar(
        select(Forecast.issued_at_utc).order_by(Forecast.issued_at_utc.desc()).limit(1)
    )
    latest_news = session.scalar(
        select(NewsArticleRevision.ingested_at_utc)
        .order_by(NewsArticleRevision.ingested_at_utc.desc())
        .limit(1)
    )

    return {
        "captured_at_utc": captured_at.astimezone(UTC).isoformat(),
        "configuration": {
            "trading_mode": mode,
            "live_trading_enabled": live_enabled,
            "demo_only_configuration": demo_only_configuration,
        },
        "safety": {
            "order_submission_available": False,
            "risk_approval_available": False,
            "broker_account_identity": "not_verified_by_dashboard",
            "execution_state": "not_exposed_by_operator_workspace",
        },
        "services": {
            "database": "connected",
            "local_model": "not_probed",
            "mt5_terminal": "not_probed",
            "orchestrator": "not_connected",
        },
        "data_counts": counts,
        "latest_data": {
            "market_available_at_utc": (
                latest_market.isoformat() if latest_market is not None else None
            ),
            "news_ingested_at_utc": (
                latest_news.isoformat() if latest_news is not None else None
            ),
            "forecast_issued_at_utc": (
                latest_forecast.isoformat() if latest_forecast is not None else None
            ),
        },
    }
