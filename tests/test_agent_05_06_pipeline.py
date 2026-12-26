from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.agents.agent_02_quant_analysis.indicators import QuantFeatureSet
from app.agents.agent_02_quant_analysis.service import (
    PersistedQuantAnalysis,
    QuantAnalysisService,
)
from app.agents.agent_05_forecasting.local_model import ScenarioForecast
from app.agents.agent_06_decision.pipeline import Agent05Agent06Pipeline
from app.data.models import Base, Forecast, MarketRecord, TradeProposalRecord
from app.domain.contracts import MarketQuote
from app.domain.enums import DecisionAction, Timeframe

AS_OF = datetime(2026, 12, 26, 8, 0, tzinfo=UTC)
NOW = AS_OF + timedelta(seconds=2)
_INTERVALS = {
    Timeframe.M5: timedelta(minutes=5),
    Timeframe.M15: timedelta(minutes=15),
    Timeframe.H1: timedelta(hours=1),
}


class FakeScenarioForecaster:
    def __init__(self, *, fail_timeframe: str | None = None) -> None:
        self.fail_timeframe = fail_timeframe

    def forecast(
        self, features: QuantFeatureSet, *, horizon_bars: int = 12
    ) -> ScenarioForecast:
        if features.timeframe.value == self.fail_timeframe:
            raise RuntimeError("local model unavailable")
        close = features.values["last_close"]
        atr = features.values["atr_14"]
        assert isinstance(close, Decimal)
        assert isinstance(atr, Decimal)
        distance = atr * Decimal(horizon_bars).sqrt()
        return ScenarioForecast(
            instrument=features.instrument,
            timeframe=features.timeframe.value,
            as_of_utc=features.as_of_utc,
            horizon_bars=horizon_bars,
            bullish_probability=Decimal("0.8"),
            bearish_probability=Decimal("0.1"),
            neutral_probability=Decimal("0.1"),
            bullish_target=close + distance,
            bearish_target=close - distance,
            neutral_low=close - atr / Decimal("10"),
            neutral_high=close + atr / Decimal("10"),
            confidence=Decimal("0.8"),
            uncertainty="Synthetic test scenario; not calibrated.",
            assumptions=("Closed bars only.",),
            invalidation_conditions=("Trend regime changes.",),
            evidence=("Fixture features.",),
            model_version="fake-local-model-v1",
        )


def _seed_analyses(session: Session) -> dict[Timeframe, PersistedQuantAnalysis]:
    for timeframe, interval in _INTERVALS.items():
        for index in range(100):
            close = Decimal("1.1") + Decimal(index) * Decimal("0.0001")
            open_time = AS_OF - interval * (100 - index)
            session.add(
                MarketRecord(
                    record_key=f"pipeline:{timeframe.value}:{index}",
                    revision_no=1,
                    record_kind="bar",
                    instrument="EURUSD",
                    timeframe=timeframe.value,
                    event_time_utc=open_time,
                    available_at_utc=AS_OF,
                    open=close - Decimal("0.00005"),
                    high=close + Decimal("0.001"),
                    low=close - Decimal("0.001"),
                    close=close,
                    source="pipeline-test",
                    quality_flags=[],
                    source_metadata={"bar_status": "closed"},
                )
            )
    session.flush()
    service = QuantAnalysisService(session)
    return {
        timeframe: service.analyze_and_persist(
            instrument="EURUSD",
            timeframe=timeframe,
            as_of_utc=AS_OF,
        )
        for timeframe in _INTERVALS
    }


def _quote() -> MarketQuote:
    return MarketQuote(
        instrument="EURUSD",
        bid=Decimal("1.10985"),
        ask=Decimal("1.10995"),
        observed_at_utc=AS_OF + timedelta(seconds=1),
        source="pipeline-test",
    )


