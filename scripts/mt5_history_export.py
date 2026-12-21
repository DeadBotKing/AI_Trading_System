"""Export previously ingested MT5 bars from PostgreSQL to CSV."""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.data.db import build_engine, build_session_factory, session_scope
from app.domain.enums import Timeframe
from app.services.mt5_data_bridge import export_bars_csv

from scripts.mt5_common import load_local_env


def _parse_utc(value: str | None) -> datetime | None:
    if value is None:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() != UTC.utcoffset(parsed):
        raise ValueError("date filters must be UTC-aware ISO-8601 timestamps")
    return parsed


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f"unsupported JSON value: {type(value).__name__}")


def main() -> int:
    load_local_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--timeframe", required=True, choices=[item.value for item in Timeframe])
    parser.add_argument("--from-utc")
    parser.add_argument("--to-utc")
    parser.add_argument("--output")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        parser.error("DATABASE_URL must be configured in local .env")
    try:
        start_utc = _parse_utc(args.from_utc)
        end_utc = _parse_utc(args.to_utc)
    except ValueError as exc:
        parser.error(str(exc))
    output = (
        Path(args.output)
        if args.output
        else Path("exports")
        / f"mt5_{args.symbol}_{args.timeframe}_{datetime.now(UTC):%Y%m%dT%H%M%SZ}.csv"
    )
    engine = build_engine(database_url)
    sessions = build_session_factory(engine)
    try:
        with session_scope(sessions) as session:
            report = export_bars_csv(
                session,
                args.symbol,
                Timeframe(args.timeframe),
                output,
                start_utc=start_utc,
                end_utc=end_utc,
                overwrite=args.overwrite,
            )
        print(json.dumps(asdict(report), indent=2, default=_json_default))
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
