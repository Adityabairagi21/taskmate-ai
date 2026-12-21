"""Shared fixtures: an app on an in-memory database, a scripted fake LLM and a fake HTTP layer."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai.llm_client import LLMError, LLMTurn, ToolCall  # noqa: E402
from app import create_app  # noqa: E402
from config import TestConfig  # noqa: E402
from database.db import get_session  # noqa: E402
from tools import currency  # noqa: E402


class FakeLLM:
    """Plays back scripted turns. Each item is an LLMTurn, an LLMError to raise, or a callable(messages)."""

    def __init__(self):
        self.script: list = []
        self.calls: list[dict] = []

    def chat(self, messages, tools):
        self.calls.append({"messages": [dict(m) for m in messages], "tools": tools})
        if not self.script:
            raise AssertionError("FakeLLM ran out of scripted turns")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        if callable(item):
            return item(messages)
        return item


def call(name: str, args: dict | str | None = None, call_id: str | None = None) -> ToolCall:
    raw = args if isinstance(args, str) else json.dumps(args or {})
    call.counter += 1
    return ToolCall(id=call_id or f"call_{call.counter}", name=name, arguments=raw)


call.counter = 0


def tools_turn(*calls) -> LLMTurn:
    return LLMTurn(content=None, tool_calls=list(calls))


def text_turn(text: str) -> LLMTurn:
    return LLMTurn(content=text)


@pytest.fixture
def fake_llm():
    return FakeLLM()


@pytest.fixture
def app(fake_llm):
    currency.clear_cache()
    application = create_app(TestConfig(), llm_factory=lambda model: fake_llm)
    with application.app_context():
        yield application
        get_session().rollback()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def agent(app, fake_llm):
    from ai.agent import Agent

    return Agent(fake_llm, app.extensions["tool_registry"], app.extensions["tool_executor"],
                 timezone="Asia/Kolkata", max_rounds=4, history_limit=40)


def run(events) -> list[dict]:
    return list(events)


def of_type(events, kind):
    return [e for e in events if e["type"] == kind]


# --- fake HTTP ----------------------------------------------------------------------

class FakeResponse:
    def __init__(self, status=200, payload=None, text=None):
        self.status_code = status
        self._payload = payload
        self._text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class FakeHTTP:
    """Routes requests by URL substring to a payload, a FakeResponse or an exception."""

    def __init__(self):
        self.routes: dict[str, object] = {}
        self.requests: list[dict] = []

    def __call__(self, method, url, **kwargs):
        self.requests.append({"method": method, "url": url, **kwargs})
        for fragment, result in self.routes.items():
            if fragment in url:
                if isinstance(result, Exception):
                    raise result
                if callable(result) and not isinstance(result, FakeResponse):
                    result = result(url, kwargs)
                return result if isinstance(result, FakeResponse) else FakeResponse(200, result)
        raise requests.ConnectionError(f"No fake route for {url}")


@pytest.fixture
def http(monkeypatch):
    fake = FakeHTTP()
    monkeypatch.setattr("tools.common.requests.request", fake)
    return fake


GEO_INDORE = {"results": [{"name": "Indore", "admin1": "Madhya Pradesh", "country": "India", "country_code": "IN",
                           "latitude": 22.72, "longitude": 75.83, "timezone": "Asia/Kolkata"}]}
FORECAST = {
    "current": {"time": "2026-12-21T13:00", "temperature_2m": 27.8, "relative_humidity_2m": 21,
                "apparent_temperature": 26.5, "weather_code": 3, "wind_speed_10m": 4.1, "precipitation": 0.0},
    "daily": {"time": ["2026-12-21", "2026-12-22"], "weather_code": [3, 61],
              "temperature_2m_max": [29.1, 27.0], "temperature_2m_min": [12.2, 13.0],
              "precipitation_probability_max": [0, 40]},
}
RATES_USD = {"result": "success", "base_code": "USD", "time_last_update_utc": "Mon, 21 Dec 2026 00:02:31 +0000",
             "rates": {"USD": 1, "INR": 92.5, "EUR": 0.85, "GBP": 0.74}}