def test_agent_05_06_pipeline_persists_three_forecast_types_and_trade_proposal() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        analyses = _seed_analyses(session)
        result = Agent05Agent06Pipeline(
            session,
            scenario_forecaster=FakeScenarioForecaster(),
            clock=lambda: NOW,
        ).run(
            analyses,
            correlation_id="cycle-pipeline-001",
            now_utc=NOW,
            quote=_quote(),
            horizon_minutes=60,
        )
        session.commit()

        assert result.decision.action is DecisionAction.BUY
        assert result.proposal.action is DecisionAction.BUY
        assert result.proposal.entry_price is not None
        assert result.proposal.stop_loss is not None
        assert result.proposal.take_profit is not None
        assert result.decision_time_utc == NOW
        assert result.target_time_utc == AS_OF + timedelta(hours=1)
        assert len(result.technical_forecasts) == 3
        assert len(result.scenario_forecasts) == 3
        assert len(result.statistical_forecasts) == 3
        assert len(result.persisted_forecasts) == 9
        assert len(session.scalars(select(Forecast)).all()) == 9
        proposals = session.scalars(select(TradeProposalRecord)).all()
        assert len(proposals) == 1
        assert all(
            item.source_snapshot_id for item in session.scalars(select(Forecast)).all()
        )
        assert any(
            value.startswith("source_snapshot:M5:") for value in result.proposal.provenance
        )
    engine.dispose()


def test_agent_05_06_pipeline_without_quote_fails_closed_to_no_trade() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        analyses = _seed_analyses(session)
        result = Agent05Agent06Pipeline(
            session,
            scenario_forecaster=FakeScenarioForecaster(),
        ).run(
            analyses,
            correlation_id="cycle-pipeline-no-quote",
            now_utc=NOW,
            quote=None,
        )
        session.commit()

        assert result.decision.action is DecisionAction.NO_TRADE
        assert result.decision.reason_codes == ("current_quote_missing",)
        assert result.proposal.action is DecisionAction.NO_TRADE
        assert result.proposal.entry_price is None
        assert "current_quote_missing" in result.warnings
    engine.dispose()


def test_agent_05_06_pipeline_does_not_persist_partial_forecasts_on_model_failure() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        analyses = _seed_analyses(session)
        pipeline = Agent05Agent06Pipeline(
            session,
            scenario_forecaster=FakeScenarioForecaster(fail_timeframe="M15"),
            clock=lambda: NOW,
        )
        try:
            pipeline.run(
                analyses,
                correlation_id="cycle-pipeline-failure",
                now_utc=NOW,
                quote=_quote(),
            )
        except RuntimeError as exc:
            assert "local model unavailable" in str(exc)
        else:
            raise AssertionError("scenario model failure must stop the cycle")
        assert session.scalars(select(Forecast)).all() == []
        assert session.scalars(select(TradeProposalRecord)).all() == []
    engine.dispose()


def test_agent_05_06_pipeline_rejects_unaligned_timeframes_and_horizons() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        analyses = _seed_analyses(session)
        pipeline = Agent05Agent06Pipeline(
            session,
            scenario_forecaster=FakeScenarioForecaster(),
        )
        try:
            pipeline.run(
                {Timeframe.M5: analyses[Timeframe.M5], Timeframe.M15: analyses[Timeframe.M15]},
                correlation_id="cycle-missing-timeframe",
                now_utc=NOW,
                quote=_quote(),
            )
        except ValueError as exc:
            assert "exactly M5, M15 and H1" in str(exc)
        else:
            raise AssertionError("missing timeframe must fail closed")
        try:
            pipeline.run(
                analyses,
                correlation_id="cycle-unaligned-horizon",
                now_utc=NOW,
                quote=_quote(),
                horizon_minutes=30,
            )
        except ValueError as exc:
            assert "multiple of 60" in str(exc)
        else:
            raise AssertionError("unmatched elapsed horizons must be rejected")
    engine.dispose()


def test_agent_05_06_pipeline_rechecks_quote_freshness_after_local_inference() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        analyses = _seed_analyses(session)
        result = Agent05Agent06Pipeline(
            session,
            scenario_forecaster=FakeScenarioForecaster(),
            clock=lambda: NOW + timedelta(seconds=10),
        ).run(
            analyses,
            correlation_id="cycle-stale-after-inference",
            now_utc=NOW,
            quote=_quote(),
        )
        session.commit()

        assert result.decision.action is DecisionAction.NO_TRADE
        assert result.decision.reason_codes == ("proposal_guard_rejected",)
        assert result.proposal.action is DecisionAction.NO_TRADE
        assert "proposal_guard_rejected" in result.warnings
    engine.dispose()
