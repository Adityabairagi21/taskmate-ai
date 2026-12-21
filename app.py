"""TaskMate AI - Flask application factory and entry point."""
from __future__ import annotations

import logging
import os

from flask import Flask, jsonify, request

from ai.llm_client import GroqClient
from ai.tool_executor import ToolExecutor
from ai.tool_registry import build_default_registry
from config import Config, set_config
from database.db import init_db, remove_session
from routes import chat, dashboard, history
from routes.rate_limit import RateLimiter


def create_app(config: Config | None = None, llm_factory=None) -> Flask:
    config = config or Config()
    set_config(config)

    app = Flask(__name__)
    app.config.from_object(config)
    app.config["JSON_SORT_KEYS"] = False
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024

    init_db(config.DATABASE_URL)

    registry = build_default_registry()
    app.extensions["tool_registry"] = registry
    app.extensions["tool_executor"] = ToolExecutor(registry)
    app.extensions["rate_limiter"] = RateLimiter(config.RATE_LIMIT_PER_MINUTE)
    app.extensions["llm_factory"] = llm_factory or (
        lambda model: GroqClient(config.GROQ_API_KEY, model, timeout=config.LLM_TIMEOUT,
                                 temperature=config.LLM_TEMPERATURE, max_tokens=config.LLM_MAX_TOKENS)
    )

    for bp in (chat.bp, history.bp, dashboard.bp):
        app.register_blueprint(bp)

    app.teardown_appcontext(remove_session)

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        return resp

    @app.errorhandler(404)
    def not_found(_e):
        if request.path.startswith("/api/"):
            return jsonify(error="Not found."), 404
        return "<h1>404</h1><p>Page not found. <a href='/'>Back to TaskMate AI</a></p>", 404

    @app.errorhandler(413)
    def too_large(_e):
        return jsonify(error="Request is too large."), 413

    @app.errorhandler(500)
    def server_error(_e):
        return jsonify(error="Internal server error."), 500

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    application = create_app()
    if not application.config["GROQ_API_KEY"]:
        logging.warning("GROQ_API_KEY is not set: the chat will show a setup message until you add it to .env")
    application.run(host="127.0.0.1", port=int(os.getenv("PORT", 5000)), debug=False, threaded=True)
