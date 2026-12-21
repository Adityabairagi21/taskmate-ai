"""Currency conversion with live rates from ExchangeRate-API (open.er-api.com, no key needed)."""
from __future__ import annotations

import re
import time

from ai.tool_registry import Tool
from config import cfg
from tools.common import ToolError, http_get_json

CACHE_SECONDS = 3600
_cache: dict[str, tuple[float, dict]] = {}

# Common names the model or the user might pass instead of ISO codes.
ALIASES = {
    "RUPEE": "INR", "RUPEES": "INR", "RS": "INR", "₹": "INR",
    "DOLLAR": "USD", "DOLLARS": "USD", "$": "USD",
    "EURO": "EUR", "EUROS": "EUR", "€": "EUR",
    "POUND": "GBP", "POUNDS": "GBP", "£": "GBP",
    "YEN": "JPY", "¥": "JPY", "DIRHAM": "AED", "DIRHAMS": "AED",
}


def normalise_code(code: str) -> str:
    text = code.strip().upper()
    text = ALIASES.get(text, text)
    if not re.fullmatch(r"[A-Z]{3}", text):
        raise ToolError(f"'{code}' is not a currency code. Use 3-letter ISO codes like INR, USD, EUR, GBP.")
    return text


def clear_cache():
    _cache.clear()


def fetch_rates(base: str) -> dict:
    hit = _cache.get(base)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    data = http_get_json(f"{cfg().EXCHANGE_API_URL}/{base}")
    if data.get("result") != "success" or not isinstance(data.get("rates"), dict):
        if data.get("error-type") == "unsupported-code":
            raise ToolError(f"'{base}' is not a supported currency.")
        raise ToolError("The exchange-rate service did not return rates.")
    _cache[base] = (time.time(), data)
    return data


def convert_currency(amount: float, from_currency: str, to_currency: str) -> dict:
    if amount <= 0:
        raise ToolError("Amount must be greater than zero.")
    src, dst = normalise_code(from_currency), normalise_code(to_currency)
    data = fetch_rates(src)
    rate = data["rates"].get(dst)
    if rate is None:
        raise ToolError(f"'{dst}' is not a supported currency.")
    return {
        "amount": amount,
        "from": src,
        "to": dst,
        "rate": rate,
        "inverse_rate": round(1 / rate, 6) if rate else None,
        "converted": round(amount * rate, 2),
        "rates_updated": data.get("time_last_update_utc"),
        "source": "ExchangeRate-API (open.er-api.com)",
    }


TOOLS = [
    Tool(
        name="convert_currency",
        func=convert_currency,
        category="currency",
        label="Currency",
        activity="Fetching live exchange rates",
        description=(
            "Convert an amount between currencies using live exchange rates (INR, USD, EUR, GBP, JPY, AED and "
            "about 160 others). Also use it to get a single rate (amount 1)."
        ),
        parameters={
            "properties": {
                "amount": {"type": "number", "minimum": 0, "maximum": 1e12},
                "from_currency": {"type": "string", "maxLength": 10, "description": "ISO code, e.g. USD"},
                "to_currency": {"type": "string", "maxLength": 10, "description": "ISO code, e.g. INR"},
            },
            "required": ["amount", "from_currency", "to_currency"],
        },
    )
]
