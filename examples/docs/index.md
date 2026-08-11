# Live exchange rates

These values are fetched from the [UniRate API](https://unirateapi.com) when
`mkdocs build` runs and baked straight into the HTML.

## Inline Markdown placeholders

- 1 USD = **{{ unirate_rate:USD:EUR }}** EUR
- 1 USD = **{{ unirate_rate:USD:GBP }}** GBP
- 100 USD converts to **{{ unirate_convert:USD:JPY:100 }}** JPY

Placeholders are case-insensitive: `{{ unirate_rate:usd:eur }}` works too.

## Jinja template global

When a page is processed through Jinja (e.g. via `mkdocs-macros-plugin` or a
custom theme), the `unirate` global is available:

```jinja
Base currency: {{ unirate.base_currency }}
USD to EUR:    {{ unirate.rate("USD", "EUR") }}
Convert 250:   {{ unirate.convert(250, "USD", "EUR") }}
Supported:     {{ unirate.currencies | length }} currencies
```
