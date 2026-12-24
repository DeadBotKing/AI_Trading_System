"""Generate Agent 05/06 reports using persisted Agent 2 feature snapshots."""

from __future__ import annotations

import argparse
import os
from datetime import UTC, datetime
from pathlib import Path

from app.agents.agent_02_quant_analysis.service import QuantAnalysisService
from app.agents.agent_05_forecasting.baseline import ForecastResult, forecast_direction
from app.agents.agent_05_forecasting.factory import build_local_scenario_forecaster
from app.agents.agent_05_forecasting.local_model import ScenarioForecast
from app.agents.agent_05_forecasting.statistical import StatisticalForecast, StatisticalForecaster
from app.agents.agent_06_decision.factory import build_local_decision_explainer
from app.agents.agent_06_decision.scenario_consensus import decide_with_scenarios
from app.data.db import build_engine, build_session_factory, session_scope
from app.domain.enums import Timeframe

from scripts.mt5_common import load_local_env

_REQUIRED_TIMEFRAMES = (Timeframe.M5, Timeframe.M15, Timeframe.H1)
_TIMEFRAME_MINUTES = {
    Timeframe.M5: 5,
    Timeframe.M15: 15,
    Timeframe.H1: 60,
}


def _build_report(
    symbols: list[str],
    forecasts: dict[str, list[ForecastResult]],
    scenario_forecasts: dict[str, list[ScenarioForecast]],
    statistical_forecasts: dict[str, list[StatisticalForecast]],
    errors: dict[tuple[str, Timeframe], str],
    scenario_errors: dict[tuple[str, Timeframe], str],
    statistical_errors: dict[tuple[str, Timeframe], str],
    generated_at: datetime,
) -> str:
    lines = [
        "# گزارش پیش‌بینی و تصمیم چندتایم‌فریمی",
        "",
        f"- زمان تولید (UTC): {generated_at.isoformat()}",
        "- تایم‌فریم‌های تصمیم: M5، M15 و H1",
        "- Agent 05: تحلیل تکنیکال + خط مبنای آماری + سناریوهای مدل زبانی محلی",
        "- Agent 06: اجماع تکنیکال با تأیید مستقل سناریوهای مدل محلی",
        "- Agent 02: ویژگی‌های محاسبه‌شده و Snapshot منبع به‌صورت immutable ذخیره می‌شوند.",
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
            statistical_error = statistical_errors.get((symbol, timeframe))
            statistical = next(
                (
                    item
                    for item in statistical_forecasts.get(symbol, [])
                    if item.timeframe == timeframe.value
                ),
                None,
            )
            scenario_error = scenario_errors.get((symbol, timeframe))
            scenario = next(
                (
                    item
                    for item in scenario_forecasts.get(symbol, [])
                    if item.timeframe == timeframe.value
                ),
                None,
            )
            if error is not None:
                lines.append(f"- **{timeframe.value}:** خطای تحلیل تکنیکال: {error}")
            elif result is None:
                lines.append(f"- **{timeframe.value}:** پیش‌بینی تکنیکال موجود نیست.")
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
            if scenario_error is not None:
                lines.append(f"  - خطای مدل محلی: {scenario_error}")
            elif scenario is not None:
                lines.append(
                    "  - سناریوی مدل محلی: "
                    f"صعودی {scenario.bullish_probability:.0%}، "
                    f"نزولی {scenario.bearish_probability:.0%}، "
                    f"خنثی {scenario.neutral_probability:.0%}؛ "
                    f"افق {scenario.horizon_bars} کندل"
                )
                lines.append(f"  - عدم‌قطعیت: {scenario.uncertainty}")
            if statistical_error is not None:
                lines.append(f"  - خطای خط مبنای آماری: {statistical_error}")
            elif statistical is not None:
                lines.append(
                    "  - خط مبنای آماری (بدون کالیبراسیون): "
                    f"Random Walk={statistical.naive_price}; "
                    f"Drift={statistical.drift_price}; "
                    f"بازه 80٪=[{statistical.lower_80}, {statistical.upper_80}]؛ "
                    f"بازه 95٪=[{statistical.lower_95}, {statistical.upper_95}]؛ "
                    f"افق={statistical.horizon_bars} کندل"
                )

        decision = decide_with_scenarios(
            symbol_forecasts,
            scenario_forecasts.get(symbol, []),
        )
        lines.extend(
            [
                "",
                f"- **تصمیم Agent 06: {decision.action.value}**",
                f"- دلیل: {', '.join(decision.reason_codes)}",
                (
                    "- تایم‌فریم‌های تأییدکننده: "
                    f"{', '.join(decision.supporting_timeframes) or 'ندارد'}"
                ),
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
            "- بازه‌های آماری با فرض بازده لگاریتمی مستقل و تقریب نرمال محاسبه می‌شوند؛ "
            "این بازه‌ها تضمین پوشش یا احتمال کالیبره‌شده نیستند.",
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
    parser.add_argument(
        "--horizon-bars",
        type=int,
        default=12,
        help="forecast horizon in M5 bars; converted to the same elapsed horizon for M15/H1",
    )
    args = parser.parse_args()

    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        parser.error("DATABASE_URL must be configured in local .env")

    symbols = [item.strip() for item in args.symbols.split(",") if item.strip()]
    if not symbols:
        parser.error("at least one symbol is required")
    if not 1 <= args.horizon_bars <= 1000:
        parser.error("--horizon-bars must be between 1 and 1000")
    horizon_minutes = args.horizon_bars * _TIMEFRAME_MINUTES[Timeframe.M5]
    horizon_bars_by_timeframe: dict[Timeframe, int] = {}
    for timeframe in _REQUIRED_TIMEFRAMES:
        interval_minutes = _TIMEFRAME_MINUTES[timeframe]
        if horizon_minutes % interval_minutes:
            parser.error(
                "--horizon-bars must produce an exact common horizon across M5, M15 and H1"
            )
        timeframe_horizon = horizon_minutes // interval_minutes
        if not 1 <= timeframe_horizon <= 1000:
            parser.error("converted timeframe horizon must be between 1 and 1000 bars")
        horizon_bars_by_timeframe[timeframe] = timeframe_horizon

    generated_at = datetime.now(UTC)
    engine = build_engine(database_url)
    sessions = build_session_factory(engine)
    forecasts: dict[str, list[ForecastResult]] = {symbol: [] for symbol in symbols}
    scenario_forecasts: dict[str, list[ScenarioForecast]] = {symbol: [] for symbol in symbols}
    statistical_forecasts: dict[str, list[StatisticalForecast]] = {symbol: [] for symbol in symbols}
    errors: dict[tuple[str, Timeframe], str] = {}
    scenario_errors: dict[tuple[str, Timeframe], str] = {}
    statistical_errors: dict[tuple[str, Timeframe], str] = {}
    feature_sets_persisted = 0
    statistical_forecaster = StatisticalForecaster()
    try:
        scenario_forecaster = build_local_scenario_forecaster()
        scenario_setup_error = None
    except Exception as exc:
        scenario_forecaster = None
        scenario_setup_error = f"{type(exc).__name__}: {exc}"
    try:
        for symbol in symbols:
            for timeframe in _REQUIRED_TIMEFRAMES:
                try:
                    with session_scope(sessions) as session:
                        analysis_service = QuantAnalysisService(session)
                        persisted = analysis_service.analyze_and_persist(
                            instrument=symbol,
                            timeframe=timeframe,
                            as_of_utc=generated_at,
                        )
                        features = persisted.features
                        closed_bars = analysis_service.load_closed_bars(
                            instrument=symbol,
                            timeframe=timeframe,
                            as_of_utc=generated_at,
                        )
                    feature_sets_persisted += 1
                    forecasts[symbol].append(forecast_direction(features))
                    try:
                        statistical_forecasts[symbol].append(
                            statistical_forecaster.forecast(
                                instrument=symbol,
                                timeframe=timeframe,
                                bars=closed_bars,
                                as_of_utc=generated_at,
                                horizon_bars=horizon_bars_by_timeframe[timeframe],
                                data_quality_status=(
                                    features.values.get("data_quality_status")
                                    if isinstance(features.values.get("data_quality_status"), str)
                                    else None
                                ),
                            )
                        )
                    except Exception as statistical_exc:
                        statistical_errors[(symbol, timeframe)] = (
                            f"{type(statistical_exc).__name__}: {statistical_exc}"
                        )
                    if scenario_forecaster is None:
                        scenario_errors[(symbol, timeframe)] = (
                            scenario_setup_error or "local model is not configured"
                        )
                    else:
                        try:
                            scenario_forecasts[symbol].append(
                                scenario_forecaster.forecast(
                                    features,
                                    horizon_bars=horizon_bars_by_timeframe[timeframe],
                                )
                            )
                        except Exception as model_exc:
                            scenario_errors[(symbol, timeframe)] = (
                                f"{type(model_exc).__name__}: {model_exc}"
                            )
                except Exception as exc:
                    errors[(symbol, timeframe)] = f"{type(exc).__name__}: {exc}"
    finally:
        engine.dispose()

    report = _build_report(
        symbols,
        forecasts,
        scenario_forecasts,
        statistical_forecasts,
        errors,
        scenario_errors,
        statistical_errors,
        generated_at,
    )
    # Optional local narrative: it may explain, but never alter, the deterministic action.
    narrative_lines = ["", "## توضیح تکمیلی مدل محلی Agent 06", ""]
    try:
        explainer = build_local_decision_explainer()
    except Exception as exc:
        explainer = None
        setup_error = f"{type(exc).__name__}: {exc}"
    else:
        setup_error = "local explainer unavailable"
    for symbol in symbols:
        decision = decide_with_scenarios(forecasts[symbol], scenario_forecasts[symbol])
        if explainer is None:
            narrative_lines.append(f"- {symbol}: توضیح در دسترس نیست ({setup_error}).")
            continue
        try:
            narrative = explainer.explain(
                decision,
                forecasts[symbol],
                scenario_forecasts[symbol],
            )
            narrative_lines.extend(
                [
                    f"### {symbol}",
                    f"- اقدام قطعی (غیرقابل تغییر): {narrative.action.value}",
                    f"- تحلیل: {narrative.thesis}",
                    f"- شواهد: {'؛ '.join(narrative.evidence)}",
                    f"- شرایط ابطال: {'؛ '.join(narrative.invalidation_conditions)}",
                    f"- عدم قطعیت: {narrative.uncertainty}",
                    "",
                ]
            )
        except Exception as exc:
            message = f"- {symbol}: توضیح رد شد یا در دسترس نیست ({type(exc).__name__}: {exc})."
            narrative_lines.append(message)
    report += "\n".join(narrative_lines) + "\n"

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report, encoding="utf-8")
    print(f"Report written: {output.resolve()}")
    completed = sum(len(items) for items in forecasts.values())
    print(f"Forecasts completed: {completed}")
    print(f"Agent 2 feature sets persisted: {feature_sets_persisted}")
    print(f"Forecasts failed: {len(errors)}")
    decisions = sum(
        decide_with_scenarios(
            forecasts[symbol],
            scenario_forecasts[symbol],
        ).action.value
        in {"BUY", "SELL", "HOLD", "NO_TRADE"}
        for symbol in symbols
    )
    print(f"Decisions generated: {decisions}")
    statistical_count = sum(len(items) for items in statistical_forecasts.values())
    print(f"Statistical forecasts completed: {statistical_count}")
    print(f"Statistical forecasts failed: {len(statistical_errors)}")
    scenario_count = sum(len(items) for items in scenario_forecasts.values())
    print(f"Local scenario forecasts completed: {scenario_count}")
    print(f"Local scenario forecasts failed: {len(scenario_errors)}")
    return 1 if errors or scenario_errors or statistical_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
