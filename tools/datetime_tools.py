"""Date and time utilities (IST by default)."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ai.tool_registry import Tool
from config import cfg
from tools.common import ToolError, now_local, parse_date

TZ_ALIASES = {"IST": "Asia/Kolkata", "INDIA": "Asia/Kolkata", "UTC": "UTC", "GMT": "UTC",
              "EST": "America/New_York", "PST": "America/Los_Angeles", "BST": "Europe/London",
              "CET": "Europe/Paris", "JST": "Asia/Tokyo", "GST": "Asia/Dubai"}


def _zone(name: str | None) -> ZoneInfo:
    key = (name or cfg().TIMEZONE).strip()
    key = TZ_ALIASES.get(key.upper(), key)
    try:
        return ZoneInfo(key)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ToolError(f"Unknown timezone '{name}'. Use names like Asia/Kolkata, Europe/London or UTC.") from exc


def get_current_datetime(timezone: str | None = None) -> dict:
    zone = _zone(timezone)
    now = datetime.now(zone)
    return {
        "timezone": str(zone),
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H:%M:%S"),
        "time_12h": now.strftime("%I:%M %p"),
        "weekday": now.strftime("%A"),
        "utc_offset": now.strftime("%z")[:3] + ":" + now.strftime("%z")[3:],
        "iso": now.isoformat(timespec="seconds"),
    }


def date_difference(start_date: str, end_date: str) -> dict:
    start, end = parse_date(start_date, "start date"), parse_date(end_date, "end date")
    days = (end - start).days
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if (days >= 0 and end.day < start.day) or (days < 0 and end.day > start.day):
        months += -1 if days >= 0 else 1
    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "days": days,
        "weeks": round(days / 7, 2),
        "whole_weeks_and_days": f"{abs(days) // 7} weeks {abs(days) % 7} days",
        "whole_months": months,
        "years": round(days / 365.2425, 2),
    }


def get_weekday(date: str) -> dict:
    day = parse_date(date)
    return {"date": day.isoformat(), "weekday": day.strftime("%A"),
            "week_of_year": day.isocalendar().week, "day_of_year": day.timetuple().tm_yday}


def days_until(date: str) -> dict:
    target = parse_date(date)
    today = now_local().date()
    delta = (target - today).days
    return {
        "today": today.isoformat(),
        "target_date": target.isoformat(),
        "target_weekday": target.strftime("%A"),
        "days": delta,
        "status": "today" if delta == 0 else ("in the future" if delta > 0 else "in the past"),
    }


def add_to_date(date: str, days: int) -> dict:
    start = parse_date(date)
    try:
        result = start + timedelta(days=days)
    except OverflowError as exc:
        raise ToolError("That date is out of range.") from exc
    return {"start_date": start.isoformat(), "days_added": days,
            "result_date": result.isoformat(), "weekday": result.strftime("%A")}


_DATE = {"type": "string", "maxLength": 20, "description": "YYYY-MM-DD, or today / tomorrow / yesterday."}

TOOLS = [
    Tool(
        name="get_current_datetime",
        func=get_current_datetime,
        category="datetime",
        label="Date & time",
        activity="Reading the clock",
        description="Get the current date, time and weekday. Defaults to India Standard Time (Asia/Kolkata).",
        parameters={"properties": {"timezone": {"type": "string", "maxLength": 50,
                                                "description": "IANA name like Europe/London, or IST/UTC."}},
                    "required": []},
    ),
    Tool(
        name="date_difference",
        func=date_difference,
        category="datetime",
        label="Date difference",
        activity="Counting the days between dates",
        description="Number of days, weeks, months and years between two dates.",
        parameters={"properties": {"start_date": _DATE, "end_date": _DATE},
                    "required": ["start_date", "end_date"]},
    ),
    Tool(
        name="get_weekday",
        func=get_weekday,
        category="datetime",
        label="Weekday",
        activity="Looking up the weekday",
        description="Which day of the week a date falls on.",
        parameters={"properties": {"date": _DATE}, "required": ["date"]},
    ),
    Tool(
        name="days_until",
        func=days_until,
        category="datetime",
        label="Days until",
        activity="Counting days from today",
        description="How many days from today (IST) until a date; negative if the date has passed.",
        parameters={"properties": {"date": _DATE}, "required": ["date"]},
    ),
    Tool(
        name="add_to_date",
        func=add_to_date,
        category="datetime",
        label="Add days",
        activity="Shifting the date",
        description="Add (or with a negative number, subtract) days to a date, e.g. 'what date is 45 days from today'.",
        parameters={"properties": {"date": _DATE,
                                   "days": {"type": "integer", "minimum": -100000, "maximum": 100000}},
                    "required": ["date", "days"]},
    ),
]
