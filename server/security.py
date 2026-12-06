"""Cross-cutting HTTP security: rate limiting, request checks, response headers."""
from __future__ import annotations

from typing import Callable
from urllib.parse import urlsplit

from flask import Flask, current_app, jsonify, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)

# Endpoints registered through read_endpoint/write_endpoint. The test suite
# asserts that every /api/ route is in here, so no endpoint ships without a limit.
RATE_LIMITED_ENDPOINTS: set[str] = set()


def _read_limit() -> str:
    return current_app.config["APP"].rate_limit_read


def _write_limit() -> str:
    return current_app.config["APP"].rate_limit_write


def _register(limit_provider: Callable[[], str], scope: str):
    def decorator(fn):
        RATE_LIMITED_ENDPOINTS.add(fn.__name__)
        # A shared scope means "all writes together" per client, so an attacker
        # cannot multiply their budget by spreading requests over endpoints.
        return limiter.shared_limit(limit_provider, scope=scope)(fn)
    return decorator


read_endpoint = _register(_read_limit, "api-read")
write_endpoint = _register(_write_limit, "api-write")


CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self' data:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])

_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _same_origin(origin: str) -> bool:
    parts = urlsplit(origin)
    return f"{parts.scheme}://{parts.netloc}" == request.host_url.rstrip("/")


def _error(status: int, message: str, field: str | None = None):
    payload = {"error": {"message": message}}
    if field:
        payload["error"]["field"] = field
    return jsonify(payload), status


def init_app(app: Flask) -> None:
    cfg = app.config["APP"]
    app.config["RATELIMIT_STORAGE_URI"] = cfg.ratelimit_storage_uri
    app.config["RATELIMIT_DEFAULT"] = cfg.rate_limit_default  # also covers static files and error pages
    app.config["RATELIMIT_HEADERS_ENABLED"] = True
    limiter.init_app(app)

    @app.before_request
    def guard_api_writes():
        if not request.path.startswith("/api/") or request.method not in _UNSAFE_METHODS:
            return None
        # JSON-only API: a cross-site HTML form cannot send application/json,
        # and cross-origin fetch() with JSON triggers a CORS preflight we never allow.
        if not request.is_json:
            return _error(415, "نوع المحتوى يجب أن يكون JSON")
        origin = request.headers.get("Origin")
        if origin is not None and not _same_origin(origin):
            return _error(403, "مصدر الطلب غير مسموح")
        return None

    @app.after_request
    def security_headers(response):
        h = response.headers
        h["Content-Security-Policy"] = CSP
        h["X-Content-Type-Options"] = "nosniff"
        h["X-Frame-Options"] = "DENY"
        h["Referrer-Policy"] = "no-referrer"
        h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
        h["Cross-Origin-Opener-Policy"] = "same-origin"
        h["Cross-Origin-Resource-Policy"] = "same-origin"
        if request.is_secure:
            h["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if request.path.startswith("/api/"):
            h["Cache-Control"] = "no-store"
        h.pop("Server", None)
        return response
