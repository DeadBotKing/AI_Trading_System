"""Tests for Agent 6's expiring, non-executable trade proposal builder."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from app.agents.agent_02_quant_analysis.indicators import QuantFeatureSet
from app.agents.agent_05_forecasting.baseline import ForecastDirection, ForecastResult
from app.agents.agent_06_decision.engine import DecisionResult
from app.agents.agent_06_decision.proposal import ProposalPolicy, build_trade_decision
from app.domain.contracts import MarketQuote
from app.domain.enums import DecisionAction, Timeframe

AS_OF = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
NOW = AS_OF + timedelta(seconds=2)


def _decision(action: DecisionAction = DecisionAction.BUY) -> DecisionResult:
    return DecisionResult(
        instrument="EURUSD",
        as_of_utc=AS_OF,
        action=action,
        reason_codes=("two_timeframes_bullish_no_bearish_conflict",),
        supporting_timeframes=("M5", "M15"),
        opposing_timeframes=(),
        neutral_timeframes=("H1",),
        up_timeframes=("M5", "M15"),
        down_timeframes=(),
        neutral_count=1,
    )


def _features(*, warnings: tuple[str, ...] = ()) -> QuantFeatureSet:
    return QuantFeatureSet(
        instrument="EURUSD",
        timeframe=Timeframe.M5,
        as_of_utc=AS_OF,
        feature_version="quant-v4",
        sample_size=100,
        values={"atr_14": Decimal("0.001"), "data_quality_status": "clean"},
        warnings=warnings,
    )


def _quote(
    *,
    bid: Decimal = Decimal("1.1000"),
    ask: Decimal = Decimal("1.1002"),
    observed_at: datetime = AS_OF + timedelta(seconds=1),
) -> MarketQuote:
    return MarketQuote(
        instrument="EURUSD",
        bid=bid,
        ask=ask,
        observed_at_utc=observed_at,
        source="test-feed",
    )


def _forecasts() -> tuple[ForecastResult, ...]:
    return tuple(
        ForecastResult(
            instrument="EURUSD",
            timeframe=timeframe,
            as_of_utc=AS_OF,
            direction=direction,
            confidence_score=Decimal("0.75"),
            up_votes=3 if direction is ForecastDirection.UP else 0,
            down_votes=0,
            neutral_votes=1 if direction is ForecastDirection.NEUTRAL else 0,
            total_votes=4,
            evidence=("fixture evidence",),
            warnings=(),
            model_version="forecast-v1",
            source_feature_version="quant-v4",
        )
        for timeframe, direction in (
            ("M5", ForecastDirection.UP),
            ("M15", ForecastDirection.UP),
            ("H1", ForecastDirection.NEUTRAL),
        )
    )


def test_agent_6_builds_buy_levels_from_ask_and_atr() -> None:
    result = build_trade_decision(
        _decision(),
        correlation_id="trade-123",
        now_utc=NOW,
        features=_features(),
        quote=_quote(),
        forecasts=_forecasts(),
    )

    assert result.action is DecisionAction.BUY
    assert result.entry_price == Decimal("1.1002")
    assert result.stop_loss == Decimal("1.0987")
    assert result.take_profit == Decimal("1.1032")
    assert result.expires_at_utc == NOW + timedelta(seconds=60)
    assert result.strategy_version == "atr-levels-v1"
    assert result.correlation_id == "trade-123"
    assert "quote:test-feed" in " ".join(result.provenance)


def test_agent_6_builds_sell_levels_from_bid_and_atr() -> None:
    result = build_trade_decision(
        _decision(DecisionAction.SELL),
        correlation_id="trade-124",
        now_utc=NOW,
        features=_features(),
        quote=_quote(),
    )

    assert result.action is DecisionAction.SELL
    assert result.entry_price == Decimal("1.1000")
    assert result.stop_loss == Decimal("1.1015")
    assert result.take_profit == Decimal("1.0970")


def test_agent_6_non_directional_decision_has_no_executable_levels() -> None:
    result = build_trade_decision(
        _decision(DecisionAction.NO_TRADE),
        correlation_id="trade-125",
        now_utc=NOW,
    )

    assert result.action is DecisionAction.NO_TRADE
    assert result.entry_price is None
    assert result.stop_loss is None
    assert result.take_profit is None
    assert result.expires_at_utc is None


@pytest.mark.parametrize(
    ("features", "quote", "now", "message"),
    [
        (_features(), None, NOW, "requires current features"),
        (_features(warnings=("gap_candidate",)), _quote(), NOW, "feature warnings"),
        (_features(), _quote(observed_at=AS_OF - timedelta(seconds=1)), NOW, "at or after"),
        (_features(), _quote(), NOW + timedelta(seconds=10), "stale"),
        (_features(), _quote(ask=Decimal("1.1010")), NOW, "spread exceeds"),
        (
            replace(_features(), as_of_utc=AS_OF - timedelta(minutes=5)),
            _quote(),
            NOW,
            "timestamps must match",
        ),
    ],
)
def test_agent_6_rejects_unsafe_proposal_inputs(features, quote, now, message) -> None:
    with pytest.raises(ValueError, match=message):
        build_trade_decision(
            _decision(),
            correlation_id="trade-126",
            now_utc=now,
            features=features,
            quote=quote,
        )


def test_agent_6_rejects_non_positive_atr() -> None:
    features = replace(_features(), values={"atr_14": Decimal("0")})
    with pytest.raises(ValueError, match="positive ATR"):
        build_trade_decision(
            _decision(),
            correlation_id="trade-127",
            now_utc=NOW,
            features=features,
            quote=_quote(),
        )


def test_agent_6_rejects_invalid_policy_reward_risk() -> None:
    with pytest.raises(ValueError, match="at least 1.5"):
        ProposalPolicy(reward_risk_ratio=Decimal("1.0"))


def test_agent_6_rejects_non_finite_proposal_policy_values() -> None:
    with pytest.raises(ValueError, match="finite positive Decimal"):
        ProposalPolicy(stop_atr_multiple=Decimal("NaN"))

def test_agent_6_rejects_forecast_feature_version_mismatch() -> None:
    forecasts = list(_forecasts())
    forecasts[0] = replace(forecasts[0], source_feature_version="quant-v5")

    with pytest.raises(ValueError, match="feature version must match"):
        build_trade_decision(
            _decision(),
            correlation_id="trade-128",
            now_utc=NOW,
            features=_features(),
            quote=_quote(),
            forecasts=forecasts,
        )

