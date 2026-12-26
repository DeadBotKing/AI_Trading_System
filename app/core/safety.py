"""Fail-closed v1 safety gates. This module cannot submit orders."""

from dataclasses import dataclass

from app.domain.enums import AccountTradeMode, TradeMode


class SafetyViolation(RuntimeError):
    """An operational safety precondition was not positively met."""


@dataclass(frozen=True, slots=True)
class DemoOnlyConfig:
    trading_mode: TradeMode
    live_trading_enabled: bool
    kill_switch_active: bool
    expected_demo_login: int
    expected_demo_server: str

    def __post_init__(self) -> None:
        if self.expected_demo_login <= 0:
            raise ValueError("expected_demo_login must be positive")
        if not self.expected_demo_server.strip():
            raise ValueError("expected_demo_server must not be empty")


@dataclass(frozen=True, slots=True)
class AccountSnapshot:
    connected: bool
    login: int | None
    server: str | None
    trade_mode: AccountTradeMode
    trade_allowed: bool = False


class DemoOnlyGuard:
    """Require a connected, positively identified, exact-match demo account."""

    @staticmethod
    def validate(
        config: DemoOnlyConfig,
        account: AccountSnapshot,
        *,
        require_trade_allowed: bool = True,
    ) -> None:
        if config.trading_mode is not TradeMode.DEMO:
            raise SafetyViolation("v1 permits demo mode only")
        if config.live_trading_enabled:
            raise SafetyViolation("live trading is prohibited in v1")
        if config.kill_switch_active:
            raise SafetyViolation("kill switch is active")
        if not account.connected:
            raise SafetyViolation("terminal is not connected")
        if account.trade_mode is not AccountTradeMode.DEMO:
            raise SafetyViolation("account is not positively identified as DEMO")
        if require_trade_allowed and account.trade_allowed is not True:
            raise SafetyViolation("broker/account trading permission is disabled")
        if account.login is None or account.login != config.expected_demo_login:
            raise SafetyViolation("account login does not match configured demo account")
        if account.server is None or account.server != config.expected_demo_server:
            raise SafetyViolation("account server does not match configured demo server")


def assert_live_trading_disabled(config: DemoOnlyConfig) -> None:
    if config.trading_mode is not TradeMode.DEMO or config.live_trading_enabled:
        raise SafetyViolation("live trading is structurally disabled in v1")
