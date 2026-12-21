"""Broker wall-clock normalization with explicit timezone and DST safety.

MT5's returned epoch is retained as source evidence. For brokers that encode
server wall time in the epoch fields, reinterpret the UTC-shaped components in
the configured IANA broker timezone before converting to canonical UTC.
"""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

DEFAULT_BROKER_TIMEZONE = "Europe/Athens"


def broker_epoch_to_utc(
    epoch_seconds: int | float,
    timezone_name: str = DEFAULT_BROKER_TIMEZONE,
) -> datetime:
    """Interpret epoch's displayed components as broker wall time and return UTC.

    Ambiguous/nonexistent DST wall times fail closed; guessing a fold could
    shift historical bars by one hour and corrupt point-in-time ordering.
    """
    if not timezone_name.strip():
        raise ValueError("broker timezone must not be empty")
    try:
        zone = ZoneInfo(timezone_name)
        broker_wall = datetime.fromtimestamp(float(epoch_seconds), tz=UTC).replace(tzinfo=None)
    except (KeyError, OverflowError, OSError, TypeError, ValueError) as exc:
        raise ValueError("invalid broker epoch or IANA timezone") from exc

    candidate0 = broker_wall.replace(tzinfo=zone, fold=0)
    candidate1 = broker_wall.replace(tzinfo=zone, fold=1)
    roundtrip0 = candidate0.astimezone(UTC).astimezone(zone).replace(tzinfo=None)
    roundtrip1 = candidate1.astimezone(UTC).astimezone(zone).replace(tzinfo=None)
    valid0 = roundtrip0 == broker_wall
    valid1 = roundtrip1 == broker_wall
    if not valid0 and not valid1:
        raise ValueError("broker wall time falls in a nonexistent DST interval")
    if valid0 and valid1 and candidate0.utcoffset() != candidate1.utcoffset():
        raise ValueError("broker wall time is ambiguous during DST fallback")
    selected = candidate0 if valid0 else candidate1
    return selected.astimezone(UTC)


def utc_to_broker_time(
    value_utc: datetime, timezone_name: str = DEFAULT_BROKER_TIMEZONE
) -> datetime:
    """Render a UTC-aware instant in broker local time."""
    if value_utc.tzinfo is None or value_utc.utcoffset() != UTC.utcoffset(value_utc):
        raise ValueError("value_utc must be UTC-aware")
    return value_utc.astimezone(ZoneInfo(timezone_name))
