"""Shared local configuration for the read-only MT5 operator scripts."""

from __future__ import annotations

import os
from pathlib import Path

from app.adapters.mt5.client import Mt5ReadOnlyClient
from app.core.safety import DemoOnlyConfig
from app.domain.enums import TradeMode
from app.services.broker_time import DEFAULT_BROKER_TIMEZONE


def load_local_env() -> None:
    """Load simple KEY=VALUE entries from the repository .env without overriding process env."""
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean value")


def build_read_only_client() -> Mt5ReadOnlyClient:
    """Build the adapter from local env; terminal credentials stay in MT5 itself."""
    load_local_env()
    mode = os.getenv("TRADING_MODE", "demo").strip().lower()
    if mode != "demo":
        raise ValueError("M3 supports DEMO account reads only")
    expected_mode = os.getenv("MT5_EXPECTED_ACCOUNT_MODE", "demo").strip().lower()
    if expected_mode != "demo":
        raise ValueError("MT5_EXPECTED_ACCOUNT_MODE must be demo")
    login_text = os.getenv("MT5_DEMO_LOGIN", "").strip()
    server = os.getenv("MT5_DEMO_SERVER", "").strip()
    if not login_text.isdigit() or int(login_text) <= 0:
        raise ValueError("Set MT5_DEMO_LOGIN to the exact demo login in local .env")
    if not server:
        raise ValueError("Set MT5_DEMO_SERVER to the exact demo server in local .env")
    config = DemoOnlyConfig(
        trading_mode=TradeMode.DEMO,
        live_trading_enabled=_env_bool("LIVE_TRADING_ENABLED", False),
        # The MT5 adapter is read-only. Kill-switch state continues to block execution.
        kill_switch_active=_env_bool("KILL_SWITCH_DEFAULT", True),
        expected_demo_login=int(login_text),
        expected_demo_server=server,
    )
    terminal_path = os.getenv("MT5_TERMINAL_PATH", "").strip() or None
    broker_timezone = os.getenv("MT5_BROKER_TIMEZONE", DEFAULT_BROKER_TIMEZONE).strip()
    return Mt5ReadOnlyClient(
        config,
        terminal_path=terminal_path,
        broker_timezone=broker_timezone,
    )
