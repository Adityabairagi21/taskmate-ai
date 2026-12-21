"""Tasks, reminders and notes (SQLite through SQLAlchemy)."""
from __future__ import annotations

from datetime import timedelta

import pytest

from database.db import get_session
from database.models import Note, Task
from tools import notes, reminders, tasks
from tools.common import ToolError, now_local

# --- tasks -----------------------------------------------------------------------


def test_task_lifecycle(app):
    created = tasks.create_task("Complete Python Assignment", due_date="tomorrow")["created"]
    assert created["priority"] == "medium" and created["status"] == "pending"
    assert created["due_date"] == (now_local().date() + timedelta(days=1)).isoformat()

    updated = tasks.update_task(created["id"], priority="high")
    assert updated["updated"]["priority"] == "high" and updated["changed_fields"] == {"priority": "high"}

    done = tasks.complete_task(created["id"])["completed"]
    assert done["status"] == "completed" and done["completed_at"]
    assert "already" in tasks.complete_task(created["id"])["note"]

    reopened = tasks.update_task(created["id"], status="pending", due_date="none")["updated"]
    assert reopened["status"] == "pending" and reopened["completed_at"] is None and reopened["due_date"] is None

    assert tasks.delete_task(created["id"])["deleted"]["title"] == "Complete Python Assignment"
    assert get_session().get(Task, created["id"]) is None


def test_list_tasks_filters_and_order(app):
    tasks.create_task("low one", priority="low")
    tasks.create_task("high one", priority="high")
    done = tasks.create_task("done one")["created"]
    tasks.complete_task(done["id"])
    pending = tasks.list_tasks(status="pending")
    assert [t["title"] for t in pending["tasks"]] == ["high one", "low one"]
    assert tasks.list_tasks(status="completed")["count"] == 1
    assert tasks.list_tasks(priority="low")["tasks"][0]["title"] == "low one"
    assert tasks.list_tasks()["count"] == 3


def test_task_errors(app):
    with pytest.raises(ToolError, match="no task with id 99"):
        tasks.update_task(99, title="x")
    t = tasks.create_task("a")["created"]
    with pytest.raises(ToolError, match="Nothing to update"):
        tasks.update_task(t["id"])
    with pytest.raises(ToolError, match="YYYY-MM-DD"):
        tasks.create_task("b", due_date="next blursday")
    assert "Delete task #" in tasks.preview_delete_task(t["id"])
    with pytest.raises(ToolError):
        tasks.preview_delete_task(12345)


def test_task_title_with_sql_is_stored_as_text(app):
    evil = "x'); DROP TABLE tasks; --"
    tasks.create_task(evil)
    assert tasks.list_tasks()["tasks"][0]["title"] == evil
    assert get_session().query(Task).count() == 1


# --- reminders -------------------------------------------------------------------

def test_reminder_lifecycle(app):
    when = (now_local() + timedelta(days=2)).strftime("%Y-%m-%d %H:%M")
    r = reminders.create_reminder("Pay rent", when, notes="via UPI")["created"]
    assert r["remind_at"] == when and r["notified"] is False
    assert reminders.list_reminders()["count"] == 1

    later = (now_local() + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M")
    moved = reminders.update_reminder(r["id"], remind_at=later)["updated"]
    assert moved["remind_at"] == later.replace("T", " ")
    assert "Remove reminder" in reminders.preview_delete_reminder(r["id"])
    reminders.delete_reminder(r["id"])
    assert reminders.list_reminders(include_past=True)["count"] == 0


def test_reminder_relative_time(app):
    r = reminders.create_reminder("Gym", "tomorrow 07:15")["created"]
    assert r["remind_at"].endswith("07:15")


@pytest.mark.parametrize("bad", ["2020-01-01 10:00", "next week", "2026-13-40 10:00", "2026-12-25"])
def test_reminder_rejects_bad_times(app, bad):
    with pytest.raises(ToolError):
        reminders.create_reminder("x", bad)


def test_reminder_update_errors(app):
    with pytest.raises(ToolError, match="no reminder"):
        reminders.update_reminder(7, title="x")
    r = reminders.create_reminder("x", "tomorrow 10:00")["created"]
    with pytest.raises(ToolError, match="Nothing to update"):
        reminders.update_reminder(r["id"])


# --- notes -----------------------------------------------------------------------

def test_note_lifecycle(app):
    n = notes.create_note("Groceries", "milk, eggs", tags="Home, #shopping, home")["created"]
    assert n["tags"] == ["home", "shopping"]
    assert notes.read_note(n["id"])["note"]["content"] == "milk, eggs"
    appended = notes.update_note(n["id"], append_text="bread")["updated"]
    assert appended["content"] == "milk, eggs\nbread"
    assert notes.update_note(n["id"], title="Shopping")["updated"]["title"] == "Shopping"
    assert "Delete note #" in notes.preview_delete_note(n["id"])
    notes.delete_note(n["id"])
    assert get_session().get(Note, n["id"]) is None


def test_note_search(app):
    notes.create_note("Python tips", "use list comprehensions", tags="code")
    notes.create_note("Trip plan", "Goa in March, 50% budget on hotels")
    assert notes.search_notes("python")["count"] == 1
    assert notes.search_notes("CODE")["notes"][0]["title"] == "Python tips"
    assert notes.search_notes("goa march")["count"] == 1
    assert notes.search_notes("50%")["count"] == 1
    assert notes.search_notes("%")["count"] == 1  # % is matched literally, not as a wildcard
    assert notes.search_notes()["count"] == 2
    assert notes.search_notes("' OR 1=1 --")["count"] == 0


def test_note_errors(app):
    n = notes.create_note("a", "b")["created"]
    with pytest.raises(ToolError, match="either content"):
        notes.update_note(n["id"], content="x", append_text="y")
    with pytest.raises(ToolError, match="Nothing to update"):
        notes.update_note(n["id"])
    with pytest.raises(ToolError, match="no note"):
        notes.read_note(404)
