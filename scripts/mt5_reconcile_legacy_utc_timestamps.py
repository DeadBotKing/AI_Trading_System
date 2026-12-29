"""Dry-run or append-only repair of legacy MT5 bar and tick timestamps."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from datetime import datetime
from enum import Enum
from typing import Any

from app.data.db import build_engine, build_session_factory, session_scope
from app.services.mt5_timestamp_repair import reconcile_legacy_mt5_timestamps

from scripts.mt5_common import load_local_env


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
        "--apply",
        action="store_true",
        help="append corrected rows and supersession revisions (default is dry-run)",
    )
    parser.add_argument("--limit", type=int, default=100_000)
    args = parser.parse_args()
    from os import getenv

    database_url = getenv("DATABASE_URL", "").strip()
    if not database_url:
        parser.error("DATABASE_URL must be configured in local .env")
    engine = build_engine(database_url)
    sessions = build_session_factory(engine)
    try:
        with session_scope(sessions) as session:
            report = reconcile_legacy_mt5_timestamps(
                session,
                apply=args.apply,
                limit=args.limit,
            )
        print(json.dumps(asdict(report), indent=2, default=_json_default))
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
