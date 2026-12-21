"""HTTP API: streaming chat, confirmation, history, dashboard, settings, limits and failures."""
from __future__ import annotations

import json

from app import create_app
from config import TestConfig
from database.db import get_session
from database.models import Task
from tests.conftest import call, text_turn, tools_turn
from tools import reminders, tasks


def events_of(resp):
    assert resp.mimetype == "application/x-ndjson"
    return [json.loads(line) for line in resp.get_data(as_text=True).splitlines() if line.strip()]


def test_pages_render(client):
    for path in ("/", "/dashboard", "/settings"):
        resp = client.get(path)
        assert resp.status_code == 200 and b"TaskMate" in resp.data
    assert client.get("/nope").status_code == 404
    assert client.get("/api/nope").get_json() == {"error": "Not found."}


def test_chat_streams_tool_events(client, fake_llm):
    fake_llm.script = [tools_turn(call("calculate", {"expression": "6*7"})), text_turn("It's 42.")]
    events = events_of(client.post("/api/chat", json={"message": "6 times 7?"}))
    kinds = [e["type"] for e in events]
    assert kinds[0] == "conversation" and kinds[-1] == "done"
    assert "tool_call" in kinds and "tool_result" in kinds
    assert next(e for e in events if e["type"] == "tool_result")["data"]["result"] == 42
    assert next(e for e in events if e["type"] == "message")["content"] == "It's 42."


def test_chat_input_validation(client):
    assert client.post("/api/chat", json={}).status_code == 400
    assert client.post("/api/chat", json={"message": "   "}).status_code == 400
    assert client.post("/api/chat", json={"message": 5}).status_code == 400
    assert client.post("/api/chat", json={"message": "x" * 5000}).status_code == 400
    assert client.post("/api/chat", json={"message": "hi", "conversation_id": "1; DROP"}).status_code == 400
    assert client.post("/api/chat", data="not json", content_type="text/plain").status_code == 400
    assert client.post("/api/chat/confirm", json={"conversation_id": 1, "approve": "yes"}).status_code == 400


def test_confirm_endpoint_flow_and_history(client, fake_llm):
    t = tasks.create_task("Remove me")["created"]
    fake_llm.script = [tools_turn(call("delete_task", {"task_id": t["id"]}, "d9"))]
    events = events_of(client.post("/api/chat", json={"message": "delete Remove me"}))
    conv_id = events[0]["conversation"]["id"]
    assert any(e["type"] == "confirmation" for e in events)

    hist = client.get(f"/api/conversations/{conv_id}").get_json()
    assert hist["pending"][0]["tool"] == "delete_task"

    fake_llm.script = [text_turn("Deleted.")]
    events = events_of(client.post("/api/chat/confirm", json={"conversation_id": conv_id, "approve": True}))
    assert next(e for e in events if e["type"] == "tool_result")["ok"]
    assert get_session().get(Task, t["id"]) is None

    hist = client.get(f"/api/conversations/{conv_id}").get_json()
    assert hist["pending"] == []
    assistant = [m for m in hist["messages"] if m["role"] == "assistant"]
    assert assistant[0]["tools"][0]["name"] == "delete_task"
    assert assistant[0]["tools"][0]["result"]["ok"] is True
    assert assistant[-1]["content"] == "Deleted."


def test_history_crud(client, fake_llm):
    fake_llm.script = [text_turn("a"), text_turn("b")]
    one = events_of(client.post("/api/chat", json={"message": "first chat"}))[0]["conversation"]["id"]
    events_of(client.post("/api/chat", json={"message": "second chat"}))
    listing = client.get("/api/conversations").get_json()["conversations"]
    assert {c["title"] for c in listing} == {"first chat", "second chat"}
    assert client.get("/api/conversations?q=second").get_json()["conversations"][0]["title"] == "second chat"

    assert client.patch(f"/api/conversations/{one}", json={"title": "Renamed"}).get_json()["conversation"]["title"] == "Renamed"
    assert client.patch(f"/api/conversations/{one}", json={"title": ""}).status_code == 400
    assert client.delete(f"/api/conversations/{one}").get_json() == {"deleted": one}
    assert client.get(f"/api/conversations/{one}").status_code == 404
    assert client.delete("/api/conversations").get_json() == {"deleted": 1}
    assert client.get("/api/conversations").get_json()["conversations"] == []


