"""Groq chat-completions client with native tool calling."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

log = logging.getLogger(__name__)


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str  # raw JSON text exactly as the model produced it


@dataclass
class LLMTurn:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)


class LLMError(Exception):
    """kind: missing_key, auth, timeout, rate_limit, connection, invalid_tool_call, bad_request,
    server, empty_response, invalid_response."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind
        self.message = message


class GroqClient:
    def __init__(self, api_key: str, model: str, timeout: float = 30.0, temperature: float = 0.2,
                 max_tokens: int = 1024, client=None):
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.temperature = temperature
        self.max_tokens = max_tokens
        self._client = client

    def _sdk(self):
        if self._client is None:
            from groq import Groq

            self._client = Groq(api_key=self.api_key, timeout=self.timeout, max_retries=1)
        return self._client

    def chat(self, messages: list[dict], tools: list[dict]) -> LLMTurn:
        if not self.api_key:
            raise LLMError("missing_key", "GROQ_API_KEY is not set. Add it to the .env file and restart the app.")
        import groq

        kwargs = {"model": self.model, "messages": messages, "temperature": self.temperature,
                  "max_tokens": self.max_tokens}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        try:
            response = self._sdk().chat.completions.create(**kwargs)
        except groq.AuthenticationError as exc:
            raise LLMError("auth", "The Groq API key was rejected. Check GROQ_API_KEY.") from exc
        except groq.APITimeoutError as exc:
            raise LLMError("timeout", "The language model did not answer in time. Please try again.") from exc
        except groq.RateLimitError as exc:
            raise LLMError("rate_limit", "The Groq rate limit was reached. Wait a moment and try again.") from exc
        except groq.APIConnectionError as exc:
            raise LLMError("connection", "Could not connect to Groq. Check your internet connection.") from exc
        except groq.BadRequestError as exc:
            body = getattr(exc, "body", None) or {}
            err = body.get("error", body) if isinstance(body, dict) else {}
            if isinstance(err, dict) and err.get("code") == "tool_use_failed":
                raise LLMError("invalid_tool_call", "The model produced a malformed tool call.") from exc
            if isinstance(err, dict) and err.get("code") == "model_not_found":
                raise LLMError("bad_request", f"The model '{self.model}' is not available on Groq. "
                                              "Pick another one in Settings.") from exc
            log.warning("Groq bad request: %s", exc)
            raise LLMError("bad_request", "The language model rejected the request.") from exc
        except groq.APIStatusError as exc:
            raise LLMError("server", f"Groq returned an error (HTTP {exc.status_code}). Try again shortly.") from exc
        return parse_response(response)


def parse_response(response) -> LLMTurn:
    """Turn an SDK response into an LLMTurn, rejecting anything malformed."""
    choices = getattr(response, "choices", None)
    if not choices:
        raise LLMError("invalid_response", "The language model returned no answer.")
    message = getattr(choices[0], "message", None)
    if message is None:
        raise LLMError("invalid_response", "The language model returned no message.")
    calls = []
    for raw in getattr(message, "tool_calls", None) or []:
        fn = getattr(raw, "function", None)
        name = getattr(fn, "name", None)
        call_id = getattr(raw, "id", None)
        if not name or not call_id:
            raise LLMError("invalid_response", "The language model returned an incomplete tool call.")
        calls.append(ToolCall(id=call_id, name=name, arguments=getattr(fn, "arguments", None) or "{}"))
    content = getattr(message, "content", None)
    if not calls and not (content and content.strip()):
        raise LLMError("empty_response", "The language model returned an empty answer.")
    return LLMTurn(content=content, tool_calls=calls)


def list_groq_models(api_key: str, timeout: float = 10.0) -> list[str]:
    """Chat models available to this key (used by the Settings page)."""
    from groq import Groq

    client = Groq(api_key=api_key, timeout=timeout, max_retries=0)
    models = client.models.list()
    skip = ("whisper", "tts", "guard", "playai", "orpheus", "distil")
    return sorted(m.id for m in models.data if not any(s in m.id.lower() for s in skip))
