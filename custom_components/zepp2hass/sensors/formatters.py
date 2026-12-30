"""Formatting functions for Zepp2Hass sensors.

This module provides:
- Value extraction from nested dictionaries
- Type-specific formatters (dates, temperatures, enums)
- Attribute extraction helpers
- Timestamp formatting utilities
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from functools import lru_cache
from math import isfinite
from typing import Any, Callable, Protocol, TypeVar

try:
    from homeassistant.util import dt as dt_util
except ImportError:
    class DummyDtUtil:
        @staticmethod
        def now():
            return datetime.now().astimezone()
        @staticmethod
        def start_of_local_day(dt=None):
            if dt is None:
                dt = datetime.now().astimezone()
            return dt.replace(hour=0, minute=0, second=0, microsecond=0)
        @staticmethod
        def utc_from_timestamp(ts):
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        @staticmethod
        def as_local(dt):
            return dt.astimezone()
    dt_util = DummyDtUtil()

from .mappings import GENDER_MAP, SPORT_TYPE_MAP

# Type definitions
T = TypeVar("T")


class Formatter(Protocol):
    """Protocol for formatter functions."""

    def __call__(self, value: Any) -> Any:
        """Transform a value."""
        ...


class AttributeTransform(Protocol):
    """Protocol for attribute transformation functions."""

    def __call__(self, value: Any) -> str:
        """Transform a value to string."""
        ...


# Type alias for attribute mapping
AttributeMapping = dict[str, str | tuple[str, Callable[[Any], Any]]]


# --- Path utilities ---


@lru_cache(maxsize=64)
def _split_path(path: str) -> tuple[str, ...]:
    """Split a dot-separated path into keys (cached for performance)."""
    return tuple(path.split("."))


def get_nested_value(data: dict[str, Any], path: str) -> tuple[Any, bool]:
    """Extract nested value from dictionary using dot-separated path.

    Args:
        data: Source dictionary
        path: Dot-separated path (e.g., "workout.status.trainingLoad")

    Returns:
        Tuple of (value, found) where found indicates if path exists
    """
    keys = _split_path(path)
    value: Any = data
    for key in keys:
        if isinstance(value, dict) and key in value:
            value = value[key]
        else:
            return (None, False)
    return (value, True)


# --- Number parsing ---


def to_number(value: Any) -> int | float | None:
    """Return a payload value as a finite number, or None if it is not one.

    Numeric strings are converted. Booleans, placeholders such as "--" and
    non-finite floats are rejected.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    if isinstance(value, str):
        try:
            value = int(value)
        except ValueError:
            try:
                value = float(value)
            except ValueError:
                return None
    try:
        return value if isfinite(value) else None
    except OverflowError:  # int too large to be a float
        return None


# --- Timestamp utilities ---


def format_timestamp(timestamp_ms: int | float) -> datetime:
    """Convert millisecond timestamp to datetime in HA local timezone.

    Args:
        timestamp_ms: Unix timestamp in seconds or milliseconds

    Returns:
        Local datetime object

    Raises:
        ValueError: If timestamp cannot be converted
    """
    try:
        ts = timestamp_ms / 1000 if timestamp_ms > 1e12 else timestamp_ms
        utc_dt = dt_util.utc_from_timestamp(ts)
        return dt_util.as_local(utc_dt)
    except (OSError, OverflowError, ValueError) as exc:
        raise ValueError(f"Invalid timestamp: {timestamp_ms}") from exc


def format_timestamp_iso(timestamp_ms: int | float | None) -> str | None:
    """Format timestamp as ISO string.

    Args:
        timestamp_ms: Unix timestamp (auto-detects ms vs seconds)

    Returns:
        ISO formatted string or None if invalid
    """
    timestamp_ms = to_number(timestamp_ms)
    if timestamp_ms is None:
        return None
    try:
        return format_timestamp(timestamp_ms).isoformat()
    except ValueError:
        return None


def format_timestamp_parts(timestamp: int | float | None) -> dict[str, str]:
    """Extract date and time parts from timestamp.

    Args:
        timestamp: Unix timestamp (seconds or milliseconds)

    Returns:
        Dict with 'iso', 'date', and 'time' keys (empty if invalid)
    """
    timestamp = to_number(timestamp)
    if timestamp is None:
        return {}

    try:
        dt = format_timestamp(timestamp)
        return {
            "iso": dt.isoformat(),
            "date": dt.strftime("%Y-%m-%d"),
            "time": dt.strftime("%H:%M"),
        }
    except ValueError:
        return {}


