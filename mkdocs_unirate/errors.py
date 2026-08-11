"""Typed error hierarchy for the internal UniRate client.

Mirrors the canonical UniRate client error mapping so build failures surface
a precise, actionable message.
"""

from __future__ import annotations


class UnirateError(Exception):
    """Base class for every error raised by the internal UniRate client."""


class AuthenticationError(UnirateError):
    """Raised on HTTP 401 — missing or invalid API key."""


class InvalidCurrencyError(UnirateError):
    """Raised on HTTP 404 — currency not found or no data available."""


class InvalidDateError(UnirateError):
    """Raised on HTTP 400 — invalid request parameters."""


class RateLimitError(UnirateError):
    """Raised on HTTP 429 — rate limit exceeded."""


class APIError(UnirateError):
    """Raised on 403/503/other statuses. Carries the HTTP status code."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


__all__ = [
    "APIError",
    "AuthenticationError",
    "InvalidCurrencyError",
    "InvalidDateError",
    "RateLimitError",
    "UnirateError",
]
