"""HTTP-layer tests for the internal UniRate client + full error mapping."""

from __future__ import annotations

import pytest
import responses

from mkdocs_unirate.client import UniRateClient
from mkdocs_unirate.errors import (
    APIError,
    AuthenticationError,
    InvalidCurrencyError,
    InvalidDateError,
    RateLimitError,
    UnirateError,
)

UNIRATE_BASE = "https://api.unirateapi.com"


def _client() -> UniRateClient:
    return UniRateClient(api_key="test-key")


def test_requires_api_key() -> None:
    with pytest.raises(ValueError):
        UniRateClient(api_key="")


@responses.activate
def test_get_rate_single_pair() -> None:
    responses.add(
        responses.GET,
        f"{UNIRATE_BASE}/api/rates",
        json={"rate": "0.9214"},
        status=200,
    )
    assert _client().get_rate("USD", "EUR") == 0.9214


@responses.activate
def test_get_rate_all() -> None:
    responses.add(
        responses.GET,
        f"{UNIRATE_BASE}/api/rates",
        json={"rates": {"EUR": "0.92", "GBP": "0.79"}},
        status=200,
    )
    result = _client().get_rate("USD")
    assert result == {"EUR": 0.92, "GBP": 0.79}


@responses.activate
def test_get_rate_uppercases_and_sends_key() -> None:
    responses.add(
        responses.GET,
        f"{UNIRATE_BASE}/api/rates",
        json={"rate": "0.92"},
        status=200,
    )
    _client().get_rate("usd", "eur")
    q = responses.calls[0].request.url or ""
    assert "from=USD" in q and "to=EUR" in q and "api_key=test-key" in q


@responses.activate
def test_get_rate_sends_accept_header() -> None:
    responses.add(
        responses.GET,
        f"{UNIRATE_BASE}/api/rates",
        json={"rate": "0.92"},
        status=200,
    )
    _client().get_rate("USD", "EUR")
    assert responses.calls[0].request.headers["Accept"] == "application/json"


@responses.activate
def test_convert() -> None:
    responses.add(
        responses.GET,
        f"{UNIRATE_BASE}/api/convert",
        json={"result": "92.50"},
        status=200,
    )
    assert _client().convert("EUR", 100.0, "USD") == 92.5


@responses.activate
def test_get_supported_currencies() -> None:
    responses.add(
        responses.GET,
        f"{UNIRATE_BASE}/api/currencies",
        json={"currencies": ["USD", "EUR", "GBP"]},
        status=200,
    )
    assert _client().get_supported_currencies() == ["USD", "EUR", "GBP"]


@pytest.mark.parametrize(
    ("status", "exc"),
    [
        (400, InvalidDateError),
        (401, AuthenticationError),
        (403, APIError),
        (404, InvalidCurrencyError),
        (429, RateLimitError),
        (503, APIError),
        (500, APIError),
    ],
)
@responses.activate
def test_error_mapping(status: int, exc: type[Exception]) -> None:
    responses.add(
        responses.GET,
        f"{UNIRATE_BASE}/api/rates",
        json={"error": "boom"},
        status=status,
    )
    with pytest.raises(exc):
        _client().get_rate("USD", "EUR")


@responses.activate
def test_api_error_carries_status_code() -> None:
    responses.add(
        responses.GET,
        f"{UNIRATE_BASE}/api/rates",
        json={"error": "pro"},
        status=403,
    )
    with pytest.raises(APIError) as ei:
        _client().get_rate("USD", "EUR")
    assert ei.value.status_code == 403


@responses.activate
def test_network_error_wrapped() -> None:
    responses.add(
        responses.GET,
        f"{UNIRATE_BASE}/api/rates",
        body=responses.ConnectionError("down"),
    )
    with pytest.raises(UnirateError):
        _client().get_rate("USD", "EUR")


@responses.activate
def test_non_json_response_wrapped() -> None:
    responses.add(
        responses.GET,
        f"{UNIRATE_BASE}/api/currencies",
        body="<html>404</html>",
        status=200,
        content_type="text/html",
    )
    with pytest.raises(UnirateError):
        _client().get_supported_currencies()