def test_clearing_history_keeps_tool_log_and_tasks(client, fake_llm):
    fake_llm.script = [tools_turn(call("create_task", {"title": "Stays"})), text_turn("ok")]
    events_of(client.post("/api/chat", json={"message": "add"}))
    client.delete("/api/conversations")
    stats = client.get("/api/dashboard/stats").get_json()
    assert stats["totals"]["tools_executed"] == 1 and stats["totals"]["tasks_pending"] == 1
    assert stats["totals"]["conversations"] == 0


def test_dashboard_stats(client, fake_llm):
    fake_llm.script = [tools_turn(call("create_task", {"title": "A"}), call("calculate", {"expression": "1/0"})), text_turn("ok")]
    events_of(client.post("/api/chat", json={"message": "go"}))
    done = tasks.create_task("B")["created"]
    tasks.complete_task(done["id"])
    reminders.create_reminder("R", "tomorrow 09:00")
    s = client.get("/api/dashboard/stats").get_json()
    assert s["totals"] == {"conversations": 1, "tools_executed": 2, "tool_success_rate": 50.0, "tasks_completed": 1,
                           "tasks_pending": 1, "reminders_active": 1, "notes": 0}
    assert {t["tool"] for t in s["tool_usage"]} == {"create_task", "calculate"}
    assert len(s["daily"]) == 7 and s["daily"][-1]["count"] == 2
    assert s["recent_activity"][0]["success"] in (True, False)
    assert s["upcoming_reminders"][0]["title"] == "R"


def test_due_reminders_are_returned_once(client):
    from datetime import timedelta

    from database.models import Reminder
    from tools.common import now_local

    s = get_session()
    s.add(Reminder(title="Now!", remind_at=now_local() - timedelta(minutes=1)))
    s.commit()
    assert [r["title"] for r in client.get("/api/reminders/due").get_json()["reminders"]] == ["Now!"]
    assert client.get("/api/reminders/due").get_json()["reminders"] == []


def test_settings_model_choice_is_used(client, app):
    used = []
    app.extensions["llm_factory"] = lambda model: used.append(model) or type("L", (), {"chat": lambda *a: text_turn("ok")})()
    assert client.get("/api/settings").get_json()["model"] == TestConfig.GROQ_MODEL
    assert client.post("/api/settings", json={"model": ""}).status_code == 400
    assert client.post("/api/settings", json={"model": "openai/gpt-oss-120b"}).status_code == 200
    events_of(client.post("/api/chat", json={"message": "hi"}))
    assert used == ["openai/gpt-oss-120b"]
    assert client.get("/api/settings/models").get_json()["source"] == "config"
    assert client.get("/api/health").get_json()["model"] == "openai/gpt-oss-120b"


def test_tools_endpoint(client):
    tools = client.get("/api/tools").get_json()["tools"]
    assert len(tools) == 24 and sum(t["requires_confirmation"] for t in tools) == 3


def test_missing_api_key_reports_setup_error():
    class NoKey(TestConfig):
        GROQ_API_KEY = ""

    app = create_app(NoKey())  # real GroqClient, no fake
    with app.app_context():
        resp = app.test_client().post("/api/chat", json={"message": "hi"})
        events = events_of(resp)
        err = next(e for e in events if e["type"] == "error")
        assert err["kind"] == "missing_key" and "GROQ_API_KEY" in err["message"]
        assert app.test_client().get("/api/health").get_json()["llm_configured"] is False


def test_rate_limit():
    class Limited(TestConfig):
        RATE_LIMIT_PER_MINUTE = 2

    app = create_app(Limited(), llm_factory=lambda m: type("L", (), {"chat": lambda *a: text_turn("ok")})())
    with app.app_context():
        c = app.test_client()
        codes = [c.post("/api/chat", json={"message": "hi"}).status_code for _ in range(3)]
        assert codes == [200, 200, 429]
        resp = c.post("/api/chat", json={"message": "hi"})
        assert "Retry-After" in resp.headers and "Too many requests" in resp.get_json()["error"]


def test_server_error_inside_stream_is_reported(client, fake_llm, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("unexpected")

    monkeypatch.setattr("ai.conversation.build_llm_messages", boom)
    events = events_of(client.post("/api/chat", json={"message": "hi"}))
    assert events[-1]["type"] == "error" and events[-1]["kind"] == "server"


def test_security_headers(client):
    resp = client.get("/")
    assert resp.headers["X-Content-Type-Options"] == "nosniff" and resp.headers["X-Frame-Options"] == "DENY"
