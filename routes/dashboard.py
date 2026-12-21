"""Dashboard, settings and reminder-notification endpoints."""
from __future__ import annotations

from datetime import timedelta

from flask import Blueprint, current_app, jsonify, render_template, request
from sqlalchemy import func, select

from ai.llm_client import list_groq_models
from database.db import get_session
from database.models import Conversation, Note, Reminder, Setting, Task, ToolExecution
from routes.chat import active_model
from tools.common import now_local

bp = Blueprint("dashboard", __name__)


@bp.get("/dashboard")
def dashboard_page():
    return render_template("dashboard.html", page="dashboard")


@bp.get("/settings")
def settings_page():
    return render_template("settings.html", page="settings")


@bp.get("/api/dashboard/stats")
def stats():
    s = get_session()
    now = now_local()
    count = lambda stmt: s.scalar(stmt) or 0  # noqa: E731

    by_tool = s.execute(select(ToolExecution.tool_name, func.count()).group_by(ToolExecution.tool_name)
                        .order_by(func.count().desc())).all()
    by_category = s.execute(select(ToolExecution.category, func.count()).group_by(ToolExecution.category)).all()

    start = (now - timedelta(days=6)).replace(hour=0, minute=0, second=0)
    day_rows = s.execute(select(func.date(ToolExecution.created_at), func.count())
                         .where(ToolExecution.created_at >= start)
                         .group_by(func.date(ToolExecution.created_at))).all()
    per_day = {str(d): n for d, n in day_rows}
    days = [(start + timedelta(days=i)).date().isoformat() for i in range(7)]

    recent = s.scalars(select(ToolExecution).order_by(ToolExecution.id.desc()).limit(12)).all()
    upcoming = s.scalars(select(Reminder).where(Reminder.remind_at >= now).order_by(Reminder.remind_at).limit(5)).all()
    pending_tasks = s.scalars(select(Task).where(Task.status == "pending").order_by(Task.due_date.is_(None),
                              Task.due_date, Task.id).limit(6)).all()
    registry = current_app.extensions["tool_registry"]

    return jsonify(
        totals={
            "conversations": count(select(func.count()).select_from(Conversation)),
            "tools_executed": count(select(func.count()).select_from(ToolExecution)),
            "tool_success_rate": round(100 * count(select(func.count()).where(ToolExecution.success.is_(True)))
                                       / max(1, count(select(func.count()).select_from(ToolExecution))), 1),
            "tasks_completed": count(select(func.count()).where(Task.status == "completed")),
            "tasks_pending": count(select(func.count()).where(Task.status == "pending")),
            "reminders_active": count(select(func.count()).where(Reminder.remind_at >= now)),
            "notes": count(select(func.count()).select_from(Note)),
        },
        tool_usage=[{"tool": n, "label": registry.get(n).label if registry.get(n) else n, "count": c}
                    for n, c in by_tool],
        category_usage=[{"category": cat, "count": c} for cat, c in by_category],
        daily=[{"date": d, "count": per_day.get(d, 0)} for d in days],
        recent_activity=[{"tool": r.tool_name, "label": registry.get(r.tool_name).label
                          if registry.get(r.tool_name) else r.tool_name, "category": r.category,
                          "success": r.success, "error": r.error, "duration_ms": r.duration_ms,
                          "conversation_id": r.conversation_id, "at": r.created_at.isoformat(timespec="minutes")}
                         for r in recent],
        upcoming_reminders=[r.to_dict() for r in upcoming],
        pending_tasks=[t.to_dict() for t in pending_tasks],
    )


@bp.get("/api/reminders/due")
def due_reminders():
    """Reminders whose time has come and that were not shown yet; marks them as shown."""
    s = get_session()
    due = s.scalars(select(Reminder).where(Reminder.notified.is_(False), Reminder.remind_at <= now_local())
                    .order_by(Reminder.remind_at).limit(20)).all()
    for r in due:
        r.notified = True
    s.commit()
    return jsonify(reminders=[r.to_dict() for r in due])


@bp.get("/api/settings")
def get_settings():
    c = current_app.config
    return jsonify(model=active_model(), default_model=c["GROQ_MODEL"], models=c["GROQ_MODELS"],
                   llm_configured=bool(c["GROQ_API_KEY"]), timezone=c["TIMEZONE"],
                   search_provider="Tavily" if c["TAVILY_API_KEY"] else "Brave Search" if c["BRAVE_API_KEY"]
                   else "DuckDuckGo + Wikipedia (no key)",
                   rate_limit_per_minute=c["RATE_LIMIT_PER_MINUTE"], max_tool_rounds=c["MAX_TOOL_ROUNDS"])


@bp.get("/api/settings/models")
def available_models():
    c = current_app.config
    if not c["GROQ_API_KEY"] or c["TESTING"]:
        return jsonify(models=c["GROQ_MODELS"], source="config")
    try:
        return jsonify(models=list_groq_models(c["GROQ_API_KEY"]), source="groq")
    except Exception:  # noqa: BLE001 - fall back to the configured list
        return jsonify(models=c["GROQ_MODELS"], source="config", warning="Could not reach Groq to list models.")


@bp.post("/api/settings")
def save_settings():
    data = request.get_json(silent=True) or {}
    model = data.get("model")
    if not isinstance(model, str) or not model.strip() or len(model) > 100:
        return jsonify(error="Choose a model."), 400
    s = get_session()
    row = s.get(Setting, "model")
    if row is None:
        s.add(Setting(key="model", value=model.strip()))
    else:
        row.value = model.strip()
    s.commit()
    return jsonify(model=model.strip())
