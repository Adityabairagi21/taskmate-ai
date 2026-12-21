"""The tool-calling loop: LLM picks tools -> backend validates -> runs (or asks to confirm) -> LLM answers.

Every public method is a generator of UI events (plain dicts) so the route can stream progress."""
from __future__ import annotations

import json
import logging
import re
from typing import Iterator

from ai import conversation as memory
from ai.llm_client import LLMError, LLMTurn
from ai.tool_executor import ToolExecutor, ToolResult
from ai.tool_registry import ToolRegistry, ValidationError
from database.db import get_session
from database.models import Conversation, PendingAction
from tools.common import ToolError

log = logging.getLogger(__name__)

YES = re.compile(r"^\s*(yes|y|yeah|yep|ok|okay|confirm|confirmed|sure|go ahead|do it|proceed|haan|ha|han|"
                 r"haan ji|kar do|karo)\s*[.!]*\s*$", re.IGNORECASE)
NO = re.compile(r"^\s*(no|n|nope|cancel|stop|don'?t|do not|abort|nahi|nahin|mat karo|rehne do)\s*[.!]*\s*$",
                re.IGNORECASE)

Event = dict


class Agent:
    def __init__(self, llm, registry: ToolRegistry, executor: ToolExecutor, *, timezone: str,
                 max_rounds: int = 6, history_limit: int = 40, max_result_chars: int = 6000):
        self.llm = llm
        self.registry = registry
        self.executor = executor
        self.timezone = timezone
        self.max_rounds = max_rounds
        self.history_limit = history_limit
        self.max_result_chars = max_result_chars

    # --- entry points ---------------------------------------------------------------

    def handle_message(self, conversation_id: int | None, text: str) -> Iterator[Event]:
        text = memory.clean_user_text(text)
        conv = memory.get_or_create(conversation_id, text)
        yield {"type": "conversation", "conversation": conv.to_dict()}

        if conv.pending_actions:
            if YES.match(text):
                yield from self._close_pending(conv, approved=True)
                memory.add_message(conv, "user", text)
                yield from self._loop(conv)
                return
            reason = ("The user declined. Nothing was changed." if NO.match(text)
                      else "The user did not confirm and sent a new message instead. Nothing was changed.")
            yield from self._close_pending(conv, approved=False, reason=reason)

        memory.add_message(conv, "user", text)
        yield from self._loop(conv)

    def resolve_confirmation(self, conversation_id: int, approve: bool) -> Iterator[Event]:
        conv = get_session().get(Conversation, conversation_id)
        if conv is None:
            yield {"type": "error", "kind": "not_found", "message": "Conversation not found."}
            return
        yield {"type": "conversation", "conversation": conv.to_dict()}
        if not conv.pending_actions:
            yield {"type": "error", "kind": "no_pending", "message": "There is nothing waiting for confirmation."}
            return
        yield from self._resolve(conv, approve)

    # --- internals ------------------------------------------------------------------

    def _resolve(self, conv: Conversation, approve: bool) -> Iterator[Event]:
        if approve:
            yield from self._close_pending(conv, approved=True)
        else:
            yield from self._close_pending(conv, approved=False, reason="The user declined. Nothing was changed.")
        yield from self._loop(conv)

    def _close_pending(self, conv: Conversation, approved: bool, reason: str = "") -> Iterator[Event]:
        session = get_session()
        for action in list(conv.pending_actions):
            if approved:
                tool = self.registry.get(action.tool_name)
                yield {"type": "status", "stage": "calling", "text": tool.activity if tool else "Running"}
                result = self.executor.execute(action.tool_name, action.arguments, conv.id)
            else:
                result = ToolResult(name=action.tool_name, ok=False, error=reason)
                result.extra["cancelled"] = True
            memory.add_message(conv, "tool", result.for_llm(self.max_result_chars),
                               tool_call_id=action.tool_call_id, tool_name=action.tool_name)
            yield {"type": "tool_result", "id": action.tool_call_id, "cancelled": not approved, **result.for_ui()}
            session.delete(action)
        session.commit()
        session.refresh(conv)

    def _ask_llm(self, conv: Conversation) -> LLMTurn:
        messages = memory.build_llm_messages(conv, self.timezone, self.history_limit)
        try:
            return self.llm.chat(messages, self.registry.schemas())
        except LLMError as exc:
            if exc.kind != "invalid_tool_call":
                raise
            log.info("Retrying after a malformed tool call from the model")
            messages.append({"role": "system", "content": "Your previous tool call was malformed. Call the "
                             "tool again with arguments that exactly match its JSON schema."})
            return self.llm.chat(messages, self.registry.schemas())

    def _loop(self, conv: Conversation) -> Iterator[Event]:
        yield {"type": "status", "stage": "thinking", "text": "Understanding request"}
        for _round in range(self.max_rounds):
            try:
                turn = self._ask_llm(conv)
            except LLMError as exc:
                yield {"type": "error", "kind": exc.kind, "message": exc.message}
                return

            if not turn.tool_calls:
                msg = memory.add_message(conv, "assistant", turn.content.strip())
                yield {"type": "message", "content": msg.content, "message_id": msg.id}
                yield {"type": "done"}
                return

            stored_calls = [{"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}
                            for c in turn.tool_calls]
            memory.add_message(conv, "assistant", turn.content, tool_calls=stored_calls)

            pending: list[PendingAction] = []
            for call in turn.tool_calls:
                tool = self.registry.get(call.name)
                yield {"type": "status", "stage": "selecting",
                       "text": f"Selecting {tool.label.lower()} tool" if tool else f"Model asked for '{call.name}'"}
                args, error = self._parse_and_validate(call.name, call.arguments)
                yield {"type": "tool_call", "id": call.id, "name": call.name,
                       "label": tool.label if tool else call.name,
                       "category": tool.category if tool else "unknown",
                       "arguments": args if args is not None else {"raw": call.arguments[:500]}}
                if error:
                    result = ToolResult(name=call.name, ok=False, error=error)
                    self._save_result(conv, call.id, result)
                    yield {"type": "tool_result", "id": call.id, **result.for_ui()}
                    continue

                if tool.requires_confirmation:
                    try:
                        summary = tool.preview(**args) if tool.preview else f"Run {tool.label}"
                    except ToolError as exc:  # target missing: report instead of asking to confirm
                        result = ToolResult(name=call.name, ok=False, error=str(exc))
                        self._save_result(conv, call.id, result)
                        yield {"type": "tool_result", "id": call.id, **result.for_ui()}
                        continue
                    pending.append(PendingAction(conversation_id=conv.id, tool_call_id=call.id,
                                                 tool_name=call.name, arguments_json=json.dumps(args),
                                                 summary=summary))
                    continue

                yield {"type": "status", "stage": "calling", "text": tool.activity}
                result = self.executor.execute(call.name, args, conv.id)
                self._save_result(conv, call.id, result)
                yield {"type": "tool_result", "id": call.id, **result.for_ui()}

            if pending:
                session = get_session()
                session.add_all(pending)
                session.commit()
                yield {"type": "confirmation", "actions": [
                    {"id": p.tool_call_id, "tool": p.tool_name, "label": self.registry.get(p.tool_name).label,
                     "summary": p.summary, "arguments": p.arguments} for p in pending]}
                yield {"type": "done", "awaiting_confirmation": True}
                return
            yield {"type": "status", "stage": "processing", "text": "Processing results"}

        msg = memory.add_message(conv, "assistant", "I stopped because this request needed too many tool steps. "
                                 "Could you break it into smaller requests?")
        yield {"type": "message", "content": msg.content, "message_id": msg.id}
        yield {"type": "done"}

    def _parse_and_validate(self, name: str, raw: str) -> tuple[dict | None, str | None]:
        if not self.registry.is_allowed(name):
            return None, f"Tool '{name}' does not exist or is not allowed. Use only the provided tools."
        try:
            args = json.loads(raw) if raw and raw.strip() else {}
        except (ValueError, TypeError):
            return None, "The tool arguments were not valid JSON."
        try:
            return self.registry.validate(name, args), None
        except ValidationError as exc:
            return (args if isinstance(args, dict) else None), f"Invalid arguments: {exc}"

    def _save_result(self, conv: Conversation, call_id: str, result: ToolResult) -> None:
        memory.add_message(conv, "tool", result.for_llm(self.max_result_chars), tool_call_id=call_id,
                           tool_name=result.name)
