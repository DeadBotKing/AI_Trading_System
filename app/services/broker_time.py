"""MetaTrader 5 UTC epoch normalization and broker-local display helpers.

The official MT5 Python integration returns bar and tick epoch values in UTC.
Broker timezone is presentation/session metadata only; it must never be applied
as an offset to an already-UTC epoch.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

DEFAULT_BROKER_TIMEZONE = "Europe/Athens"


def broker_epoch_to_utc(
    epoch_seconds: int | float,
    timezone_name: str = DEFAULT_BROKER_TIMEZONE,
) -> datetime:
    """Convert an MT5 Unix epoch directly to UTC; validate configured broker zone.

    MT5's Python API documents returned bar/tick timestamps as UTC. The zone
    argument is retained for configuration validation and call-site compatibility;
    it is not an offset to add/subtract from the epoch.
    """
    if not timezone_name.strip():
        raise ValueError("broker timezone must not be empty")
    try:
        ZoneInfo(timezone_name)
        epoch = float(epoch_seconds)
        if not math.isfinite(epoch):
            raise ValueError("epoch must be finite")
        return datetime.fromtimestamp(epoch, tz=UTC)
    except (KeyError, OverflowError, OSError, TypeError, ValueError) as exc:
        raise ValueError("invalid MT5 epoch or IANA broker timezone") from exc


def utc_to_broker_time(
    value_utc: datetime, timezone_name: str = DEFAULT_BROKER_TIMEZONE
) -> datetime:
    """Render a UTC-aware instant in broker local time for display/provenance."""
    if value_utc.tzinfo is None or value_utc.utcoffset() != UTC.utcoffset(value_utc):
        raise ValueError("value_utc must be UTC-aware")
    try:
        return value_utc.astimezone(ZoneInfo(timezone_name))
    except (KeyError, ValueError) as exc:
        raise ValueError("invalid IANA broker timezone") from exc
