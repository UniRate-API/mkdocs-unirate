"""Tests for UniRatePlugin: config_scheme, markdown substitution, Jinja global,
strict/non-strict behavior."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import jinja2
import pytest
import responses

from mkdocs_unirate.errors import UnirateError
from mkdocs_unirate.plugin import UniRatePlugin

UNIRATE_BASE = "https://api.unirateapi.com"


def _make_plugin(**overrides: Any) -> UniRatePlugin:
    """Build a plugin with a validated config (config_scheme applied)."""
    plugin = UniRatePlugin()
    cfg: dict[str, Any] = {"api_key": "test-key"}
    cfg.update(overrides)
    errors, _warnings = plugin.load_config(cfg)
    assert errors == [], errors
    return plugin


def _add_rate(rate: float = 0.92) -> None:
    responses.add(
        responses.GET, f"{UNIRATE_BASE}/api/rates", json={"rate": str(rate)}, status=200
    )


def _add_currencies(codes: list[str] | None = None) -> None:
    responses.add(
        responses.GET,
        f"{UNIRATE_BASE}/api/currencies",
        json={"currencies": codes or ["USD", "EUR", "GBP"]},
        status=200,
    )


# ---------------------------------------------------------------------------
# config_scheme
# ---------------------------------------------------------------------------


def test_config_defaults() -> None:
    plugin = _make_plugin()
    assert plugin.config["base_currency"] == "USD"
    assert plugin.config["enable_markdown"] is True
    assert plugin.config["enable_jinja"] is True
    assert plugin.config["strict"] is False
    assert plugin.config["decimals"] == 4
    assert plugin.config["currencies"] == []


def test_config_rejects_wrong_type() -> None:
    plugin = UniRatePlugin()
    errors, _ = plugin.load_config({"decimals": "not-an-int"})
    assert errors  # config_scheme validation caught it


def test_config_accepts_currency_list() -> None:
    plugin = _make_plugin(currencies=["EUR", "GBP", "JPY"])
    assert plugin.config["currencies"] == ["EUR", "GBP", "JPY"]


# ---------------------------------------------------------------------------
# on_config
# ---------------------------------------------------------------------------


@responses.activate
def test_on_config_prefetches_currencies() -> None:
    _add_currencies(["USD", "EUR", "GBP", "JPY"])
    plugin = _make_plugin()
    plugin.on_config(MagicMock())
    assert plugin._currencies == ["USD", "EUR", "GBP", "JPY"]


def test_on_config_missing_key_strict_raises(monkeypatch: Any) -> None:
    monkeypatch.delenv("UNIRATE_API_KEY", raising=False)
    plugin = UniRatePlugin()
    plugin.load_config({"api_key": "", "strict": True})
    with pytest.raises(UnirateError):
        plugin.on_config(MagicMock())


def test_on_config_missing_key_nonstrict_warns(monkeypatch: Any) -> None:
    monkeypatch.delenv("UNIRATE_API_KEY", raising=False)
    plugin = UniRatePlugin()
    plugin.load_config({"api_key": "", "strict": False})
    # Should not raise.
    plugin.on_config(MagicMock())


def test_api_key_from_env(monkeypatch: Any) -> None:
    monkeypatch.setenv("UNIRATE_API_KEY", "env-key")
    plugin = UniRatePlugin()
    plugin.load_config({})
    assert plugin._resolve_api_key() == "env-key"


# ---------------------------------------------------------------------------
# on_page_markdown — substitution
# ---------------------------------------------------------------------------


@responses.activate
def test_markdown_rate_substitution() -> None:
    _add_rate(0.9214)
    plugin = _make_plugin()
    md = "1 USD = {{ unirate_rate:USD:EUR }} EUR"
    out = plugin.on_page_markdown(
        md, page=MagicMock(), config=MagicMock(), files=MagicMock()
    )
    assert out == "1 USD = 0.9214 EUR"


@responses.activate
def test_markdown_convert_substitution() -> None:
    _add_rate(0.92)
    plugin = _make_plugin()
    md = "100 USD is {{ unirate_convert:USD:EUR:100 }} EUR"
    out = plugin.on_page_markdown(
        md, page=MagicMock(), config=MagicMock(), files=MagicMock()
    )
    assert out == "100 USD is 92.0000 EUR"


@responses.activate
def test_markdown_lowercase_codes_and_decimals() -> None:
    _add_rate(0.92)
    plugin = _make_plugin(decimals=2)
    md = "{{ unirate_rate:usd:eur }}"
    out = plugin.on_page_markdown(
        md, page=MagicMock(), config=MagicMock(), files=MagicMock()
    )
    assert out == "0.92"


@responses.activate
def test_markdown_multiple_placeholders_one_call() -> None:
    _add_rate(0.5)
    plugin = _make_plugin()
    md = "{{ unirate_rate:USD:EUR }} and {{ unirate_convert:USD:EUR:10 }}"
    out = plugin.on_page_markdown(
        md, page=MagicMock(), config=MagicMock(), files=MagicMock()
    )
    assert out == "0.5000 and 5.0000"
    # rate cached: only one HTTP call despite two placeholders
    assert len(responses.calls) == 1


def test_markdown_noop_without_placeholder() -> None:
    plugin = _make_plugin()
    md = "no placeholders here"
    out = plugin.on_page_markdown(
        md, page=MagicMock(), config=MagicMock(), files=MagicMock()
    )
    assert out == md


@responses.activate
def test_markdown_disabled() -> None:
    plugin = _make_plugin(enable_markdown=False)
    md = "{{ unirate_rate:USD:EUR }}"
    out = plugin.on_page_markdown(
        md, page=MagicMock(), config=MagicMock(), files=MagicMock()
    )
    assert out == md
    assert len(responses.calls) == 0


# ---------------------------------------------------------------------------
# strict vs non-strict on API failure
# ---------------------------------------------------------------------------


@responses.activate
def test_markdown_error_nonstrict_leaves_placeholder() -> None:
    responses.add(responses.GET, f"{UNIRATE_BASE}/api/rates", status=401)
    plugin = _make_plugin(strict=False)
    md = "{{ unirate_rate:USD:EUR }}"
    out = plugin.on_page_markdown(
        md, page=MagicMock(), config=MagicMock(), files=MagicMock()
    )
    assert out == "{{ unirate_rate:USD:EUR }}"


@responses.activate
def test_markdown_error_strict_raises() -> None:
    responses.add(responses.GET, f"{UNIRATE_BASE}/api/rates", status=401)
    plugin = _make_plugin(strict=True)
    md = "{{ unirate_rate:USD:EUR }}"
    with pytest.raises(UnirateError):
        plugin.on_page_markdown(
            md, page=MagicMock(), config=MagicMock(), files=MagicMock()
        )


# ---------------------------------------------------------------------------
# on_env — Jinja global
# ---------------------------------------------------------------------------


@responses.activate
def test_jinja_global_rate() -> None:
    _add_rate(0.92)
    plugin = _make_plugin()
    env = jinja2.Environment(autoescape=True)
    plugin.on_env(env, config=MagicMock(), files=MagicMock())
    tmpl = env.from_string("{{ unirate.rate('USD', 'EUR') }}")
    assert tmpl.render() == "0.92"


@responses.activate
def test_jinja_global_convert_and_currencies() -> None:
    _add_currencies(["USD", "EUR"])
    _add_rate(0.5)
    plugin = _make_plugin()
    plugin.on_config(MagicMock())  # populates currencies
    env = jinja2.Environment(autoescape=True)
    plugin.on_env(env, config=MagicMock(), files=MagicMock())
    assert env.from_string("{{ unirate.convert(10, 'USD', 'EUR') }}").render() == "5.0"
    assert env.from_string("{{ unirate.currencies|length }}").render() == "2"
    assert env.from_string("{{ unirate.base_currency }}").render() == "USD"


def test_jinja_disabled_no_global() -> None:
    plugin = _make_plugin(enable_jinja=False)
    env = jinja2.Environment(autoescape=True)
    plugin.on_env(env, config=MagicMock(), files=MagicMock())
    assert "unirate" not in env.globals
