"""
Windows Drive Space Manager - Datetime Utilities
Provides standardized timezone-aware UTC datetime helpers and robust timestamp conversion.
Eliminates Python 3.12+ datetime.utcnow() deprecation warnings and prevents type errors.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional, Union


def utc_now() -> datetime:
    """Returns current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def utc_now_naive() -> datetime:
    """
    Returns current naive UTC datetime for seamless SQLAlchemy DateTime column compatibility.
    Avoids timezone-awareness mismatch issues in SQLite while adhering to Python 3.12+ standards.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


def utc_now_iso() -> str:
    """Returns current UTC timestamp formatted as ISO string 'YYYY-MM-DD HH:MM:SS'."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def to_timestamp_float(val: Optional[Union[float, int, datetime, str]]) -> Optional[float]:
    """
    Safely converts a timestamp representation (float, int, datetime, or ISO string)
    into a Unix timestamp float (seconds since epoch).
    Returns None if conversion is not possible.
    """
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, datetime):
        if val.tzinfo is None:
            # Assume UTC if naive
            return val.replace(tzinfo=timezone.utc).timestamp()
        return val.timestamp()
    if isinstance(val, str):
        val_str = val.strip()
        if not val_str:
            return None
        # Try ISO format
        try:
            dt = datetime.fromisoformat(val_str)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except ValueError:
            pass
        # Try standard space-separated format
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(val_str, fmt)
                return dt.replace(tzinfo=timezone.utc).timestamp()
            except ValueError:
                pass
    return None


def format_bytes(num_bytes: int | float | None) -> str:
    """Formats raw bytes into clean human-readable representation."""
    if num_bytes is None:
        return "0 B"
    num = float(num_bytes)
    for unit in ["B", "KB", "MB", "GB", "TB", "PB"]:
        if abs(num) < 1024.0:
            if unit == "B":
                return f"{int(num)} B"
            return f"{num:3.1f} {unit}"
        num /= 1024.0
    return f"{num:.1f} EB"


def to_naive_datetime(val: Optional[Union[float, int, datetime, str]]) -> Optional[datetime]:
    """
    Safely converts a timestamp representation to a naive UTC datetime object.
    """
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.replace(tzinfo=None)
    ts = to_timestamp_float(val)
    if ts is not None:
        return datetime.fromtimestamp(ts, tz=timezone.utc).replace(tzinfo=None)
    return None

