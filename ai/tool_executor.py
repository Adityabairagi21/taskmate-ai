"""Runs an allowlisted, already-validated tool call and logs it."""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.exc import SQLAlchemyError

from ai.tool_registry import ToolRegistry
from database.db import get_session
from database.models import ToolExecution
from tools.common import ToolError

log = logging.getLogger(__name__)


@dataclass
class ToolResult:
    name: str
    ok: bool
    data: Any = None
    error: str | None = None
    duration_ms: int = 0
    extra: dict = field(default_factory=dict)

    def for_llm(self, max_chars: int = 6000) -> str:
        """The tool message content sent back to the LLM (always valid JSON)."""
        payload = {"ok": True, "result": self.data} if self.ok else {"ok": False, "error": self.error}
        text = json.dumps(payload, ensure_ascii=False, default=str)
        if len(text) > max_chars:
            text = json.dumps({"ok": self.ok, "truncated": True, "result_preview": text[:max_chars]},
                              ensure_ascii=False)
        return text

    def for_ui(self) -> dict:
        return {"name": self.name, "ok": self.ok, "data": self.data, "error": self.error,
                "duration_ms": self.duration_ms}


class ToolExecutor:
    def __init__(self, registry: ToolRegistry):
        self.registry = registry

    def execute(self, name: str, args: dict, conversation_id: int | None = None) -> ToolResult:
        tool = self.registry.get(name)
        if tool is None:  # defence in depth: callers validate first
            return ToolResult(name=name, ok=False, error=f"Tool '{name}' is not allowed.")
        started = time.perf_counter()
        try:
            data = tool.func(**args)
            result = ToolResult(name=name, ok=True, data=data)
        except ToolError as exc:
            result = ToolResult(name=name, ok=False, error=str(exc))
        except SQLAlchemyError:
            log.exception("Database error in tool %s", name)
            get_session().rollback()
            result = ToolResult(name=name, ok=False, error="A database error occurred. Nothing was changed.")
        except Exception:  # noqa: BLE001 - a tool bug must not crash the chat
            log.exception("Unexpected error in tool %s", name)
            get_session().rollback()
            result = ToolResult(name=name, ok=False, error="The tool failed unexpectedly. Please try again.")
        result.duration_ms = int((time.perf_counter() - started) * 1000)
        self._log(tool.category, result, args, conversation_id)
        return result

    def _log(self, category: str, result: ToolResult, args: dict, conversation_id: int | None) -> None:
        session = get_session()
        try:
            session.add(ToolExecution(
                conversation_id=conversation_id,
                tool_name=result.name,
                category=category,
                arguments_json=json.dumps(args, ensure_ascii=False, default=str)[:4000],
                success=result.ok,
                error=result.error,
                duration_ms=result.duration_ms,
            ))
            session.commit()
        except SQLAlchemyError:
            log.exception("Could not write the tool execution log")
            session.rollback()
