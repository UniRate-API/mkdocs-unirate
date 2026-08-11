"""Shared fixtures. UniRate is mocked at the HTTP layer via ``responses``."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
import responses

UNIRATE_BASE = "https://api.unirateapi.com"


@pytest.fixture
def mocked_responses() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


def register_rate(mock: responses.RequestsMock, rate: float = 0.92) -> None:
    mock.add(
        responses.GET,
        f"{UNIRATE_BASE}/api/rates",
        json={"rate": str(rate)},
        status=200,
    )


def register_currencies(
    mock: responses.RequestsMock, codes: list[str] | None = None
) -> None:
    mock.add(
        responses.GET,
        f"{UNIRATE_BASE}/api/currencies",
        json={"currencies": codes or ["USD", "EUR", "GBP"]},
        status=200,
    )
