"""Run one snapshot-verified Agent 2/5/6 forecast cycle; never submit broker orders."""

from __future__ import annotations

import argparse
import os
from datetime import UTC, datetime
from uuid import uuid4

from app.agents.agent_02_quant_analysis.service import QuantAnalysisService
from app.agents.agent_05_forecasting.factory import build_local_scenario_forecaster
from app.agents.agent_06_decision.factory import build_local_decision_explainer
from app.agents.agent_06_decision.pipeline import Agent05Agent06Pipeline
from app.data.db import build_engine, build_session_factory, session_scope
from app.data.models import MarketRecord
from app.data.point_in_time import active_market_record_key_filter
from app.domain.contracts import MarketQuote
from app.domain.enums import Timeframe
from app.services.mt5_data_bridge import persist_quote
from sqlalchemy import select
from sqlalchemy.orm import Session

from scripts.mt5_common import build_read_only_client, load_local_env

_REQUIRED_TIMEFRAMES = (Timeframe.M5, Timeframe.M15, Timeframe.H1)


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def latest_quote(
    session: Session,
    *,
    instrument: str,
    now_utc: datetime,
) -> tuple[MarketQuote | None, datetime]:
    """Return the newest stored MT5 tick and its availability-time boundary.

    The quote timestamp deliberately uses available_at_utc, not event_time_utc:
    the pipeline must not act as though a tick was known before it reached storage.
    """
    tick = session.scalar(
        select(MarketRecord)
        .where(
            active_market_record_key_filter(),
            MarketRecord.instrument == instrument,
            MarketRecord.record_kind == "tick",
            MarketRecord.bid.is_not(None),
            MarketRecord.ask.is_not(None),
            MarketRecord.available_at_utc <= now_utc,
            MarketRecord.event_time_utc <= now_utc,
        )
        .order_by(MarketRecord.available_at_utc.desc(), MarketRecord.id.desc())
        .limit(1)
    )
    if tick is None or tick.bid is None or tick.ask is None or tick.quality_flags:
        return None, now_utc
    observed_at = _utc(tick.available_at_utc)
    try:
        quote = MarketQuote(
            instrument=instrument,
            bid=tick.bid,
            ask=tick.ask,
            observed_at_utc=observed_at,
            source=tick.source,
        )
    except ValueError:
        return None, now_utc
    return quote, observed_at


def main() -> int:
    load_local_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instrument", required=True)
    parser.add_argument("--horizon-minutes", type=int, default=60)
    parser.add_argument("--correlation-id", default=f"forecast-{uuid4().hex}")
    args = parser.parse_args()

    instrument = args.instrument.strip()
    enabled_values = os.getenv("ENABLED_INSTRUMENTS", "").split(",")
    enabled = {item.strip() for item in enabled_values if item.strip()}
    if not instrument or instrument not in enabled:
        parser.error("instrument must be listed in ENABLED_INSTRUMENTS")
    trading_mode = os.getenv("TRADING_MODE", "demo").strip().lower()
    live_enabled = os.getenv("LIVE_TRADING_ENABLED", "false").strip().lower()
    if trading_mode != "demo" or live_enabled in {"1", "true", "yes", "on"}:
        parser.error("forecast cycle is restricted to demo mode with live trading disabled")
    if not 1 <= args.horizon_minutes <= 5000 or args.horizon_minutes % 60:
        parser.error("--horizon-minutes must be a positive multiple of 60 (max 5000)")
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        parser.error("DATABASE_URL must be configured in local .env")

    scenario_forecaster = build_local_scenario_forecaster()
    decision_explainer = build_local_decision_explainer()
    read_client = build_read_only_client()
    engine = None
    try:
        read_client.connect()
        engine = build_engine(database_url)
        sessions = build_session_factory(engine)
        with session_scope(sessions) as session:
            broker_quote = read_client.quote(instrument)
            received_at_utc = datetime.now(UTC)
            persist_quote(
                session,
                broker_quote,
                received_at_utc=received_at_utc,
            )
            quote, as_of_utc = latest_quote(
                session,
                instrument=instrument,
                now_utc=received_at_utc,
            )
            analysis_service = QuantAnalysisService(session)
            analyses = {
                timeframe: analysis_service.analyze_and_persist(
                    instrument=instrument,
                    timeframe=timeframe,
                    as_of_utc=as_of_utc,
                    availability_mode="observed",
                )
                for timeframe in _REQUIRED_TIMEFRAMES
            }
            run_started_at = datetime.now(UTC)
            result = Agent05Agent06Pipeline(
                session,
                scenario_forecaster=scenario_forecaster,
                decision_explainer=decision_explainer,
            ).run(
                analyses,
                correlation_id=args.correlation_id,
                now_utc=run_started_at,
                quote=quote,
                horizon_minutes=args.horizon_minutes,
            )
    finally:
        read_client.close()
        if engine is not None:
            engine.dispose()

    print(f"Instrument: {result.instrument}")
    print(f"Data as-of (UTC): {result.as_of_utc.isoformat()}")
    print(f"Decision time (UTC): {result.decision_time_utc.isoformat()}")
    print(f"Target (UTC): {result.target_time_utc.isoformat()}")
    print(f"Agent 6 decision: {result.decision.action.value}")
    print(f"Reason codes: {', '.join(result.decision.reason_codes)}")
    print(f"Forecast records persisted: {len(result.persisted_forecasts)}")
    print(f"Proposal record ID: {result.persisted_proposal.record_id}")
    print(f"Proposal SHA-256: {result.persisted_proposal.proposal_sha256}")
    print("Risk approval: pending Agent 8; broker execution: not requested.")
    if result.warnings:
        print(f"Warnings: {', '.join(result.warnings)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
