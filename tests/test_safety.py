"""Demo-only and fail-closed safety tests."""

import pytest
from app.core.safety import (
    AccountSnapshot,
    DemoOnlyConfig,
    DemoOnlyGuard,
    SafetyViolation,
    assert_live_trading_disabled,
)
from app.domain.enums import AccountTradeMode, TradeMode


def cfg(**kw: object) -> DemoOnlyConfig:
    data: dict[str, object] = {
        "trading_mode": TradeMode.DEMO,
        "live_trading_enabled": False,
        "kill_switch_active": False,
        "expected_demo_login": 123456,
        "expected_demo_server": "Broker-Demo",
    }
    data.update(kw)
    return DemoOnlyConfig(**data)  # type: ignore[arg-type]


def acct(**kw: object) -> AccountSnapshot:
    data: dict[str, object] = {
        "connected": True,
        "login": 123456,
        "server": "Broker-Demo",
        "trade_mode": AccountTradeMode.DEMO,
        "trade_allowed": True,
    }
    data.update(kw)
    return AccountSnapshot(**data)  # type: ignore[arg-type]


def test_matching_demo_account_passes() -> None:
    DemoOnlyGuard.validate(cfg(), acct())


@pytest.mark.parametrize(
    ("c", "a"),
    [
        ({"trading_mode": TradeMode.LIVE}, {}),
        ({"live_trading_enabled": True}, {}),
        ({"kill_switch_active": True}, {}),
        ({}, {"connected": False}),
        ({}, {"trade_allowed": False}),
        ({}, {"trade_mode": AccountTradeMode.REAL}),
        ({}, {"trade_mode": AccountTradeMode.CONTEST}),
        ({}, {"trade_mode": AccountTradeMode.UNKNOWN}),
        ({}, {"login": None}),
        ({}, {"login": 999999}),
        ({}, {"server": None}),
        ({}, {"server": "Broker-Live"}),
    ],
)
def test_unsafe_account_is_rejected(c: dict[str, object], a: dict[str, object]) -> None:
    with pytest.raises(SafetyViolation):
        DemoOnlyGuard.validate(cfg(**c), acct(**a))


def test_live_mode_is_never_allowed() -> None:
    assert_live_trading_disabled(cfg())
    with pytest.raises(SafetyViolation):
        assert_live_trading_disabled(cfg(trading_mode=TradeMode.LIVE))

def test_demo_account_without_trade_permission_is_still_readable() -> None:
    DemoOnlyGuard.validate(cfg(), acct(trade_allowed=False), require_trade_allowed=False)

    with pytest.raises(SafetyViolation, match="trading permission is disabled"):
        DemoOnlyGuard.validate(cfg(), acct(trade_allowed=False))

