"""Import the maximum available MT5 bar history into PostgreSQL, read-only at broker side."""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict
from datetime import datetime
from enum import Enum
from typing import Any

from app.agents.agent_01_market_data.collector import MarketDataCollector
from app.data.db import build_engine, build_session_factory, session_scope
from app.domain.enums import Timeframe
from app.services.mt5_data_bridge import persist_quote

from scripts.mt5_common import build_read_only_client, load_local_env


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    raise TypeError(f"unsupported JSON value: {type(value).__name__}")


def main() -> int:
    load_local_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--symbols",
        default=os.getenv("MT5_SYMBOLS", os.getenv("ENABLED_INSTRUMENTS", "EURUSD,XAUUSD,BTCUSD")),
    )
    parser.add_argument(
        "--timeframes",
        default=os.getenv("MT5_TIMEFRAMES", "M1,M5,M15,M30,H1,H4,D1,W1"),
    )
    parser.add_argument(
        "--max-bars",
        type=int,
        default=int(os.getenv("MT5_MAX_HISTORY_BARS", "2000000")),
    )
    args = parser.parse_args()
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        parser.error("DATABASE_URL must be configured in local .env")
    symbols = tuple(item.strip() for item in args.symbols.split(",") if item.strip())
    timeframes = tuple(
        Timeframe(item.strip().upper()) for item in args.timeframes.split(",") if item.strip()
    )
    if not symbols or not timeframes:
        parser.error("At least one symbol and timeframe are required")

    engine = build_engine(database_url)
    sessions = build_session_factory(engine)
    client = build_read_only_client()
    failures: list[dict[str, str]] = []
    reports: list[dict[str, Any]] = []
    try:
        client.connect()
        collector = MarketDataCollector(client, audit_session_factory=sessions)
        available_symbols = set(client.symbols())
        valid_symbols: list[str] = []
        for symbol in symbols:
            if symbol not in available_symbols:
                failures.append({"symbol": symbol, "error": "symbol_not_found_in_terminal"})
                continue
            valid_symbols.append(symbol)
            try:
                quote = client.quote(symbol)
                with session_scope(sessions) as session:
                    quote_result = persist_quote(session, quote)
                print(
                    json.dumps(
                        {
                            "quote": {
                                "symbol": symbol,
                                "observed_at_utc": quote.observed_at_utc,
                                "inserted": quote_result.inserted,
                                "duplicates": quote_result.duplicates,
                            }
                        },
                        default=_json_default,
                    )
                )
            except Exception as exc:
                failures.append({"symbol": symbol, "error": f"quote_snapshot_failed: {exc}"})

        if valid_symbols:
            try:
                # One collector call fetches every requested symbol/timeframe pair
                # before its single atomic persistence phase. Do not regress to a
                # per-pair loop: that would persist early pairs before later fetches.
                with session_scope(sessions) as session:
                    batch_reports = collector.collect(
                        session,
                        symbols=tuple(valid_symbols),
                        timeframes=timeframes,
                        max_bars=args.max_bars,
                    )
                for report in batch_reports:
                    report_data = asdict(report)
                    reports.append(report_data)
                    print(
                        json.dumps(
                            {"completed": report_data},
                            default=_json_default,
                        )
                    )
            except Exception as exc:
                for symbol in valid_symbols:
                    for timeframe in timeframes:
                        failures.append(
                            {
                                "symbol": symbol,
                                "timeframe": timeframe.value,
                                "error": f"atomic_history_batch_failed: {exc}",
                            }
                        )
        summary = {
            "status": "completed" if not failures else "completed_with_errors",
            "completed_pairs": len(reports),
            "failed_pairs": len(failures),
            "failures": failures,
        }
        print(json.dumps(summary, indent=2))
        return 0 if not failures else 1
    finally:
        client.close()
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
