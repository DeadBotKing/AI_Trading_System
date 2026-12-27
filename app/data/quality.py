"""Explicit data-quality checks; findings are returned, never silently repaired."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class QualityFinding:
    code: str
    severity: str
    detail: str


def validate_ohlc(
    *, open_price: Decimal, high: Decimal, low: Decimal, close: Decimal
) -> tuple[QualityFinding, ...]:
    findings: list[QualityFinding] = []
    if min(open_price, high, low, close) <= 0:
        findings.append(
            QualityFinding("OHLC_NON_POSITIVE", "error", "all OHLC prices must be positive")
        )
    if high < max(open_price, close, low):
        findings.append(
            QualityFinding("OHLC_HIGH_INVALID", "error", "high is below another OHLC value")
        )
    if low > min(open_price, close, high):
        findings.append(
            QualityFinding("OHLC_LOW_INVALID", "error", "low is above another OHLC value")
        )
    return tuple(findings)


def validate_availability(
    *, event_time_utc: datetime, available_at_utc: datetime
) -> tuple[QualityFinding, ...]:
    if event_time_utc.tzinfo is None or available_at_utc.tzinfo is None:
        return (QualityFinding("NAIVE_TIMESTAMP", "error", "timestamps must be timezone-aware"),)
    if available_at_utc < event_time_utc:
        return (
            QualityFinding(
                "AVAILABILITY_BEFORE_EVENT", "error", "available_at_utc precedes event_time_utc"
            ),
        )
    return ()
