"""Runtime configuration, read only from environment variables.

Nothing secret or deployment-specific is hardcoded here: values come from the
process environment (or a local, git-ignored `.env` file loaded by python-dotenv).
See `.env.example` for the full list.
"""
from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


class ConfigError(RuntimeError):
    """Raised at startup when an environment variable is invalid."""


_RATE_RE = re.compile(r"^\d{1,6}\s*(/|per)\s*(second|minute|hour|day)$")
_PHONE_RE = re.compile(r"^\d{8,15}$")


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip()


def _env_int(name: str, default: int, lo: int, hi: int) -> int:
    raw = _env(name)
    if raw is None:
        return default
    if not raw.isdigit() or not lo <= int(raw) <= hi:
        raise ConfigError(f"{name} must be an integer between {lo} and {hi}")
    return int(raw)


def _env_bool(name: str, default: bool) -> bool:
    raw = _env(name)
    if raw is None:
        return default
    if raw.lower() not in {"0", "1", "true", "false"}:
        raise ConfigError(f"{name} must be true/false or 1/0")
    return raw.lower() in {"1", "true"}


def _env_rate(name: str, default: str) -> str:
    value = _env(name, default)
    for part in value.split(";"):
        if not _RATE_RE.match(part.strip()):
            raise ConfigError(f"{name} is not a valid rate limit (e.g. '60/minute'): {value!r}")
    return value


@dataclass(frozen=True)
class Config:
    shop_name: str
    supplier_whatsapp: str | None
    database_path: Path
    host: str
    port: int
    trust_proxy_hops: int
    ratelimit_storage_uri: str
    rate_limit_default: str
    rate_limit_read: str
    rate_limit_write: str
    max_body_bytes: int
    auto_seed: bool = False

    @staticmethod
    def from_env() -> "Config":
        phone = _env("SUPPLIER_WHATSAPP")
        if phone is not None:
            phone = re.sub(r"[\s+\-()]", "", phone)
            if not _PHONE_RE.match(phone):
                raise ConfigError("SUPPLIER_WHATSAPP must be an international number, digits only (8-15)")

        shop_name = _env("SHOP_NAME", "متجري")
        if len(shop_name) > 40:
            raise ConfigError("SHOP_NAME must be at most 40 characters")

        # Vercel sets VERCEL=1. Its filesystem is read-only except the temp dir,
        # so the database lives there (ephemeral: lost when the instance is recycled).
        on_vercel = _env("VERCEL") is not None
        default_db = Path(tempfile.gettempdir()) / "mol_hanout.db" if on_vercel else ROOT_DIR / "data" / "mol_hanout.db"
        db_path = Path(_env("DATABASE_PATH", str(default_db)))
        if not db_path.is_absolute():
            db_path = ROOT_DIR / db_path

        return Config(
            shop_name=shop_name,
            supplier_whatsapp=phone,
            database_path=db_path,
            host=_env("HOST", "127.0.0.1"),
            port=_env_int("PORT", 5000, 1, 65535),
            # Vercel's edge sets X-Forwarded-For / -Proto itself (clients can't spoof it),
            # so trust one hop there; otherwise every user would share one rate-limit bucket.
            trust_proxy_hops=_env_int("TRUST_PROXY_HOPS", 1 if on_vercel else 0, 0, 5),
            ratelimit_storage_uri=_env("RATELIMIT_STORAGE_URI", "memory://"),
            rate_limit_default=_env_rate("RATE_LIMIT_DEFAULT", "300/minute"),
            rate_limit_read=_env_rate("RATE_LIMIT_READ", "120/minute"),
            rate_limit_write=_env_rate("RATE_LIMIT_WRITE", "30/minute;300/hour"),
            max_body_bytes=_env_int("MAX_BODY_BYTES", 16 * 1024, 1024, 1024 * 1024),
            auto_seed=_env_bool("AUTO_SEED", on_vercel),
        )
