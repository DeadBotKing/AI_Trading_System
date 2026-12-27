"""One-shot Agent 3 feed collector; schedule with Windows Task Scheduler if desired."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
from app.agents.agent_03_news_collector.runner import NewsCollectorRunner
from app.data.db import build_engine, build_session_factory, session_scope


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Collect configured free official news feeds.")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/news_sources.toml"),
        help="TOML source registry path",
    )
    parser.add_argument(
        "--retry-attempts",
        type=int,
        default=2,
        help="Retries after the initial request for transient transport errors (0..5)",
    )
    parser.add_argument(
        "--retry-backoff-seconds",
        type=float,
        default=1.0,
        help="Initial exponential retry delay in seconds (0..30)",
    )
    args = parser.parse_args(argv)
    load_dotenv()
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        parser.error("DATABASE_URL must be set in the environment or .env file")
    registry = NewsSourceRegistry.from_toml(args.config)
    engine = build_engine(database_url)
    session_factory = build_session_factory(engine)
    try:
        with session_scope(session_factory) as session:
            batch = NewsCollectorRunner(
                session,
                registry,
                audit_session_factory=session_factory,
            ).collect_all(
                retry_attempts=args.retry_attempts,
                retry_backoff_seconds=args.retry_backoff_seconds,
            )
    finally:
        engine.dispose()
    for report in batch.reports:
        print(
            f"{report.source_key}: parsed={report.parsed}, inserted={report.inserted}, "
            f"unchanged={report.unchanged}, revisions={report.revisions}"
        )
    for error in batch.errors:
        print(
            f"{error.source_key}: {error.error_type}: {error.message}",
            file=sys.stderr,
        )
    print(f"Collection run ID: {batch.run_id}")
    print(
        f"Feed collection completed: attempted={batch.attempted}, "
        f"succeeded={batch.succeeded}, failed={batch.failed}"
    )
    return 1 if batch.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
