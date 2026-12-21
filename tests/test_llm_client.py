"""GroqClient: request shape, response parsing and error mapping (with a fake SDK object, no network)."""
from __future__ import annotations

from types import SimpleNamespace as NS

import groq
import httpx
import pytest

from ai.llm_client import GroqClient, LLMError, parse_response

REQ = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")


def response(content=None, tool_calls=None):
    return NS(choices=[NS(message=NS(content=content, tool_calls=tool_calls))])


class FakeSDK:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.kwargs = result, error, None
        self.chat = NS(completions=NS(create=self.create))

    def create(self, **kwargs):
        self.kwargs = kwargs
        if self.error:
            raise self.error
        return self.result


def client(sdk, key="k"):
    return GroqClient(key, "llama-3.3-70b-versatile", client=sdk)


def test_missing_key():
    with pytest.raises(LLMError) as exc:
        GroqClient("", "m").chat([{"role": "user", "content": "hi"}], [])
    assert exc.value.kind == "missing_key"


def test_sends_tools_and_parses_tool_calls():
    tc = NS(id="call_1", function=NS(name="get_weather", arguments='{"location":"Indore"}'))
    sdk = FakeSDK(response(None, [tc]))
    turn = client(sdk).chat([{"role": "user", "content": "weather"}], [{"type": "function", "function": {"name": "get_weather"}}])
    assert sdk.kwargs["tool_choice"] == "auto" and sdk.kwargs["model"] == "llama-3.3-70b-versatile"
    assert turn.tool_calls[0].name == "get_weather" and turn.tool_calls[0].arguments == '{"location":"Indore"}'


def test_no_tools_means_no_tool_params():
    sdk = FakeSDK(response("hello"))
    assert client(sdk).chat([], []).content == "hello"
    assert "tools" not in sdk.kwargs and "tool_choice" not in sdk.kwargs


@pytest.mark.parametrize("bad", [NS(choices=[]), NS(choices=[NS(message=None)]), response(""), response("   "),
                                 response(None, [NS(id=None, function=NS(name="x", arguments="{}"))])])
def test_invalid_responses(bad):
    with pytest.raises(LLMError):
        parse_response(bad)


def _status(cls, code, body=None):
    return cls("err", response=httpx.Response(code, request=REQ), body=body)


@pytest.mark.parametrize("error,kind", [
    (groq.APITimeoutError(request=REQ), "timeout"),
    (groq.APIConnectionError(request=REQ), "connection"),
    (_status(groq.AuthenticationError, 401), "auth"),
    (_status(groq.RateLimitError, 429), "rate_limit"),
    (_status(groq.BadRequestError, 400, {"error": {"code": "tool_use_failed"}}), "invalid_tool_call"),
    (_status(groq.BadRequestError, 400, {"error": {"code": "model_not_found"}}), "bad_request"),
    (_status(groq.InternalServerError, 500), "server"),
])
def test_error_mapping(error, kind):
    with pytest.raises(LLMError) as exc:
        client(FakeSDK(error=error)).chat([], [{"type": "function"}])
    assert exc.value.kind == kind
