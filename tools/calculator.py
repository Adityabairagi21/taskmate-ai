"""Calculator: a safe arithmetic evaluator (AST allowlist, never eval/exec) and percentages."""
from __future__ import annotations

import ast
import math
import operator
import re

from ai.tool_registry import Tool
from tools.common import ToolError

MAX_EXPRESSION_LENGTH = 200
MAX_EXPONENT = 1000
MAX_MAGNITUDE = 1e100

_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {
    "sqrt": math.sqrt,
    "abs": abs,
    "round": round,
    "floor": math.floor,
    "ceil": math.ceil,
    "log": math.log10,
    "ln": math.log,
}
_CONSTS = {"pi": math.pi, "e": math.e}


def _normalise(expression: str) -> str:
    expr = expression.strip()
    expr = expr.replace("×", "*").replace("÷", "/").replace("^", "**").replace("−", "-")
    expr = re.sub(r"(?<=\d),(?=\d{3}(\D|$))", "", expr)  # 1,000,000 -> 1000000
    # "15%" means 15/100 unless the % is used as a modulo between two numbers ("10 % 3")
    expr = re.sub(r"(\d+(?:\.\d+)?)\s*%(?!\s*[\d(.])", r"(\1/100)", expr)
    expr = re.sub(r"\bof\b", "*", expr, flags=re.IGNORECASE)  # "20% of 500"
    return expr


def _eval(node: ast.AST, depth: int = 0):
    if depth > 50:
        raise ToolError("Expression is nested too deeply.")
    if isinstance(node, ast.Expression):
        return _eval(node.body, depth + 1)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
        left, right = _eval(node.left, depth + 1), _eval(node.right, depth + 1)
        if isinstance(node.op, ast.Pow) and (abs(right) > MAX_EXPONENT or abs(left) > 1e6 and right > 10):
            raise ToolError("That power is too large to calculate.")
        try:
            result = _BINOPS[type(node.op)](left, right)
        except ZeroDivisionError as exc:
            raise ToolError("Division by zero is not defined.") from exc
        if isinstance(result, complex):
            raise ToolError("The result is not a real number.")
        if abs(result) > MAX_MAGNITUDE:
            raise ToolError("The result is too large.")
        return result
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval(node.operand, depth + 1))
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _FUNCS
        and not node.keywords
        and 1 <= len(node.args) <= 2
    ):
        args = [_eval(a, depth + 1) for a in node.args]
        if node.func.id == "round" and len(args) == 2:
            args[1] = int(args[1])
        elif len(args) != 1:
            raise ToolError(f"{node.func.id}() takes one number.")
        try:
            return _FUNCS[node.func.id](*args)
        except (ValueError, OverflowError) as exc:
            raise ToolError(f"{node.func.id}() is not defined for that value.") from exc
    raise ToolError(
        "Only numbers, + - * / // % ** ( ), percentages and sqrt/abs/round/floor/ceil/log/ln are allowed."
    )


def _tidy(value):
    if isinstance(value, float):
        if value.is_integer() and abs(value) < 1e15:
            return int(value)
        return round(value, 10)
    return value


def calculate(expression: str) -> dict:
    if len(expression) > MAX_EXPRESSION_LENGTH:
        raise ToolError(f"Expression is too long (max {MAX_EXPRESSION_LENGTH} characters).")
    normalised = _normalise(expression)
    try:
        tree = ast.parse(normalised, mode="eval")
    except SyntaxError as exc:
        raise ToolError(f"'{expression}' is not a valid mathematical expression.") from exc
    return {"expression": expression, "result": _tidy(_eval(tree))}


def percentage(mode: str, value: float, percent: float | None = None, other: float | None = None) -> dict:
    if mode in ("percent_of", "add_percent", "subtract_percent"):
        if percent is None:
            raise ToolError(f"Mode '{mode}' needs 'percent'.")
        part = value * percent / 100
        if mode == "percent_of":
            return {"mode": mode, "explanation": f"{percent}% of {value}", "result": _tidy(part)}
        sign = 1 if mode == "add_percent" else -1
        return {
            "mode": mode,
            "explanation": f"{value} {'+' if sign > 0 else '-'} {percent}%",
            "change": _tidy(part),
            "result": _tidy(value + sign * part),
        }
    if other is None:
        raise ToolError(f"Mode '{mode}' needs 'other'.")
    if mode == "what_percent":
        if other == 0:
            raise ToolError("The total cannot be zero.")
        return {"mode": mode, "explanation": f"{value} as a percentage of {other}",
                "result_percent": _tidy(round(value / other * 100, 6))}
    if mode == "percent_change":
        if value == 0:
            raise ToolError("Percentage change from zero is not defined.")
        change = (other - value) / abs(value) * 100
        return {"mode": mode, "explanation": f"change from {value} to {other}",
                "result_percent": _tidy(round(change, 6)), "direction": "increase" if change >= 0 else "decrease"}
    raise ToolError(f"Unknown mode '{mode}'.")


TOOLS = [
    Tool(
        name="calculate",
        func=calculate,
        category="calculator",
        label="Calculator",
        activity="Evaluating the expression safely",
        description=(
            "Evaluate an arithmetic expression exactly. Supports + - * / // % (modulo between numbers), "
            "** or ^ (power), parentheses, percentages written like '18%' or '20% of 450', and the functions "
            "sqrt, abs, round, floor, ceil, log (base 10), ln, plus constants pi and e. Use it for any math "
            "instead of calculating in your head."
        ),
        parameters={
            "properties": {
                "expression": {"type": "string", "maxLength": MAX_EXPRESSION_LENGTH,
                               "description": "The expression, e.g. '(1250 * 12) / 7' or '18% of 2500'."}
            },
            "required": ["expression"],
        },
    ),
    Tool(
        name="percentage",
        func=percentage,
        category="calculator",
        label="Percentage",
        activity="Working out the percentage",
        description=(
            "Percentage calculations. Modes: percent_of (percent% of value), add_percent (value plus percent%, "
            "e.g. GST/tip), subtract_percent (value minus percent%, e.g. discount), what_percent (value is what "
            "percent of other), percent_change (change from value to other)."
        ),
        parameters={
            "properties": {
                "mode": {"type": "string",
                         "enum": ["percent_of", "add_percent", "subtract_percent", "what_percent", "percent_change"]},
                "value": {"type": "number", "description": "The base number (or the part / the old value)."},
                "percent": {"type": "number", "description": "The percentage, for percent_of/add/subtract."},
                "other": {"type": "number", "description": "The total (what_percent) or the new value (percent_change)."},
            },
            "required": ["mode", "value"],
        },
    ),
]
