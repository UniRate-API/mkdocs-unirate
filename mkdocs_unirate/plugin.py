"""MkDocs plugin that injects live UniRate exchange rates at build time.

The plugin resolves rates once during ``on_config`` and then:

1. Substitutes inline placeholders in every page's Markdown via
   ``on_page_markdown`` — e.g. ``{{ unirate_rate:USD:EUR }}`` and
   ``{{ unirate_convert:USD:EUR:100 }}``.
2. Exposes the same data to Jinja templates via ``on_env`` as the ``unirate``
   global (``{{ unirate.rate("USD", "EUR") }}``, ``{{ unirate.currencies }}``).

Configuration (``mkdocs.yml``)::

    plugins:
      - unirate:
          api_key: !ENV UNIRATE_API_KEY
          base_currency: USD
          currencies: [EUR, GBP, JPY]
          enable_markdown: true
          enable_jinja: true
          strict: false
          decimals: 4

When ``strict`` is true, any API or placeholder error aborts the build.
When false (default), the failure is logged as a warning and the original
placeholder text is left in place.
"""

from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING, Any

from mkdocs.config import config_options
from mkdocs.plugins import BasePlugin

from mkdocs_unirate.client import UniRateClient
from mkdocs_unirate.errors import UnirateError

if TYPE_CHECKING:  # pragma: no cover - typing only
    import jinja2
    from mkdocs.config.defaults import MkDocsConfig
    from mkdocs.structure.files import Files
    from mkdocs.structure.pages import Page

import logging

log = logging.getLogger("mkdocs.plugins.unirate")

# {{ unirate_rate:FROM:TO }}
_RATE_RE = re.compile(r"\{\{\s*unirate_rate:([A-Za-z]{2,5}):([A-Za-z]{2,5})\s*\}\}")
# {{ unirate_convert:FROM:TO:AMOUNT }}
_CONVERT_RE = re.compile(
    r"\{\{\s*unirate_convert:([A-Za-z]{2,5}):([A-Za-z]{2,5}):"
    r"([0-9]+(?:\.[0-9]+)?)\s*\}\}"
)


class UniRatePlugin(BasePlugin):
    """Substitute live UniRate currency data into MkDocs pages at build time."""

    config_scheme = (
        ("api_key", config_options.Type(str, default="")),
        ("base_url", config_options.Type(str, default="")),
        ("base_currency", config_options.Type(str, default="USD")),
        (
            "currencies",
            config_options.ListOfItems(config_options.Type(str), default=[]),
        ),
        ("enable_markdown", config_options.Type(bool, default=True)),
        ("enable_jinja", config_options.Type(bool, default=True)),
        ("strict", config_options.Type(bool, default=False)),
        ("decimals", config_options.Type(int, default=4)),
        ("timeout", config_options.Type(int, default=30)),
    )

    def __init__(self) -> None:
        self._client: UniRateClient | None = None
        # Cache of resolved pair -> rate, populated lazily during the build.
        self._rate_cache: dict[tuple[str, str], float] = {}
        self._currencies: list[str] = []

    # ------------------------------------------------------------------
    # Config / client setup
    # ------------------------------------------------------------------

    def _resolve_api_key(self) -> str:
        return self.config.get("api_key") or os.environ.get("UNIRATE_API_KEY", "")

    def _get_client(self) -> UniRateClient:
        if self._client is None:
            api_key = self._resolve_api_key()
            if not api_key:
                raise UnirateError(
                    "No UniRate API key configured. Set `api_key` under the "
                    "`unirate` plugin in mkdocs.yml or export UNIRATE_API_KEY."
                )
            kwargs: dict[str, Any] = {
                "api_key": api_key,
                "timeout": self.config["timeout"],
            }
            base_url = self.config.get("base_url")
            if base_url:
                kwargs["base_url"] = base_url
            self._client = UniRateClient(**kwargs)
        return self._client

    def _fail(self, msg: str) -> None:
        """Abort (strict) or warn (non-strict)."""
        if self.config["strict"]:
            raise UnirateError(msg)
        log.warning("mkdocs-unirate: %s", msg)

    def on_config(self, config: MkDocsConfig) -> MkDocsConfig:
        """Validate config and pre-fetch the currency list where possible."""
        if not self._resolve_api_key():
            self._fail(
                "No UniRate API key configured. Set `api_key` under the "
                "`unirate` plugin in mkdocs.yml or export UNIRATE_API_KEY."
            )
            return config
        if self.config.get("enable_jinja"):
            try:
                self._currencies = self._get_client().get_supported_currencies()
            except UnirateError as exc:
                self._fail(f"failed to fetch supported currencies: {exc}")
        return config

    # ------------------------------------------------------------------
    # Rate resolution helpers
    # ------------------------------------------------------------------

    def _rate(self, from_currency: str, to_currency: str) -> float:
        key = (from_currency.upper(), to_currency.upper())
        if key not in self._rate_cache:
            value = self._get_client().get_rate(
                from_currency=key[0], to_currency=key[1]
            )
            self._rate_cache[key] = float(value)  # type: ignore[arg-type]
        return self._rate_cache[key]

    def _format(self, value: float) -> str:
        return f"{value:.{self.config['decimals']}f}"

    # ------------------------------------------------------------------
    # Markdown substitution
    # ------------------------------------------------------------------

    def on_page_markdown(
        self,
        markdown: str,
        *,
        page: Page,
        config: MkDocsConfig,
        files: Files,
    ) -> str:
        """Replace ``{{ unirate_rate:... }}`` / ``{{ unirate_convert:... }}``."""
        if not self.config.get("enable_markdown"):
            return markdown
        if "unirate_" not in markdown:
            return markdown

        def _sub_rate(match: re.Match[str]) -> str:
            frm, to = match.group(1), match.group(2)
            try:
                return self._format(self._rate(frm, to))
            except UnirateError as exc:
                self._fail(f"{frm}->{to} rate lookup failed: {exc}")
                return match.group(0)

        def _sub_convert(match: re.Match[str]) -> str:
            frm, to, amount = match.group(1), match.group(2), match.group(3)
            try:
                rate = self._rate(frm, to)
                return self._format(rate * float(amount))
            except UnirateError as exc:
                self._fail(f"{frm}->{to} conversion failed: {exc}")
                return match.group(0)

        markdown = _CONVERT_RE.sub(_sub_convert, markdown)
        markdown = _RATE_RE.sub(_sub_rate, markdown)
        return markdown

    # ------------------------------------------------------------------
    # Jinja global
    # ------------------------------------------------------------------

    def on_env(
        self,
        env: jinja2.Environment,
        *,
        config: MkDocsConfig,
        files: Files,
    ) -> jinja2.Environment:
        """Expose a ``unirate`` global to theme/page templates."""
        if not self.config.get("enable_jinja"):
            return env
        env.globals["unirate"] = _JinjaHelper(self)
        return env


class _JinjaHelper:
    """Thin, template-friendly facade over the plugin's cached data."""

    def __init__(self, plugin: UniRatePlugin) -> None:
        self._plugin = plugin

    @property
    def base_currency(self) -> str:
        return str(self._plugin.config["base_currency"]).upper()

    @property
    def currencies(self) -> list[str]:
        return list(self._plugin._currencies)

    def rate(self, from_currency: str, to_currency: str) -> float:
        return self._plugin._rate(from_currency, to_currency)

    def convert(self, amount: float, from_currency: str, to_currency: str) -> float:
        return self._plugin._rate(from_currency, to_currency) * float(amount)


__all__ = ["UniRatePlugin"]
