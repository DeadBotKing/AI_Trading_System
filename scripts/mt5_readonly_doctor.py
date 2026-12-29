"""Verify the configured demo MT5 terminal without sending any trade requests."""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict, is_dataclass
from datetime import datetime
from enum import Enum
from typing import Any

from app.domain.enums import Timeframe

from scripts.mt5_common import build_read_only_client, load_local_env


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    raise TypeError(f"unsupported JSON value: {type(value).__name__}")


def main() -> int:
    load_local_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", help="Optional broker symbol for a history coverage probe")
    parser.add_argument(
        "--timeframe",
        choices=[item.value for item in Timeframe],
        default="H1",
    )
    parser.add_argument(
        "--max-bars",
        type=int,
        default=int(os.getenv("MT5_MAX_HISTORY_BARS", "2000000")),
    )
    args = parser.parse_args()

    client = build_read_only_client()
    try:
        account = client.connect()
        result: dict[str, Any] = {
            "status": "connected",
            "account_mode": account.trade_mode.value,
            "demo_identity_verified": True,
            "terminal": client.terminal_snapshot(),
            "symbols": client.symbols(),
            "order_methods_available": False,
        }
        if args.symbol:
            batch = client.available_history(
                args.symbol, Timeframe(args.timeframe), max_bars=args.max_bars
            )
            result["history_coverage"] = {
                "symbol": batch.instrument,
                "timeframe": batch.timeframe.value,
                "returned_bars": len(batch.bars),
                "requested_max_bars": batch.requested_max_bars,
                "terminal_max_bars": batch.terminal_max_bars,
                "oldest_open_time_utc": batch.oldest_open_time_utc,
                "newest_open_time_utc": batch.newest_open_time_utc,
                "limit_reached": batch.limit_reached,
            }
        print(json.dumps(result, indent=2, default=_json_default))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, indent=2))
        return 1
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
