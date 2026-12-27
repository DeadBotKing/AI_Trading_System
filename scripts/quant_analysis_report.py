"""Generate a quantitative report and persist reproducible Agent 2 features."""

from __future__ import annotations

import argparse
import os
from datetime import UTC, datetime
from pathlib import Path

from app.agents.agent_02_quant_analysis.indicators import FEATURE_VERSION, QuantFeatureSet
from app.agents.agent_02_quant_analysis.service import QuantAnalysisService
from app.data.db import build_engine, build_session_factory, session_scope
from app.domain.enums import Timeframe
from scripts.mt5_common import load_local_env


def _format_value(value: object) -> str:
    if value is None:
        return "ناموجود"
    if isinstance(value, str):
        return value
    return f"{value:.8f}"


def _interpret(values: dict[str, object]) -> list[str]:
    notes: list[str] = []
    regime = values.get("market_regime")
    if regime == "uptrend":
        notes.append("ساختار میانگین‌ها و قیمت با روند صعودی سازگار است.")
    elif regime == "downtrend":
        notes.append("ساختار میانگین‌ها و قیمت با روند نزولی سازگار است.")
    elif regime == "range_or_transition":
        notes.append("بازار در وضعیت خنثی یا گذار قرار دارد؛ جهت روند قطعی نیست.")
    else:
        notes.append("برای تعیین وضعیت روند، داده کافی در دسترس نیست.")

    rsi = values.get("rsi_14")
    if rsi is not None and not isinstance(rsi, str):
        if rsi >= 70:
            notes.append("RSI در محدوده اشباع خرید است؛ احتمال اصلاح قیمت باید بررسی شود.")
        elif rsi >= 65:
            notes.append("RSI به محدوده اشباع خرید نزدیک است؛ مومنتوم صعودی را با احتیاط ارزیابی کنید.")
        elif rsi <= 30:
            notes.append("RSI در محدوده اشباع فروش است؛ احتمال واکنش قیمت باید بررسی شود.")
        elif rsi <= 35:
            notes.append("RSI به محدوده اشباع فروش نزدیک است؛ فشار فروش بالاست، اما برگشت قیمت تأیید نشده است.")
        else:
            notes.append("RSI در محدوده میانی است و به‌تنهایی سیگنال اشباع نمی‌دهد.")

    macd = values.get("macd")
    signal = values.get("macd_signal")
    if macd is not None and signal is not None:
        if not isinstance(macd, str) and not isinstance(signal, str):
            if macd > signal:
                notes.append("MACD بالاتر از خط سیگنال قرار دارد؛ مومنتوم کوتاه‌مدت مثبت‌تر است.")
            elif macd < signal:
                notes.append("MACD پایین‌تر از خط سیگنال قرار دارد؛ مومنتوم کوتاه‌مدت ضعیف‌تر است.")
            else:
                notes.append("MACD با خط سیگنال برابر است.")

    return notes