# --- Individual formatters ---


def format_gender(value: Any) -> str | Any:
    """Format gender value from integer code to human-readable string."""
    if isinstance(value, int):
        return GENDER_MAP.get(value, f"Unknown ({value})")
    return value


def format_sport_type(value: Any) -> str | Any:
    """Format sport type from integer code to human-readable string.

    Handles Zepp's sport type encoding where first digit may be category.
    """
    if isinstance(value, int):
        # Remove first digit if more than one digit (category prefix)
        value_str = str(value)
        if len(value_str) > 1:
            value = int(value_str[1:])

    if isinstance(value, int):
        return SPORT_TYPE_MAP.get(value, f"Unknown ({value})")
    return value


def format_bool(value: Any) -> str | Any:
    """Format boolean value as On/Off string."""
    if isinstance(value, bool):
        return "On" if value else "Off"
    return value


def format_float(value: Any) -> float | Any:
    """Format float value to 2 decimal places."""
    if isinstance(value, float):
        return round(value, 2)
    return value


def format_birth_date(value: Any) -> str | Any:
    """Format birth date from dict to DD/MM/YYYY format.

    Expects dict with year, month, day keys.
    """
    if not isinstance(value, dict):
        return value

    year = to_number(value.get("year"))
    month = to_number(value.get("month"))
    day = to_number(value.get("day"))

    if year and month and day:
        return f"{int(day):02d}/{int(month):02d}/{int(year)}"
    return value


def format_body_temp(value: Any) -> float | None:
    """Format body temperature value.

    Converts from device units (value * 100) to Celsius if needed.
    """
    number = to_number(value)
    if number is None:
        return None
    if number > 100:
        return round(number / 100, 2)
    return round(float(number), 2)


def format_sleep_time(value: Any, before: datetime | None = None) -> datetime | None:
    """Convert a sleep time to a timezone-aware local datetime.

    The watch reports a clock time as minutes since midnight, without a date.
    It is resolved to its latest occurrence that is not after `before`. Times
    that belong together (sleep start and end, stage start and stop) must be
    resolved against each other this way, not each against the current time.

    Args:
        value: Minutes since midnight, or a full Unix timestamp
        before: Latest allowed result, defaults to 30 minutes from now to
            tolerate clock differences between the watch and Home Assistant

    Returns:
        Local datetime, or None if the value is not a valid time
    """
    number = to_number(value)
    if number is None:
        return None

    # Handle full Unix timestamps (in seconds or milliseconds)
    if number > 10000:
        try:
            return format_timestamp(number)
        except ValueError:
            return None

    if before is None:
        before = dt_util.now() + timedelta(minutes=30)

    # Some values count past midnight (e.g. 1880 for 07:20 the next day)
    minutes = int(number) % 1440
    candidate = dt_util.start_of_local_day(before) + timedelta(minutes=minutes)
    if candidate > before:
        candidate -= timedelta(days=1)
    return candidate


def format_yes_no(value: Any) -> str:
    """Format boolean as Yes/No string."""
    return "Yes" if value else "No"


