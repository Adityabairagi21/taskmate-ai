"""Helpers shared by the tools: errors, time, date parsing and safe HTTP."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from config import cfg

USER_AGENT = "TaskMateAI/1.0 (personal assistant; local app)"


class ToolError(Exception):
    """An expected failure that is reported to the LLM and the user as-is."""


def tz() -> ZoneInfo:
    return ZoneInfo(cfg().TIMEZONE)


def now_local() -> datetime:
    """Current time in the app timezone, naive (that is how the database stores it)."""
    return datetime.now(tz()).replace(tzinfo=None, microsecond=0)


_RELATIVE = {"today": 0, "tomorrow": 1, "yesterday": -1}


def parse_date(value: str, field: str = "date") -> date:
    """Accepts YYYY-MM-DD or today/tomorrow/yesterday."""
    text = (value or "").strip().lower()
    if text in _RELATIVE:
        return now_local().date() + timedelta(days=_RELATIVE[text])
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ToolError(f"'{value}' is not a valid {field}. Use the format YYYY-MM-DD.")


def parse_datetime(value: str, field: str = "date and time") -> datetime:
    """Accepts 'YYYY-MM-DD HH:MM' (24h, seconds optional), the ISO 'T' form,
    or 'today HH:MM' / 'tomorrow HH:MM'."""
    text = re.sub(r"\s+", " ", (value or "").strip().replace("T", " "))
    match = re.fullmatch(r"(today|tomorrow|yesterday) (\d{1,2}:\d{2})", text.lower())
    if match:
        day = parse_date(match.group(1))
        text = f"{day.isoformat()} {match.group(2)}"
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise ToolError(f"'{value}' is not a valid {field}. Use the format YYYY-MM-DD HH:MM (24-hour).")


def _request(method: str, url: str, **kwargs):
    headers = {"User-Agent": USER_AGENT, **kwargs.pop("headers", {})}
    try:
        resp = requests.request(method, url, headers=headers, timeout=cfg().HTTP_TIMEOUT, **kwargs)
    except requests.Timeout as exc:
        raise ToolError("The external service did not respond in time. Please try again.") from exc
    except requests.RequestException as exc:
        raise ToolError("Could not reach the external service (network error).") from exc
    if resp.status_code == 429:
        raise ToolError("The external service is rate-limiting requests. Try again in a minute.")
    if resp.status_code >= 400:
        raise ToolError(f"The external service returned an error (HTTP {resp.status_code}).")
    try:
        return resp.json()
    except ValueError as exc:
        raise ToolError("The external service sent a response that could not be read.") from exc


def http_get_json(url: str, params: dict | None = None, headers: dict | None = None):
    return _request("GET", url, params=params, headers=headers or {})


def http_post_json(url: str, payload: dict, headers: dict | None = None):
    return _request("POST", url, json=payload, headers=headers or {})
