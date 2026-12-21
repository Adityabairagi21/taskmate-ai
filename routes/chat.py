"""Chat API. Responses stream as NDJSON: one JSON event per line, so the UI can show each step live."""
from __future__ import annotations

import json
import logging

from flask import Blueprint, Response, current_app, jsonify, render_template, request, stream_with_context

from ai.agent import Agent
from database.db import get_session, remove_session
from database.models import Setting
from routes.rate_limit import rate_limited

log = logging.getLogger(__name__)
bp = Blueprint("chat", __name__)


def active_model() -> str:
    row = get_session().get(Setting, "model")
    return row.value if row else current_app.config["GROQ_MODEL"]


def make_agent() -> Agent:
    c = current_app.config
    llm = current_app.extensions["llm_factory"](active_model())
    return Agent(llm, current_app.extensions["tool_registry"], current_app.extensions["tool_executor"],
                 timezone=c["TIMEZONE"], max_rounds=c["MAX_TOOL_ROUNDS"],
                 history_limit=c["MAX_HISTORY_MESSAGES"], max_result_chars=c["MAX_TOOL_RESULT_CHARS"])


def stream(events) -> Response:
    def generate():
        try:
            for event in events:
                yield json.dumps(event, ensure_ascii=False, default=str) + "\n"
        except Exception:  # noqa: BLE001 - report instead of cutting the stream
            log.exception("Chat stream failed")
            get_session().rollback()
            yield json.dumps({"type": "error", "kind": "server",
                              "message": "Something went wrong on the server. Please try again."}) + "\n"
        finally:
            remove_session()

    return Response(stream_with_context(generate()), mimetype="application/x-ndjson",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _json_body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _conversation_id(value):
    if value in (None, ""):
        return None
    if isinstance(value, bool) or not str(value).isdigit():
        raise ValueError
    return int(value)


@bp.get("/")
def index():
    return render_template("index.html", page="chat")


@bp.post("/api/chat")
@rate_limited
def chat():
    data = _json_body()
    message = data.get("message")
    if not isinstance(message, str) or not message.strip():
        return jsonify(error="Message must be non-empty text."), 400
    if len(message) > current_app.config["MAX_MESSAGE_LENGTH"]:
        return jsonify(error=f"Message is too long (max {current_app.config['MAX_MESSAGE_LENGTH']} characters)."), 400
    try:
        conv_id = _conversation_id(data.get("conversation_id"))
    except ValueError:
        return jsonify(error="conversation_id must be a number."), 400
    return stream(make_agent().handle_message(conv_id, message))


@bp.post("/api/chat/confirm")
@rate_limited
def confirm():
    data = _json_body()
    try:
        conv_id = _conversation_id(data.get("conversation_id"))
    except ValueError:
        conv_id = None
    if conv_id is None or not isinstance(data.get("approve"), bool):
        return jsonify(error="Send conversation_id and approve (true or false)."), 400
    return stream(make_agent().resolve_confirmation(conv_id, data["approve"]))


@bp.get("/api/tools")
def tools():
    registry = current_app.extensions["tool_registry"]
    return jsonify(tools=[
        {"name": t.name, "label": t.label, "category": t.category, "description": t.description,
         "requires_confirmation": t.requires_confirmation,
         "parameters": list(t.parameters.get("properties", {}))}
        for t in registry.tools.values()
    ])


@bp.get("/api/health")
def health():
    c = current_app.config
    return jsonify(status="ok", llm_configured=bool(c["GROQ_API_KEY"]), model=active_model(),
                   tools=len(current_app.extensions["tool_registry"].tools),
                   search_provider="tavily" if c["TAVILY_API_KEY"] else "brave" if c["BRAVE_API_KEY"] else "keyless")
