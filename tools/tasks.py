"""Task management stored in SQLite through SQLAlchemy (all queries are parameterised)."""
from __future__ import annotations

from sqlalchemy import case, select

from ai.tool_registry import Tool
from database.db import get_session
from database.models import Task
from tools.common import ToolError, now_local, parse_date

PRIORITIES = ["low", "medium", "high"]


def _get(task_id: int) -> Task:
    task = get_session().get(Task, task_id)
    if task is None:
        raise ToolError(f"There is no task with id {task_id}. Use list_tasks to see the ids.")
    return task


def create_task(title: str, description: str | None = None, priority: str = "medium",
                due_date: str | None = None) -> dict:
    session = get_session()
    task = Task(title=title, description=description, priority=priority,
                due_date=parse_date(due_date, "due date") if due_date else None)
    session.add(task)
    session.commit()
    return {"created": task.to_dict()}


def list_tasks(status: str = "all", priority: str | None = None) -> dict:
    session = get_session()
    query = select(Task)
    if status != "all":
        query = query.where(Task.status == status)
    if priority:
        query = query.where(Task.priority == priority)
    rank = case({"high": 0, "medium": 1, "low": 2}, value=Task.priority)
    query = query.order_by(Task.status.desc(), rank, Task.due_date.is_(None), Task.due_date, Task.id)
    tasks = session.scalars(query.limit(100)).all()
    return {"count": len(tasks), "filter": {"status": status, "priority": priority},
            "tasks": [t.to_dict() for t in tasks]}


def update_task(task_id: int, title: str | None = None, description: str | None = None,
                priority: str | None = None, due_date: str | None = None, status: str | None = None) -> dict:
    task = _get(task_id)
    changes = {}
    if title is not None:
        task.title, changes["title"] = title, title
    if description is not None:
        task.description, changes["description"] = description, description
    if priority is not None:
        task.priority, changes["priority"] = priority, priority
    if due_date is not None:
        if due_date.lower() in ("none", "clear", "remove"):
            task.due_date, changes["due_date"] = None, None
        else:
            task.due_date = parse_date(due_date, "due date")
            changes["due_date"] = task.due_date.isoformat()
    if status is not None:
        task.status, changes["status"] = status, status
        task.completed_at = now_local() if status == "completed" else None
    if not changes:
        raise ToolError("Nothing to update. Give at least one field to change.")
    get_session().commit()
    return {"updated": task.to_dict(), "changed_fields": changes}


def complete_task(task_id: int) -> dict:
    task = _get(task_id)
    if task.status == "completed":
        return {"task": task.to_dict(), "note": "This task was already completed."}
    task.status, task.completed_at = "completed", now_local()
    get_session().commit()
    return {"completed": task.to_dict()}


def delete_task(task_id: int) -> dict:
    session = get_session()
    task = _get(task_id)
    info = task.to_dict()
    session.delete(task)
    session.commit()
    return {"deleted": info}


def preview_delete_task(task_id: int) -> str:
    task = _get(task_id)
    return f"Delete task #{task.id} “{task.title}” ({task.status}, {task.priority} priority). This cannot be undone."


_ID = {"type": "integer", "minimum": 1, "description": "The task id from create_task or list_tasks."}

TOOLS = [
    Tool(
        name="create_task",
        func=create_task,
        category="tasks",
        label="Create task",
        activity="Saving the task to the database",
        description="Create a to-do task. Returns the new task with its id.",
        parameters={
            "properties": {
                "title": {"type": "string", "maxLength": 200},
                "description": {"type": "string", "maxLength": 2000},
                "priority": {"type": "string", "enum": PRIORITIES, "description": "Default medium."},
                "due_date": {"type": "string", "maxLength": 20, "description": "YYYY-MM-DD, today or tomorrow."},
            },
            "required": ["title"],
        },
    ),
    Tool(
        name="list_tasks",
        func=list_tasks,
        category="tasks",
        label="List tasks",
        activity="Reading tasks from the database",
        description="List tasks with their ids, optionally filtered by status and priority.",
        parameters={
            "properties": {
                "status": {"type": "string", "enum": ["all", "pending", "completed"]},
                "priority": {"type": "string", "enum": PRIORITIES},
            },
            "required": [],
        },
    ),
    Tool(
        name="update_task",
        func=update_task,
        category="tasks",
        label="Update task",
        activity="Updating the task",
        description=(
            "Change a task's title, description, priority, due date (or 'none' to clear it) or status. "
            "For follow-ups like 'set its priority to high', use the id of the task discussed earlier."
        ),
        parameters={
            "properties": {
                "task_id": _ID,
                "title": {"type": "string", "maxLength": 200},
                "description": {"type": "string", "maxLength": 2000},
                "priority": {"type": "string", "enum": PRIORITIES},
                "due_date": {"type": "string", "maxLength": 20},
                "status": {"type": "string", "enum": ["pending", "completed"]},
            },
            "required": ["task_id"],
        },
    ),
    Tool(
        name="complete_task",
        func=complete_task,
        category="tasks",
        label="Complete task",
        activity="Marking the task as completed",
        description="Mark a task as completed.",
        parameters={"properties": {"task_id": _ID}, "required": ["task_id"]},
    ),
    Tool(
        name="delete_task",
        func=delete_task,
        category="tasks",
        label="Delete task",
        activity="Deleting the task",
        description="Permanently delete a task. The app asks the user to confirm before it runs.",
        parameters={"properties": {"task_id": _ID}, "required": ["task_id"]},
        requires_confirmation=True,
        preview=preview_delete_task,
    ),
]
