"""Minimal internal UniRate API client used at MkDocs build time.

Only the free-tier endpoints the plugin needs are implemented: current rates,
conversion, and the supported-currency list. Historical/timeseries/limits are
Pro-gated (HTTP 403 on the free tier) and intentionally not exposed here.

The client is deliberately dependency-light (``requests`` only) and injects the
full canonical error mapping so a broken build fails with a clear reason.
"""

from __future__ import annotations

from typing import Any

import requests

from mkdocs_unirate.errors import (
    APIError,
    AuthenticationError,
    InvalidCurrencyError,
    InvalidDateError,
    RateLimitError,
    UnirateError,
)

__version__ = "0.1.0"

DEFAULT_BASE_URL = "https://api.unirateapi.com"
DEFAULT_TIMEOUT = 30


class UniRateClient:
    """Tiny synchronous UniRate client for build-time rate lookups."""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: int = DEFAULT_TIMEOUT,
        session: requests.Session | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("A UniRate API key is required.")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._session = session or requests.Session()

    # ------------------------------------------------------------------
    # HTTP plumbing
    # ------------------------------------------------------------------

    def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        query = {"api_key": self.api_key, **params}
        headers = {
            "Accept": "application/json",
            "User-Agent": f"unirate-mkdocs/{__version__}",
        }
        try:
            resp = self._session.get(
                f"{self.base_url}{path}",
                params=query,
                headers=headers,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:  # network / transport
            raise UnirateError(f"Request to UniRate failed: {exc}") from exc

        self._raise_for_status(resp)

        try:
            data = resp.json()
        except ValueError as exc:
            raise UnirateError("UniRate returned a non-JSON response.") from exc
        if not isinstance(data, dict):
            raise UnirateError("UniRate returned an unexpected response shape.")
        return data

    @staticmethod
    def _raise_for_status(resp: requests.Response) -> None:
        status = resp.status_code
        if status < 400:
            return
        if status == 400:
            raise InvalidDateError("Invalid request parameters")
        if status == 401:
            raise AuthenticationError("Missing or invalid API key")
        if status == 403:
            raise APIError("Endpoint requires a Pro subscription", status_code=403)
        if status == 404:
            raise InvalidCurrencyError("Currency not found or no data available")
        if status == 429:
            raise RateLimitError("Rate limit exceeded")
        if status == 503:
            raise APIError("Service unavailable", status_code=503)
        body = resp.text[:200] if resp.text else ""
        raise APIError(f"UniRate API error (HTTP {status}): {body}", status_code=status)

    # ------------------------------------------------------------------
    # Free-tier endpoints
    # ------------------------------------------------------------------

    def get_rate(
        self,
        from_currency: str = "USD",
        to_currency: str | None = None,
    ) -> float | dict[str, float]:
        """Current rate. Returns a float when *to_currency* is set, else a map."""
        params: dict[str, Any] = {"from": from_currency.upper()}
        if to_currency:
            params["to"] = to_currency.upper()
        data = self._get("/api/rates", params)
        if to_currency:
            return float(data["rate"])
        return {k: float(v) for k, v in data["rates"].items()}

    def convert(
        self,
        to_currency: str,
        amount: float = 1.0,
        from_currency: str = "USD",
    ) -> float:
        """Convert *amount* from *from_currency* into *to_currency*."""
        params = {
            "from": from_currency.upper(),
            "to": to_currency.upper(),
            "amount": amount,
        }
        data = self._get("/api/convert", params)
        return float(data["result"])

    def get_supported_currencies(self) -> list[str]:
        """Return every supported currency code."""
        data = self._get("/api/currencies", {})
        return list(data["currencies"])


__all__ = ["DEFAULT_BASE_URL", "DEFAULT_TIMEOUT", "UniRateClient"]
