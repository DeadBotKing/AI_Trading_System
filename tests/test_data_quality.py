"""Explicit data-quality validation tests."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from app.data.quality import validate_availability, validate_ohlc

def test_ohlc_inconsistency_is_flagged() -> None:
    findings = validate_ohlc(open_price=Decimal("10"), high=Decimal("9"),
                             low=Decimal("8"), close=Decimal("11"))
    assert {item.code for item in findings} == {"OHLC_HIGH_INVALID"}

def test_availability_before_event_is_flagged() -> None:
    now = datetime.now(timezone.utc)
    findings = validate_availability(event_time_utc=now, available_at_utc=now-timedelta(seconds=1))
    assert findings[0].code == "AVAILABILITY_BEFORE_EVENT"

def test_naive_data_timestamps_are_flagged() -> None:
    now = datetime.now()
    findings = validate_availability(event_time_utc=now, available_at_utc=now)
    assert findings[0].code == "NAIVE_TIMESTAMP"
