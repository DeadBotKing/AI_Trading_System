"""Domain contract validation tests."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from app.domain.contracts import MarketQuote, TradeDecision
from app.domain.enums import DecisionAction
from pydantic import ValidationError


def test_quote_rejects_crossed_market() -> None:
    with pytest.raises(ValidationError):
        MarketQuote(
            instrument="EURUSD",
            bid=Decimal("1.1"),
            ask=Decimal("1.09"),
            observed_at_utc=datetime.now(UTC),
            source="test",
        )


def test_quote_rejects_naive_timestamp() -> None:
    with pytest.raises(ValidationError):
        MarketQuote(
            instrument="EURUSD",
            bid=Decimal("1.09"),
            ask=Decimal("1.1"),
            observed_at_utc=datetime.now(),
            source="test",
        )


def test_buy_requires_protective_levels() -> None:
    now = datetime.now(UTC)
    result = TradeDecision(
        message_id="m1",
        correlation_id="c1",
        created_at_utc=now,
        instrument="EURUSD",
        action=DecisionAction.BUY,
        thesis="test",
        entry_price=Decimal("1.1"),
        stop_loss=Decimal("1.09"),
        take_profit=Decimal("1.12"),
        expires_at_utc=now + timedelta(minutes=5),
    )
    assert result.action is DecisionAction.BUY


def test_buy_rejects_missing_stop() -> None:
    now = datetime.now(UTC)
    with pytest.raises(ValidationError):
        TradeDecision(
            message_id="m2",
            correlation_id="c2",
            created_at_utc=now,
            instrument="EURUSD",
            action=DecisionAction.BUY,
            thesis="unsafe",
            entry_price=Decimal("1.1"),
            take_profit=Decimal("1.12"),
            expires_at_utc=now + timedelta(minutes=5),
        )


def test_no_trade_rejects_executable_levels() -> None:
    with pytest.raises(ValidationError):
        TradeDecision(
            message_id="m3",
            correlation_id="c3",
            created_at_utc=datetime.now(UTC),
            instrument="EURUSD",
            action=DecisionAction.NO_TRADE,
            thesis="no signal",
            entry_price=Decimal("1.1"),
        )


def test_unknown_contract_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        MarketQuote(
            instrument="EURUSD",
            bid=Decimal("1.09"),
            ask=Decimal("1.1"),
            observed_at_utc=datetime.now(UTC),
            source="test",
            unrecognized="x",
        )
