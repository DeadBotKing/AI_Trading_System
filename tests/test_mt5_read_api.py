"""HTTP contract tests for the authenticated loopback-only MT5 API."""

import json
from datetime import UTC, datetime
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from app.adapters.mt5.client import Mt5ReadOnlyClient
from app.adapters.mt5.read_api import create_read_only_server
from app.core.safety import DemoOnlyConfig
from app.domain.enums import TradeMode


class ApiFakeMt5:
    ACCOUNT_TRADE_MODE_DEMO = 0
    TIMEFRAME_M5 = 5
    __version__ = "5.0.test"

    def version(self) -> tuple[int, int, int]:
        return (500, 6231, 0)

    def initialize(self) -> bool:
        return True

    def shutdown(self) -> None:
        return None

    def terminal_info(self) -> object:
        return type(
            "Terminal",
            (),
            {
                "connected": True,
                "maxbars": 1000,
                "name": "MetaTrader 5",
                "company": "Broker",
                "path": "C:/MT5/terminal64.exe",
                "data_path": "C:/MT5/data",
                "build": 6416,
            },
        )()

    def account_info(self) -> object:
        return type(
            "Account",
            (),
            {
                "login": 123456,
                "server": "Broker-Demo",
                "trade_mode": 0,
                "currency": "USD",
                "balance": 10000.0,
                "equity": 10100.0,
                "margin": 100.0,
                "margin_free": 9000.0,
                "margin_level": 10100.0,
                "profit": 100.0,
                "leverage": 100,
            },
        )()

    def symbol_info_tick(self, symbol: str) -> object:
        now_ms = int(datetime.now(UTC).timestamp() * 1000)
        return type("Tick", (), {"time_msc": now_ms, "bid": 1.1, "ask": 1.1002})()

    def copy_rates_range(
        self, symbol: str, timeframe: int, start: datetime, end: datetime
    ) -> tuple[object, ...]:
        return (
            type(
                "Rate",
                (),
                {
                    "time": int(datetime(2026, 1, 1, 2, tzinfo=UTC).timestamp()),
                    "open": 1.1,
                    "high": 1.2,
                    "low": 1.0,
                    "close": 1.15,
                    "tick_volume": 100,
                    "spread": 2,
                    "real_volume": 0,
                },
            )(),
        )

    def symbol_info(self, symbol: str) -> object:
        return type(
            "SymbolInfo",
            (),
            {
                "name": symbol,
                "description": "EUR/USD",
                "currency_base": "EUR",
                "currency_profit": "USD",
                "currency_margin": "USD",
                "trade_contract_size": 100000.0,
                "point": 0.00001,
                "digits": 5,
                "trade_tick_size": 0.00001,
                "trade_tick_value": 1.0,
                "volume_min": 0.01,
                "volume_max": 100.0,
                "volume_step": 0.01,
                "trade_stops_level": 10,
                "trade_freeze_level": 0,
                "trade_mode": 4,
            },
        )()

    def copy_rates_from_pos(
        self, symbol: str, timeframe: int, start_pos: int, count: int
    ) -> tuple[object, ...]:
        return ()

    def last_error(self) -> tuple[int, str]:
        return (0, "ok")

    def symbols_get(self) -> tuple[object, ...]:
        return (type("Symbol", (), {"name": "EURUSD"})(),)


def client() -> Mt5ReadOnlyClient:
    cfg = DemoOnlyConfig(
        trading_mode=TradeMode.DEMO,
        live_trading_enabled=False,
        kill_switch_active=False,
        expected_demo_login=123456,
        expected_demo_server="Broker-Demo",
    )
    result = Mt5ReadOnlyClient(cfg, mt5_module=ApiFakeMt5())
    result.connect()
    return result


def test_read_api_requires_bearer_token_and_serves_get_only() -> None:
    token = "t" * 40
    mt5 = client()
    server = create_read_only_server(mt5, access_token=token, port=0)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with pytest.raises(HTTPError) as unauthorized:
            urlopen(f"{base}/v1/symbols", timeout=3)
        assert unauthorized.value.code == 401
        request = Request(f"{base}/v1/symbols", headers={"Authorization": f"Bearer {token}"})
        with urlopen(request, timeout=3) as response:
            assert response.status == 200
            assert b"EURUSD" in response.read()
        post = Request(
            f"{base}/v1/symbols",
            data=b"{}",
            headers={"Authorization": f"Bearer {token}"},
            method="POST",
        )
        with pytest.raises(HTTPError) as forbidden:
            urlopen(post, timeout=3)
        assert forbidden.value.code == 405
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        mt5.close()