def format_duration_minutes(duration_ms: int | None) -> int | None:
    """Convert milliseconds to minutes.

    Args:
        duration_ms: Duration in milliseconds

    Returns:
        Duration in minutes or None if input is not a number
    """
    duration_ms = to_number(duration_ms)
    if duration_ms is None:
        return None
    return int(duration_ms // 60000)


def format_workout_state(value: Any) -> str:
    """Format workout state from parsed workout session data.
    
    Expects a dict which might contain 'state_error'.
    Returns 'Active' if no error/state found, or the state value (capitalized).
    """
    # If it's a dict, check for explicit error state
    if isinstance(value, dict):
        state = value.get("state_error")
        if state:
            return str(state).capitalize()
    
    # If we have any truthy value (scalar or dict without error), assume Active
    if value:
        return "Active"
        
    return "Unknown"


def format_session_metric(value: Any) -> Any:
    """Format a workout session metric.
    
    Expects a dict from the 'parsed' node.
    - If 'state_error' is present, returns None (Unavailable).
    - If 'value' key exists, returns it.
    - If empty or invalid, returns None.
    """
    if not isinstance(value, dict):
        return value
        
    if "state_error" in value:
        # User requested to "always all the sensor in state using data"
        # If stopped/paused, the metric is likely not applicable or 0.
        # Returning None makes it 'Unknown' or 'Unavailable' in HA.
        # For a dashboard, 0 might be preferable for rates, but misleading for totals.
        # We'll return None and let HA handle it (or user can template it).
        return None
        
    # Keys to ignore when searching for the value
    ignored_keys = {"name"}
    
    # Try to find the value key
    target_value = None
    
    if "value" in value:
        target_value = value["value"]
    else:
        # Find first key that is not in ignored_keys
        for k, v in value.items():
            if k not in ignored_keys:
                target_value = v
                break

    if target_value is None:
        return None
        
    # Handle placeholder strings
    if target_value == "--":
        return None
        
    # Handle duration strings "MM:SS" or "HH:MM:SS"
    # This is needed because the device sends formatted strings but we probably want seconds
    if isinstance(target_value, str) and ":" in target_value:
        try:
            parts = target_value.split(":")
            if len(parts) == 2: # MM:SS
                return int(parts[0]) * 60 + int(parts[1])
            elif len(parts) == 3: # HH:MM:SS
                return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
        except (ValueError, IndexError):
            pass # Fall back to returning string if parsing fails
            
    # Try numeric conversion (preserves float/int types, converts strings if possible)
    # This helps with values like "0.00" being returned as float 0.0
    try:
        return float(target_value)
    except (ValueError, TypeError, OverflowError):
        pass

    return target_value


# --- Formatter registry ---

# Formatter function mapping for dynamic lookup by name
FORMATTER_MAP: dict[str, Formatter] = {
    "format_gender": format_gender,
    "format_sport_type": format_sport_type,
    "format_bool": format_bool,
    "format_body_temp": format_body_temp,
    "format_float": format_float,
    "format_birth_date": format_birth_date,
    "format_sleep_time": format_sleep_time,
    "format_workout_state": format_workout_state,
    "format_session_metric": format_session_metric,
}

# Formatters that handle their own rounding (don't apply default float rounding)
_SKIP_ROUND_FORMATTERS: frozenset[str] = frozenset({"format_body_temp"})


def format_sensor_value(
    value: Any,
    formatter_name: str | None = None,
    round_floats: bool = True,
) -> Any:
    """Format sensor value with optional formatter and float rounding.

    This is the unified formatting function used by all sensors.

    Args:
        value: The value to format
        formatter_name: Name of the formatter function to apply
        round_floats: Whether to round float values to 2 decimal places

    Returns:
        The formatted value, or None if input is None
    """
    if value is None:
        return None

    # Apply named formatter if specified
    if formatter_name:
        formatter_func = FORMATTER_MAP.get(formatter_name)
        if formatter_func:
            value = formatter_func(value)

    # Round floats unless formatter already handled it
    should_round = (
        round_floats
        and isinstance(value, float)
        and formatter_name not in _SKIP_ROUND_FORMATTERS
    )
    if should_round:
        value = round(value, 2)

    return value


# --- Attribute extraction helpers ---


def extract_attributes(
    data: dict[str, Any],
    mapping: AttributeMapping,
) -> dict[str, Any]:
    """Extract attributes from data using a declarative mapping.

    Args:
        data: Source data dictionary
        mapping: Dict mapping source_key -> target_key or (target_key, transform_func)

    Returns:
        Dictionary of extracted attributes

    Example:
        mapping = {
            "width": "width",                           # Simple copy
            "screenShape": "screen_shape",              # Rename
            "hasNFC": ("has_nfc", format_yes_no),       # Rename + transform
        }
    """
    attributes: dict[str, Any] = {}

    for source_key, target in mapping.items():
        if source_key not in data:
            continue

        value = data[source_key]
        if isinstance(target, tuple):
            attr_name, transform = target
            attributes[attr_name] = transform(value)
        else:
            attributes[target] = value

    return attributes
