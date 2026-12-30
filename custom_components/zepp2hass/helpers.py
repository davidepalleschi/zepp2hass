"""Helpers for the Zepp2Hass webhook."""
from __future__ import annotations

from collections import deque
from math import ceil
from time import monotonic

from yarl import URL


def normalize_base_url(value: str) -> str | None:
    """Return a base URL without surrounding spaces and trailing slashes.

    Args:
        value: Base URL as entered by the user

    Returns:
        The cleaned URL, or None if it is not an absolute http(s) URL to which
        the webhook path can be appended
    """
    value = value.strip().rstrip("/")
    if any(char.isspace() for char in value) or "?" in value or "#" in value:
        return None
    try:
        url = URL(value)
        valid = url.scheme in ("http", "https") and bool(url.host) and url.port != 0
    except ValueError:
        return None
    return value if valid else None


class RateLimiter:
    """Sliding window rate limiter."""

    def __init__(self, max_requests: int, window: float) -> None:
        """Initialize the limiter.

        Args:
            max_requests: Requests allowed within the window
            window: Window length in seconds
        """
        self._max_requests = max_requests
        self._window = window
        self._accepted: deque[float] = deque()

    def check(self) -> int:
        """Register a request.

        Rejected requests do not count, so a sender that keeps retrying is
        still served at the allowed rate.

        Returns:
            0 if the request is allowed, otherwise the seconds to wait
        """
        now = monotonic()
        while self._accepted and now - self._accepted[0] >= self._window:
            self._accepted.popleft()
        if len(self._accepted) >= self._max_requests:
            return max(1, ceil(self._accepted[0] + self._window - now))
        self._accepted.append(now)
        return 0
