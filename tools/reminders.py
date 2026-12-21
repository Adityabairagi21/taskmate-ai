"""Reminders stored in SQLite. Times are local (IST by default) and must be in the future."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from ai.tool_registry import Tool
from database.db import get_session
from database.models import Reminder
from tools.common import ToolError, now_local, parse_datetime

GRACE = timedelta(minutes=1)


def _future(value: str):
    when = parse_datetime(value, "reminder time")
    now = now_local()
    if when < now - GRACE:
        raise ToolError(
            f"{when:%Y-%m-%d %H:%M} is in the past (it is now {now:%Y-%m-%d %H:%M}). Pick a future time."
        )
    if when > now + timedelta(days=3660):
        raise ToolError("Reminders can be set at most 10 years ahead.")
    return when


def _get(reminder_id: int) -> Reminder:
    reminder = get_session().get(Reminder, reminder_id)
    if reminder is None:
        raise ToolError(f"There is no reminder with id {reminder_id}. Use list_reminders to see the ids.")
    return reminder


def create_reminder(title: str, remind_at: str, notes: str | None = None) -> dict:
    session = get_session()
    reminder = Reminder(title=title, remind_at=_future(remind_at), notes=notes)
    session.add(reminder)
    session.commit()
    return {"created": reminder.to_dict()}


def list_reminders(include_past: bool = False) -> dict:
    query = select(Reminder).order_by(Reminder.remind_at)
    if not include_past:
        query = query.where(Reminder.remind_at >= now_local() - GRACE)
    reminders = get_session().scalars(query.limit(100)).all()
    return {"count": len(reminders), "now": now_local().strftime("%Y-%m-%d %H:%M"),
            "reminders": [r.to_dict() for r in reminders]}


def update_reminder(reminder_id: int, title: str | None = None, remind_at: str | None = None,
                    notes: str | None = None) -> dict:
    reminder = _get(reminder_id)
    if title is None and remind_at is None and notes is None:
        raise ToolError("Nothing to update. Give a new title, time or notes.")
    if title is not None:
        reminder.title = title
    if remind_at is not None:
        reminder.remind_at = _future(remind_at)
        reminder.notified = False
    if notes is not None:
        reminder.notes = notes
    get_session().commit()
    return {"updated": reminder.to_dict()}


def delete_reminder(reminder_id: int) -> dict:
    session = get_session()
    reminder = _get(reminder_id)
    info = reminder.to_dict()
    session.delete(reminder)
    session.commit()
    return {"deleted": info}


def preview_delete_reminder(reminder_id: int) -> str:
    r = _get(reminder_id)
    return f"Remove reminder #{r.id} “{r.title}” set for {r.remind_at:%a %d %b %Y, %H:%M}."


_ID = {"type": "integer", "minimum": 1, "description": "The reminder id."}
_WHEN = {"type": "string", "maxLength": 25,
         "description": "Local time as YYYY-MM-DD HH:MM (24-hour), or 'tomorrow 09:00'."}

TOOLS = [
    Tool(
        name="create_reminder",
        func=create_reminder,
        category="reminders",
        label="Create reminder",
        activity="Scheduling the reminder",
        description="Create a reminder at a future date and time (India time unless the user says otherwise).",
        parameters={"properties": {"title": {"type": "string", "maxLength": 200}, "remind_at": _WHEN,
                                   "notes": {"type": "string", "maxLength": 1000}},
                    "required": ["title", "remind_at"]},
    ),
    Tool(
        name="list_reminders",
        func=list_reminders,
        category="reminders",
        label="List reminders",
        activity="Reading upcoming reminders",
        description="List upcoming reminders with their ids (set include_past to also show past ones).",
        parameters={"properties": {"include_past": {"type": "boolean"}}, "required": []},
    ),
    Tool(
        name="update_reminder",
        func=update_reminder,
        category="reminders",
        label="Update reminder",
        activity="Updating the reminder",
        description="Change a reminder's title, time or notes.",
        parameters={"properties": {"reminder_id": _ID, "title": {"type": "string", "maxLength": 200},
                                   "remind_at": _WHEN, "notes": {"type": "string", "maxLength": 1000}},
                    "required": ["reminder_id"]},
    ),
    Tool(
        name="delete_reminder",
        func=delete_reminder,
        category="reminders",
        label="Delete reminder",
        activity="Removing the reminder",
        description="Remove a reminder. The app asks the user to confirm before it runs.",
        parameters={"properties": {"reminder_id": _ID}, "required": ["reminder_id"]},
        requires_confirmation=True,
        preview=preview_delete_reminder,
    ),
]