def test_read_api_exposes_terminal_diagnostics_and_read_only_account_metrics() -> None:
    token = "v" * 40
    mt5 = client()
    server = create_read_only_server(mt5, access_token=token, port=0)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    headers = {"Authorization": f"Bearer {token}"}
    try:
        with urlopen(Request(f"{base}/v1/terminal", headers=headers), timeout=3) as response:
            terminal = json.loads(response.read())
        assert terminal["connected"] is True
        assert terminal["build"] == 6416
        assert terminal["package_version"] == "5.0.test"
        assert terminal["terminal_version"] == [500, 6231, 0]
        with urlopen(
            Request(f"{base}/v1/account/metrics", headers=headers), timeout=3
        ) as response:
            metrics = json.loads(response.read())
        assert metrics["login"] == 123456
        assert metrics["balance"] == "10000.0"
        assert metrics["currency"] == "USD"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        mt5.close()


def test_read_api_rejects_non_loopback_bind_and_weak_token() -> None:
    mt5 = client()
    with pytest.raises(ValueError):
        create_read_only_server(mt5, access_token="t" * 40, host="0.0.0.0")
    with pytest.raises(ValueError):
        create_read_only_server(mt5, access_token="short")
    mt5.close()


def test_history_coverage_endpoint_reports_terminal_bounds() -> None:
    token = "h" * 40
    mt5 = client()
    server = create_read_only_server(mt5, access_token=token, port=0)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    request = Request(
        f"{base}/v1/history/coverage?symbol=EURUSD&timeframe=M5&max_bars=100",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        with urlopen(request, timeout=3) as response:
            payload = json.loads(response.read())
        assert payload["instrument"] == "EURUSD"
        assert payload["timeframe"] == "M5"
        assert payload["returned_bars"] == 0
        assert payload["terminal_max_bars"] == 1000
        assert payload["limit_reached"] is False
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        mt5.close()


def test_symbol_metadata_endpoint_returns_broker_contract_fields() -> None:
    token = "m" * 40
    mt5 = client()
    server = create_read_only_server(mt5, access_token=token, port=0)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    request = Request(
        f"{base}/v1/symbol/metadata?symbol=EURUSD",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        with urlopen(request, timeout=3) as response:
            payload = json.loads(response.read())
        assert payload["symbol"] == "EURUSD"
        assert payload["contract_size"] == "100000.0"
        assert payload["volume_step"] == "0.01"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        mt5.close()


def test_account_quote_and_ranged_bars_api_endpoints() -> None:
    token = "r" * 40
    mt5 = client()
    server = create_read_only_server(mt5, access_token=token, port=0)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    headers = {"Authorization": f"Bearer {token}"}
    try:
        with urlopen(Request(f"{base}/v1/account", headers=headers), timeout=3) as response:
            account = json.loads(response.read())
        assert account["trade_mode"] == "demo"
        assert account["connected"] is True

        with urlopen(
            Request(f"{base}/v1/quote?symbol=EURUSD", headers=headers), timeout=3
        ) as response:
            quote = json.loads(response.read())
        assert quote["instrument"] == "EURUSD"
        assert float(quote["ask"]) > float(quote["bid"])

        bars_url = (
            f"{base}/v1/bars?symbol=EURUSD&timeframe=M5"
            "&from=2026-01-01T00:00:00Z&to=2026-01-02T00:00:00Z"
        )
        with urlopen(Request(bars_url, headers=headers), timeout=3) as response:
            bars = json.loads(response.read())
        assert len(bars) == 1
        assert bars[0]["close"] == "1.15"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        mt5.close()


def test_bars_api_rejects_non_utc_offsets() -> None:
    token = "u" * 40
    mt5 = client()
    server = create_read_only_server(mt5, access_token=token, port=0)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    url = (
        f"{base}/v1/bars?symbol=EURUSD&timeframe=M5"
        "&from=2026-01-01T03:30:00%2B03:30&to=2026-01-02T00:00:00Z"
    )
    try:
        with pytest.raises(HTTPError) as invalid:
            urlopen(Request(url, headers={"Authorization": f"Bearer {token}"}), timeout=3)
        assert invalid.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        mt5.close()
