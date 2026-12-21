"""Tool definitions, the allowlist the LLM may call, and strict argument validation."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable


class ValidationError(Exception):
    pass


@dataclass
class Tool:
    name: str
    func: Callable[..., Any]
    description: str
    parameters: dict  # JSON-schema object: {"properties": {...}, "required": [...]}
    category: str
    label: str
    activity: str  # what the UI shows while it runs, e.g. "Calling Open-Meteo weather API"
    requires_confirmation: bool = False
    # For confirmation tools: returns a human sentence describing the action,
    # or raises ToolError when the target does not exist.
    preview: Callable[..., str] | None = None

    def schema(self) -> dict:
        params = {
            "type": "object",
            "properties": self.parameters.get("properties", {}),
            "required": self.parameters.get("required", []),
        }
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": params},
        }


@dataclass
class ToolRegistry:
    tools: dict[str, Tool] = field(default_factory=dict)

    def register(self, tool: Tool) -> None:
        if tool.name in self.tools:
            raise ValueError(f"Duplicate tool name: {tool.name}")
        self.tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self.tools.get(name)

    def is_allowed(self, name: str) -> bool:
        return name in self.tools

    def schemas(self) -> list[dict]:
        return [t.schema() for t in self.tools.values()]

    def validate(self, name: str, args: Any) -> dict:
        tool = self.get(name)
        if tool is None:
            raise ValidationError(f"Unknown tool '{name}'. It is not in the allowed tool list.")
        return validate_arguments(tool.parameters, args)


# --- validation -----------------------------------------------------------------

def validate_arguments(schema: dict, args: Any) -> dict:
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise ValidationError("Tool arguments must be a JSON object.")
    props: dict = schema.get("properties", {})
    required: list = schema.get("required", [])

    unknown = sorted(set(args) - set(props))
    if unknown:
        raise ValidationError(f"Unexpected argument(s): {', '.join(unknown)}.")

    cleaned: dict = {}
    for key, spec in props.items():
        value = args.get(key)
        if value is None or (isinstance(value, str) and not value.strip() and key not in required):
            if key in required:
                raise ValidationError(f"Missing required argument '{key}'.")
            continue
        cleaned[key] = _coerce(key, value, spec)
    for key in required:
        if key not in cleaned:
            raise ValidationError(f"Missing required argument '{key}'.")
    return cleaned


def _coerce(key: str, value: Any, spec: dict) -> Any:
    kind = spec.get("type")
    if kind == "string":
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise ValidationError(f"Argument '{key}' must be text.")
        text = str(value).strip()
        if not text:
            raise ValidationError(f"Argument '{key}' must not be empty.")
        max_len = spec.get("maxLength", 2000)
        if len(text) > max_len:
            raise ValidationError(f"Argument '{key}' is too long (max {max_len} characters).")
        if "enum" in spec:
            match = next((e for e in spec["enum"] if e.lower() == text.lower()), None)
            if match is None:
                raise ValidationError(f"Argument '{key}' must be one of: {', '.join(spec['enum'])}.")
            text = match
        return text

    if kind in ("integer", "number"):
        if isinstance(value, bool):
            raise ValidationError(f"Argument '{key}' must be a number.")
        if isinstance(value, str):
            try:
                value = float(value.strip().replace(",", ""))
            except ValueError as exc:
                raise ValidationError(f"Argument '{key}' must be a number.") from exc
        if not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValidationError(f"Argument '{key}' must be a number.")
        if kind == "integer":
            if float(value) != int(value):
                raise ValidationError(f"Argument '{key}' must be a whole number.")
            value = int(value)
        if "minimum" in spec and value < spec["minimum"]:
            raise ValidationError(f"Argument '{key}' must be at least {spec['minimum']}.")
        if "maximum" in spec and value > spec["maximum"]:
            raise ValidationError(f"Argument '{key}' must be at most {spec['maximum']}.")
        return value

    if kind == "boolean":
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            return value.strip().lower() == "true"
        raise ValidationError(f"Argument '{key}' must be true or false.")

    raise ValidationError(f"Argument '{key}' has an unsupported type.")


def build_default_registry() -> ToolRegistry:
    from tools import calculator, currency, datetime_tools, notes, reminders, tasks, weather, web_search

    registry = ToolRegistry()
    for module in (calculator, weather, tasks, reminders, currency, datetime_tools, notes, web_search):
        for tool in module.TOOLS:
            registry.register(tool)
    return registry
