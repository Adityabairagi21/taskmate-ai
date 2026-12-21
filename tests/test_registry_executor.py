"""Tool allowlist, schemas, argument validation and the executor."""
from __future__ import annotations

import json

import pytest
from sqlalchemy.exc import OperationalError

from ai.tool_executor import ToolResult
from ai.tool_registry import ValidationError
from database.db import get_session
from database.models import Task, ToolExecution


def test_registry_has_all_eight_tool_groups(app):
    reg = app.extensions["tool_registry"]
    categories = {t.category for t in reg.tools.values()}
    assert categories == {"calculator", "weather", "tasks", "reminders", "currency", "datetime", "notes", "search"}
    assert len(reg.tools) == 24
    confirm = sorted(n for n, t in reg.tools.items() if t.requires_confirmation)
    assert confirm == ["delete_note", "delete_reminder", "delete_task"]


def test_schemas_are_valid_function_definitions(app):
    for schema in app.extensions["tool_registry"].schemas():
        assert schema["type"] == "function"
        fn = schema["function"]
        assert fn["name"] and fn["description"]
        assert fn["parameters"]["type"] == "object"
        assert set(fn["parameters"]["required"]) <= set(fn["parameters"]["properties"])
        json.dumps(schema)


def test_validation_rules(app):
    reg = app.extensions["tool_registry"]
    assert reg.validate("create_task", {"title": " Buy milk ", "priority": "HIGH"}) == {"title": "Buy milk", "priority": "high"}
    assert reg.validate("update_task", {"task_id": "3", "priority": None}) == {"task_id": 3}
    assert reg.validate("update_task", {"task_id": 3.0}) == {"task_id": 3}
    assert reg.validate("list_reminders", {"include_past": "true"}) == {"include_past": True}
    assert reg.validate("convert_currency", {"amount": "1,500", "from_currency": "USD", "to_currency": "INR"})["amount"] == 1500

    bad = [
        ("create_task", {}),                                    # missing required
        ("create_task", {"title": ""}),                         # empty required
        ("create_task", {"title": "x", "priority": "urgent"}),  # not in enum
        ("create_task", {"title": "x", "owner": "me"}),         # unexpected argument
        ("create_task", {"title": "x" * 500}),                  # too long
        ("create_task", {"title": ["x"]}),                      # wrong type
        ("update_task", {"task_id": 1.5}),                      # not whole
        ("update_task", {"task_id": 0}),                        # below minimum
        ("update_task", {"task_id": True}),                     # bool is not a number
        ("get_weather", {"location": "x", "forecast_days": 30}),  # above maximum
        ("list_reminders", {"include_past": "maybe"}),
        ("calculate", "2+2"),                                    # not an object
        ("os_system", {"cmd": "dir"}),                           # not allowlisted
    ]
    for name, args in bad:
        with pytest.raises(ValidationError):
            reg.validate(name, args)


def test_executor_runs_and_logs(app):
    ex = app.extensions["tool_executor"]
    result = ex.execute("calculate", {"expression": "6*7"}, conversation_id=None)
    assert result.ok and result.data["result"] == 42
    log = get_session().query(ToolExecution).one()
    assert log.tool_name == "calculate" and log.success and log.category == "calculator"


def test_executor_reports_tool_errors(app):
    ex = app.extensions["tool_executor"]
    result = ex.execute("read_note", {"note_id": 5})
    assert not result.ok and "no note" in result.error
    assert get_session().query(ToolExecution).one().success is False


def test_executor_refuses_unknown_tool(app):
    assert app.extensions["tool_executor"].execute("eval", {"x": 1}).ok is False


def test_executor_handles_database_failure(app, monkeypatch):
    session = get_session()
    real_commit = session.commit
    state = {"fail": True}

    def failing_commit():
        if state["fail"]:
            state["fail"] = False
            raise OperationalError("INSERT", {}, Exception("database is locked"))
        return real_commit()

    monkeypatch.setattr(session, "commit", failing_commit)
    result = app.extensions["tool_executor"].execute("create_task", {"title": "x"})
    assert not result.ok and "database error" in result.error.lower()
    assert session.query(Task).count() == 0


def test_executor_handles_unexpected_exception(app, monkeypatch):
    tool = app.extensions["tool_registry"].get("calculate")
    monkeypatch.setattr(tool, "func", lambda **_: 1 / 0)
    result = app.extensions["tool_executor"].execute("calculate", {"expression": "1"})
    assert not result.ok and result.error == "The tool failed unexpectedly. Please try again."


def test_tool_result_for_llm_is_json_and_truncated():
    big = ToolResult(name="x", ok=True, data={"text": "a" * 10000})
    text = big.for_llm(max_chars=500)
    assert len(text) < 700 and json.loads(text)["truncated"] is True
    assert json.loads(ToolResult(name="x", ok=False, error="boom").for_llm()) == {"ok": False, "error": "boom"}
