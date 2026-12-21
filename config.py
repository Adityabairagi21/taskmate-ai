"""Application configuration, read from environment variables (.env)."""
from __future__ import annotations

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

DEFAULT_MODELS = (
    "llama-3.3-70b-versatile,"
    "openai/gpt-oss-120b,"
    "openai/gpt-oss-20b,"
    "llama-3.1-8b-instant,"
    "qwen/qwen3-32b"
)


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)
    DATABASE_URL = os.getenv(
        "DATABASE_URL", f"sqlite:///{(BASE_DIR / 'instance' / 'taskmate.db').as_posix()}"
    )

    # LLM (Groq)
    GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
    GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()
    GROQ_MODELS = [m.strip() for m in os.getenv("GROQ_MODELS", DEFAULT_MODELS).split(",") if m.strip()]
    LLM_TIMEOUT = _float("LLM_TIMEOUT", 30.0)
    LLM_TEMPERATURE = _float("LLM_TEMPERATURE", 0.2)
    LLM_MAX_TOKENS = _int("LLM_MAX_TOKENS", 1024)
    MAX_TOOL_ROUNDS = _int("MAX_TOOL_ROUNDS", 6)
    MAX_HISTORY_MESSAGES = _int("MAX_HISTORY_MESSAGES", 40)
    MAX_MESSAGE_LENGTH = _int("MAX_MESSAGE_LENGTH", 4000)
    MAX_TOOL_RESULT_CHARS = _int("MAX_TOOL_RESULT_CHARS", 6000)

    # External APIs
    HTTP_TIMEOUT = _float("HTTP_TIMEOUT", 8.0)
    EXCHANGE_API_URL = os.getenv("EXCHANGE_API_URL", "https://open.er-api.com/v6/latest").rstrip("/")
    TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "").strip()
    BRAVE_API_KEY = os.getenv("BRAVE_API_KEY", "").strip()

    # App behaviour
    TIMEZONE = os.getenv("APP_TIMEZONE", "Asia/Kolkata")
    RATE_LIMIT_PER_MINUTE = _int("RATE_LIMIT_PER_MINUTE", 20)
    TESTING = False


class TestConfig(Config):
    TESTING = True
    DATABASE_URL = "sqlite:///:memory:"
    GROQ_API_KEY = "test-key"
    RATE_LIMIT_PER_MINUTE = 1000
    TAVILY_API_KEY = ""
    BRAVE_API_KEY = ""


_active: Config = Config()


def set_config(config: Config) -> None:
    global _active
    _active = config


def cfg() -> Config:
    """The configuration of the running app (tools read settings from here)."""
    return _active
