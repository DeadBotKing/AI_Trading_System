"""One-shot Agent 3 feed collector; schedule with Windows Task Scheduler if desired."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.agents.agent_03_news_collector.registry import NewsSourceRegistry
from app.agents.agent_03_news_collector.runner import NewsCollectorRunner
from app.data.db import session_scope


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
    registry = NewsSourceRegistry.from_toml(args.config)
    with session_scope() as session:
        batch = NewsCollectorRunner(session, registry).collect_all(
            retry_attempts=args.retry_attempts,
            retry_backoff_seconds=args.retry_backoff_seconds,
        )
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
    print(
        f"Feed collection completed: attempted={batch.attempted}, "
        f"succeeded={batch.succeeded}, failed={batch.failed}"
    )
    return 1 if batch.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
