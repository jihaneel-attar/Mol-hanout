"""Flask application factory."""
from __future__ import annotations

import logging

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from . import db, security
from .api import bp as api_bp
from .config import ROOT_DIR, Config

CLIENT_DIR = ROOT_DIR / "client"

_MESSAGES = {
    400: "طلب غير صالح",
    403: "غير مسموح",
    404: "الصفحة غير موجودة",
    405: "الطريقة غير مسموحة",
    413: "الطلب كبير جدا",
    415: "نوع المحتوى غير مدعوم",
    429: "طلبات كثيرة، حاول بعد قليل",
}


def create_app(config: Config | None = None) -> Flask:
    cfg = config or Config.from_env()
    app = Flask(__name__, static_folder=str(CLIENT_DIR), static_url_path="/static")
    app.config.update(
        APP=cfg,
        MAX_CONTENT_LENGTH=cfg.max_body_bytes,
        JSON_SORT_KEYS=False,
        PROPAGATE_EXCEPTIONS=False,
    )
    if cfg.trust_proxy_hops:
        # Only when deployed behind N known reverse proxies; otherwise X-Forwarded-For
        # would let any client pick its own rate-limit key.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=cfg.trust_proxy_hops, x_proto=cfg.trust_proxy_hops)

    db.init_app(app)
    security.init_app(app)
    app.register_blueprint(api_bp)

    @app.get("/")
    def index():
        return send_from_directory(CLIENT_DIR, "index.html")

    @app.errorhandler(HTTPException)
    def on_http_error(e: HTTPException):
        message = _MESSAGES.get(e.code or 500, "خطأ")
        if request.path.startswith("/api/"):
            return jsonify(error={"message": message}), e.code
        return message, e.code, {"Content-Type": "text/plain; charset=utf-8"}

    @app.errorhandler(Exception)
    def on_unexpected(e: Exception):
        # Log the details server-side; never leak stack traces or SQL to the client.
        logging.getLogger("mol_hanout").exception("Unhandled error on %s %s", request.method, request.path)
        return jsonify(error={"message": "خطأ في الخادم"}), 500

    return app
