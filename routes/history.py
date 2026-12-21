"""Conversation history: list, open, rename, delete one, clear all."""
from __future__ import annotations

from flask import Blueprint, jsonify, request
from sqlalchemy import delete, func, select

from ai.conversation import ui_transcript
from database.db import get_session
from database.models import Conversation, Message

bp = Blueprint("history", __name__, url_prefix="/api/conversations")


@bp.get("")
def list_conversations():
    session = get_session()
    q = (request.args.get("q") or "").strip()
    stmt = select(Conversation).order_by(Conversation.updated_at.desc(), Conversation.id.desc()).limit(200)
    if q:
        stmt = stmt.where(Conversation.title.ilike(f"%{q[:100]}%"))
    convs = session.scalars(stmt).all()
    counts = dict(session.execute(
        select(Message.conversation_id, func.count()).where(Message.role == "user").group_by(Message.conversation_id)
    ).all())
    return jsonify(conversations=[{**c.to_dict(), "messages": counts.get(c.id, 0)} for c in convs])


@bp.get("/<int:conv_id>")
def get_conversation(conv_id: int):
    conv = get_session().get(Conversation, conv_id)
    if conv is None:
        return jsonify(error="Conversation not found."), 404
    pending = [{"id": p.tool_call_id, "tool": p.tool_name, "summary": p.summary, "arguments": p.arguments}
               for p in conv.pending_actions]
    return jsonify(conversation=conv.to_dict(), messages=ui_transcript(conv), pending=pending)


@bp.patch("/<int:conv_id>")
def rename(conv_id: int):
    session = get_session()
    conv = session.get(Conversation, conv_id)
    if conv is None:
        return jsonify(error="Conversation not found."), 404
    title = ((request.get_json(silent=True) or {}).get("title") or "")
    if not isinstance(title, str) or not title.strip():
        return jsonify(error="Title must be non-empty text."), 400
    conv.title = title.strip()[:120]
    session.commit()
    return jsonify(conversation=conv.to_dict())


@bp.delete("/<int:conv_id>")
def delete_one(conv_id: int):
    session = get_session()
    conv = session.get(Conversation, conv_id)
    if conv is None:
        return jsonify(error="Conversation not found."), 404
    session.delete(conv)
    session.commit()
    return jsonify(deleted=conv_id)


@bp.delete("")
def clear_all():
    session = get_session()
    count = session.scalar(select(func.count()).select_from(Conversation))
    session.execute(delete(Conversation))
    session.commit()
    return jsonify(deleted=count)