def _build_report(
    results: list[tuple[str, Timeframe, QuantFeatureSet | Exception]], generated_at: datetime
) -> str:
    lines = [
        "# گزارش تحلیل کمی بازار",
        "",
        f"- زمان تولید (UTC): {generated_at.isoformat()}",
        "- منبع: داده‌های ذخیره‌شده در PostgreSQL از پل خواندنی MetaTrader 5",
        f"- نسخه ویژگی‌ها: {FEATURE_VERSION} (Wilder ADX/ATR, market structure and aligned Ichimoku)",
        "- ماهیت گزارش: تحلیلی؛ بدون صدور سیگنال یا ارسال سفارش",
        "",
        "> این گزارش توصیه مالی یا تضمین جهت آینده قیمت نیست. تفسیرها صرفاً توصیف شاخص‌های محاسبه‌شده‌اند.",
        "",
    ]
    for symbol, timeframe, result in results:
        lines.extend([f"## {symbol} — {timeframe.value}", ""])
        if isinstance(result, Exception):
            lines.extend([f"خطا در تحلیل: {result}", ""])
            continue

        values = result.values
        lines.extend(
            [
                f"- تعداد کندل‌های بسته‌شده: {result.sample_size}",
                f"- زمان مرجع تحلیل (UTC): {result.as_of_utc.isoformat()}",
                f"- وضعیت بازار: **{_format_value(values.get('market_regime'))}**",
                "",
                "| شاخص | مقدار |",
                "|---|---:|",
            ]
        )
        labels = {
            "last_close": "Last Close",
            "sma_20": "SMA 20",
            "sma_50": "SMA 50",
            "ema_12": "EMA 12",
            "ema_26": "EMA 26",
            "macd": "MACD",
            "macd_signal": "MACD Signal",
            "rsi_14": "RSI 14",
            "atr_14": "ATR 14 (Wilder)",
            "adx_14": "ADX 14 (Wilder)",
            "plus_di_14": "+DI 14",
            "minus_di_14": "-DI 14",
            "bollinger_mid_20": "Bollinger Mid 20",
            "bollinger_upper_20": "Bollinger Upper 20",
            "bollinger_lower_20": "Bollinger Lower 20",
            "realized_volatility": "Realized Volatility",
            "support_window": "Support (window)",
            "resistance_window": "Resistance (window)",
            "swing_high_latest": "Latest Confirmed Swing High",
            "swing_high_previous": "Previous Confirmed Swing High",
            "swing_low_latest": "Latest Confirmed Swing Low",
            "swing_low_previous": "Previous Confirmed Swing Low",
            "market_structure": "Market Structure",
            "breakout_state": "Breakout / Fakeout Candidate",
            "bar_gap_count": "Missing-Bar Candidates",
            "irregular_interval_count": "Irregular Bar Intervals",
            "last_bar_age_seconds": "Last Closed Bar Age (seconds)",
            "data_quality_status": "Data Quality Status",
            "ichimoku_tenkan_sen": "Ichimoku Tenkan-sen",
            "ichimoku_kijun_sen": "Ichimoku Kijun-sen",
            "ichimoku_senkou_span_a_visible": "Ichimoku Visible Senkou Span A",
            "ichimoku_senkou_span_b_visible": "Ichimoku Visible Senkou Span B",
            "ichimoku_cloud_top": "Ichimoku Visible Cloud Top",
            "ichimoku_cloud_bottom": "Ichimoku Visible Cloud Bottom",
            "ichimoku_price_vs_cloud": "Price vs Visible Cloud",
            "ichimoku_cloud_bias": "Ichimoku Cloud Bias",
            "ichimoku_tk_state": "Ichimoku Tenkan/Kijun State",
            "ichimoku_chikou_state": "Ichimoku Chikou State",
        }
        for key, label in labels.items():
            lines.append(f"| {label} | {_format_value(values.get(key))} |")

        lines.extend(["", "### تفسیر شاخص‌ها", ""])
        lines.extend(f"- {note}" for note in _interpret(values))
        if result.warnings:
            lines.extend(["", "### هشدارهای محاسباتی", ""])
            lines.extend(f"- {warning}" for warning in result.warnings)
        else:
            lines.append("- هشدار مربوط به کمبود داده در محاسبات ثبت نشده است.")
        lines.extend(["", "---", ""])

    lines.extend(
        [
            "## محدودیت‌ها",
            "",
            "- این نسخه فقط Agent 2 را اجرا می‌کند؛ پیش‌بینی‌گر، تحلیل خبر و موتور تصمیم‌گیری فعال نیستند.",
            "- حمایت و مقاومت، کمینه و بیشینه پنجره اخیر هستند و الزاماً سطوح معتبر معاملاتی نیستند.",
            "- RSI، MACD و سایر اندیکاتورها باید در کنار کیفیت داده، هزینه معامله و مدیریت ریسک ارزیابی شوند.",
            "- هیچ سفارش معاملاتی توسط این ابزار ارسال نمی‌شود.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    load_local_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", default="EURUSD_i,XAUUSD_i")
    parser.add_argument("--timeframes", default="M5,M15,H1")
    parser.add_argument("--output", default="reports/market_analysis.md")
    args = parser.parse_args()

    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        parser.error("DATABASE_URL must be configured in local .env")

    symbols = [item.strip() for item in args.symbols.split(",") if item.strip()]
    timeframe_names = [item.strip() for item in args.timeframes.split(",") if item.strip()]
    valid_timeframes = {item.value: item for item in Timeframe}
    invalid = [item for item in timeframe_names if item not in valid_timeframes]
    if not symbols or not timeframe_names or invalid:
        parser.error(f"provide symbols and valid timeframes; invalid timeframes: {invalid}")

    generated_at = datetime.now(UTC)
    engine = build_engine(database_url)
    sessions = build_session_factory(engine)
    results: list[tuple[str, Timeframe, QuantFeatureSet | Exception]] = []
    feature_sets_persisted = 0
    try:
        for symbol in symbols:
            for name in timeframe_names:
                timeframe = valid_timeframes[name]
                try:
                    with session_scope(sessions) as session:
                        persisted = QuantAnalysisService(session).analyze_and_persist(
                            instrument=symbol,
                            timeframe=timeframe,
                            as_of_utc=generated_at,
                        )
                        result = persisted.features
                    results.append((symbol, timeframe, result))
                    feature_sets_persisted += 1
                except Exception as exc:
                    results.append((symbol, timeframe, exc))
    finally:
        engine.dispose()

    report = _build_report(results, generated_at)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report, encoding="utf-8")
    print(f"Report written: {output.resolve()}")
    print(f"Analyses completed: {sum(not isinstance(item[2], Exception) for item in results)}")
    print(f"Feature sets persisted: {feature_sets_persisted}")
    print(f"Analyses failed: {sum(isinstance(item[2], Exception) for item in results)}")
    return 1 if any(isinstance(item[2], Exception) for item in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
