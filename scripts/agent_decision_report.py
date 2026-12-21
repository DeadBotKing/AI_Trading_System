"""Generate a read-only Agent 05 forecast and Agent 06 decision report."""

from __future__ import annotations

import argparse
import os
from datetime import UTC, datetime
from pathlib import Path

from app.agents.agent_02_quant_analysis.service import QuantAnalysisService
from app.agents.agent_05_forecasting.baseline import ForecastResult, forecast_direction
from app.agents.agent_06_decision.engine import decide
from app.data.db import build_engine, build_session_factory, session_scope
from app.domain.enums import Timeframe

from scripts.mt5_common import load_local_env

_REQUIRED_TIMEFRAMES = (Timeframe.M5, Timeframe.M15, Timeframe.H1)


def _build_report(
    symbols: list[str],
    forecasts: dict[str, list[ForecastResult]],
    errors: dict[tuple[str, Timeframe], str],
    generated_at: datetime,
) -> str:
    lines = [
        "# گزارش پیش‌بینی و تصمیم چندتایم‌فریمی",
        "",
        f"- زمان تولید (UTC): {generated_at.isoformat()}",
        "- تایم‌فریم‌های تصمیم: M5، M15 و H1",
        "- Agent 05: روند، MACD، RSI و ایچیموکو",
        "- Agent 06: اجماع محافظه‌کارانه حداقل دو تایم‌فریم",
        "- نوع اجرا: فقط تحلیل و گزارش؛ بدون ارسال سفارش",
        "",
        (
            "> امتیاز توافق، احتمال آماری موفقیت معامله نیست. این نسخه یک خط مبنای قانون‌محور است، "
            "نه مدل ML آموزش‌دیده."
        ),
        "",
    ]
    for symbol in symbols:
        symbol_forecasts = forecasts.get(symbol, [])
        lines.extend([f"## {symbol}", ""])
        for timeframe in _REQUIRED_TIMEFRAMES:
            error = errors.get((symbol, timeframe))
            result = next(
                (item for item in symbol_forecasts if item.timeframe == timeframe.value),
                None,
            )
            if error is not None:
                lines.append(f"- **{timeframe.value}:** خطای تحلیل: {error}")
            elif result is None:
                lines.append(f"- **{timeframe.value}:** پیش‌بینی موجود نیست.")
            else:
                lines.append(
                    f"- **{timeframe.value}: {result.direction.value}** — "
                    f"رأی صعودی {result.up_votes}، نزولی {result.down_votes}، "
                    f"خنثی {result.neutral_votes} از {result.total_votes}؛ "
                    f"امتیاز توافق {result.confidence_score:.0%}"
                )
                if result.evidence:
                    lines.append("  - شواهد: " + "؛ ".join(result.evidence))
                if result.warnings:
                    lines.append("  - هشدار: " + "؛ ".join(result.warnings))

        decision = decide(symbol_forecasts)
        lines.extend(
            [
                "",
                f"- **تصمیم Agent 06: {decision.action.value}**",
                f"- دلیل: {', '.join(decision.reason_codes)}",
                f"- تایم‌فریم‌های تأییدکننده: {', '.join(decision.supporting_timeframes) or 'ندارد'}",
                f"- تایم‌فریم‌های متعارض: {', '.join(decision.opposing_timeframes) or 'ندارد'}",
                "",
                "---",
                "",
            ]
        )

    lines.extend(
        [
            "## محدودیت‌ها و ایمنی",
            "",
            "- BUY/SELL در این گزارش صرفاً جهت تحلیلی است و به معنی سفارش آماده اجرا نیست.",
            "- قیمت ورود، حد ضرر، حد سود، حجم معامله و تأیید ریسک در این مرحله تولید نمی‌شوند.",
            "- نبود داده، تایم‌فریم ناقص یا داده ناکافی باید به NO_TRADE منتهی شود.",
            "- ایچیموکو با ابر قابل مشاهده در زمان جاری محاسبه می‌شود؛ "
            "داده آینده وارد محاسبات نشده است.",
            "- پیش از استفاده عملی، مدل باید با داده تاریخی، تقسیم زمانی، "
            "walk-forward و آزمون خارج از نمونه ارزیابی شود.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    load_local_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", default="EURUSD_i,XAUUSD_i")
    parser.add_argument("--output", default="reports/agent_decisions.md")
    args = parser.parse_args()

    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        parser.error("DATABASE_URL must be configured in local .env")

    symbols = [item.strip() for item in args.symbols.split(",") if item.strip()]
    if not symbols:
        parser.error("at least one symbol is required")

    generated_at = datetime.now(UTC)
    engine = build_engine(database_url)
    sessions = build_session_factory(engine)
    forecasts: dict[str, list[ForecastResult]] = {symbol: [] for symbol in symbols}
    errors: dict[tuple[str, Timeframe], str] = {}
    try:
        for symbol in symbols:
            for timeframe in _REQUIRED_TIMEFRAMES:
                try:
                    with session_scope(sessions) as session:
                        features = QuantAnalysisService(session).analyze(
                            instrument=symbol,
                            timeframe=timeframe,
                            as_of_utc=generated_at,
                        )
                    forecasts[symbol].append(forecast_direction(features))
                except Exception as exc:
                    errors[(symbol, timeframe)] = f"{type(exc).__name__}: {exc}"
    finally:
        engine.dispose()

    report = _build_report(symbols, forecasts, errors, generated_at)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report, encoding="utf-8")
    print(f"Report written: {output.resolve()}")
    completed = sum(len(items) for items in forecasts.values())
    print(f"Forecasts completed: {completed}")
    print(f"Forecasts failed: {len(errors)}")
    decisions = sum(
        decide(forecasts[symbol]).action.value in {"BUY", "SELL", "HOLD", "NO_TRADE"}
        for symbol in symbols
    )
    print(f"Decisions generated: {decisions}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
