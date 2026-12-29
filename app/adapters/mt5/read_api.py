"""Authenticated loopback-only HTTP facade exposing GET-only MT5 reads."""

from __future__ import annotations

import hmac
import ipaddress
import json
from dataclasses import asdict, is_dataclass
from datetime import datetime
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

from pydantic import BaseModel

from app.adapters.mt5.client import Mt5ReadOnlyClient
from app.domain.enums import Timeframe


def _json_default(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    if hasattr(value, "value"):
        return value.value
    raise TypeError(f"unsupported JSON value: {type(value).__name__}")


def _parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    offset = parsed.utcoffset()
    if parsed.tzinfo is None or offset is None:
        raise ValueError("timestamps must include a UTC offset")
    if offset.total_seconds() != 0:
        raise ValueError("timestamps must be UTC")
    return parsed


def create_read_only_server(
    client: Mt5ReadOnlyClient,
    *,
    access_token: str,
    host: str = "127.0.0.1",
    port: int = 8765,
) -> ThreadingHTTPServer:
    """Create an authenticated read-only server; non-loopback binds are rejected."""
    if len(access_token) < 32:
        raise ValueError("access_token must contain at least 32 characters")
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError as exc:
        raise ValueError("host must be a loopback IP address") from exc
    if not loopback:
        raise ValueError("MT5 read API must bind to loopback only")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            # Avoid leaking bearer tokens or query values into default HTTP logs.
            return

        def _send(self, status: int, payload: Any) -> None:
            body = json.dumps(payload, default=_json_default, separators=(",", ":")).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self) -> bool:
            supplied = self.headers.get("Authorization", "")
            prefix = "Bearer "
            return supplied.startswith(prefix) and hmac.compare_digest(
                supplied[len(prefix) :], access_token
            )

        def do_GET(self) -> None:
            if not self._authorized():
                self._send(401, {"error": "unauthorized"})
                return
            parsed = urlsplit(self.path)
            query = parse_qs(parsed.query)
            try:
                payload: Any
                if parsed.path == "/v1/account":
                    payload = client.account_snapshot()
                elif parsed.path == "/v1/account/metrics":
                    payload = client.account_metrics()
                elif parsed.path == "/v1/terminal":
                    payload = client.terminal_snapshot()
                elif parsed.path == "/v1/symbols":
                    payload = {"symbols": client.symbols()}
                elif parsed.path == "/v1/symbol/metadata":
                    payload = client.symbol_metadata(query["symbol"][0])
                elif parsed.path == "/v1/quote":
                    payload = client.quote(query["symbol"][0])
                elif parsed.path == "/v1/history/coverage":
                    symbol = query["symbol"][0]
                    timeframe = Timeframe(query["timeframe"][0])
                    max_bars = int(query.get("max_bars", ["2000000"])[0])
                    batch = client.available_history(symbol, timeframe, max_bars=max_bars)
                    payload = {
                        "instrument": batch.instrument,
                        "timeframe": batch.timeframe.value,
                        "returned_bars": len(batch.bars),
                        "requested_max_bars": batch.requested_max_bars,
                        "terminal_max_bars": batch.terminal_max_bars,
                        "limit_reached": batch.limit_reached,
                        "oldest_open_time_utc": batch.oldest_open_time_utc,
                        "newest_open_time_utc": batch.newest_open_time_utc,
                    }
                elif parsed.path == "/v1/bars":
                    payload = client.bars(
                        query["symbol"][0],
                        Timeframe(query["timeframe"][0]),
                        _parse_utc(query["from"][0]),
                        _parse_utc(query["to"][0]),
                    )
                else:
                    self._send(404, {"error": "not_found"})
                    return
                self._send(200, payload)
            except (KeyError, ValueError) as exc:
                self._send(400, {"error": "invalid_request", "detail": str(exc)})
            except Exception:
                self._send(502, {"error": "upstream_read_failed"})

        def do_POST(self) -> None:
            self._send(405, {"error": "method_not_allowed"})

        def do_PUT(self) -> None:
            self._send(405, {"error": "method_not_allowed"})

        def do_PATCH(self) -> None:
            self._send(405, {"error": "method_not_allowed"})

        def do_DELETE(self) -> None:
            self._send(405, {"error": "method_not_allowed"})

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server
