from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.dashboard.overview import build_dashboard_overview
from app.data.models import Base


NOW = datetime(2026, 12, 26, 6, 0, tzinfo=UTC)


def _session() -> tuple[Engine, Session]:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return engine, Session(engine)


def test_dashboard_overview_reports_persisted_counts_and_never_claims_readiness() -> None:
    engine, session = _session()
    try:
        overview = build_dashboard_overview(
            session,
            environment={"TRADING_MODE": "demo", "LIVE_TRADING_ENABLED": "false"},
            now_utc=NOW,
        )
        assert overview["configuration"] == {
            "trading_mode": "demo",
            "live_trading_enabled": False,
            "demo_only_configuration": True,
        }
        assert overview["data_counts"]["market_records"] == 0
        assert overview["data_counts"]["forecasts"] == 0
        assert overview["latest_data"]["market_available_at_utc"] is None
        assert overview["safety"]["order_submission_available"] is False
        assert overview["safety"]["risk_approval_available"] is False
        assert overview["safety"]["broker_account_identity"] == "not_verified_by_dashboard"
        assert overview["services"]["mt5_terminal"] == "not_probed"
        assert overview["services"]["orchestrator"] == "not_connected"
    finally:
        session.close()
        engine.dispose()


@pytest.mark.parametrize(
    ("environment", "expected_demo_only", "expected_live"),
    [
        ({"TRADING_MODE": "live", "LIVE_TRADING_ENABLED": "false"}, False, False),
        ({"TRADING_MODE": "demo", "LIVE_TRADING_ENABLED": "true"}, False, True),
        ({"TRADING_MODE": "demo", "LIVE_TRADING_ENABLED": "unset"}, False, True),
        ({}, False, True),
    ],
)
def test_dashboard_overview_fails_closed_for_ambiguous_trading_configuration(
    environment: dict[str, str],
    expected_demo_only: bool,
    expected_live: bool,
) -> None:
    engine, session = _session()
    try:
        overview = build_dashboard_overview(
            session,
            environment=environment,
            now_utc=NOW,
        )
        assert overview["configuration"]["demo_only_configuration"] is expected_demo_only
        assert overview["configuration"]["live_trading_enabled"] is expected_live
        assert overview["safety"]["order_submission_available"] is False
    finally:
        session.close()
        engine.dispose()


def test_dashboard_overview_rejects_naive_capture_time() -> None:
    engine, session = _session()
    try:
        with pytest.raises(ValueError, match="timezone-aware UTC"):
            build_dashboard_overview(
                session,
                environment={"TRADING_MODE": "demo", "LIVE_TRADING_ENABLED": "false"},
                now_utc=datetime(2026, 12, 26, 6, 0),
            )
    finally:
        session.close()
        engine.dispose()
