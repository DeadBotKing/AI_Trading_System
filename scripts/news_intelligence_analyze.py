"""Analyze point-in-time visible news with the configured local model and persist assessments."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from typing import Any

from app.agents.agent_04_news_intelligence.factory import build_news_intelligence_analyzer
from app.agents.agent_04_news_intelligence.service import NewsIntelligenceService
from app.data.db import session_scope

from scripts.mt5_common import load_local_env


def _parse_as_of(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("as-of must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != UTC.utcoffset(parsed):
        raise argparse.ArgumentTypeError("as-of must include an explicit UTC offset")
    return parsed.astimezone(UTC)


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f"unsupported JSON value: {type(value).__name__}")


def main(argv: list[str] | None = None) -> int:
    load_local_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--as-of",
        type=_parse_as_of,
        default=None,
        help="UTC-aware ISO-8601 cutoff; defaults to the current UTC time",
    )
    parser.add_argument(
        "--article-keys",
        default="",
        help="Optional comma-separated stable article keys to analyze",
    )
    args = parser.parse_args(argv)
    as_of_utc = args.as_of or datetime.now(UTC)
    article_keys = [item.strip() for item in args.article_keys.split(",") if item.strip()]
    analyzer = build_news_intelligence_analyzer()

    with session_scope() as session:
        results = NewsIntelligenceService(session, analyzer).analyze_available(
            as_of_utc=as_of_utc,
            article_keys=article_keys or None,
        )

    output = [
        {
            "article_revision_id": item.article_revision_id,
            "reused_existing": item.reused_existing,
            "assessment": item.assessment.model_dump(mode="json"),
        }
        for item in results
    ]
    print(
        json.dumps(
            {
                "as_of_utc": as_of_utc,
                "model_version": analyzer.model_version,
                "assessed_count": len(results),
                "new_assessments": sum(not item.reused_existing for item in results),
                "reused_assessments": sum(item.reused_existing for item in results),
                "results": output,
            },
            default=_json_default,
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
