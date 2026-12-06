"""Server-side input sanitization and validation (authoritative).

The browser runs the same rules (client/js/validate.js) for fast feedback, but
the server never trusts it: every value that reaches the database passes
through one of the functions below first.

Approach (OWASP Input Validation Cheat Sheet):
  * sanitize  - Unicode-normalize, drop control/invisible/bidi-override
                characters, collapse whitespace, trim;
  * validate  - allowlist of characters, length limits, strict types and
                numeric ranges; anything else is rejected, never "fixed".
  * reject unknown fields in JSON bodies (no mass assignment).
"""
from __future__ import annotations

import unicodedata
from typing import Any

# Limits shared with client/js/validate.js - keep both files in sync.
NAME_MAX = 60
SEARCH_MAX = 40
AMOUNT_MAX_CENTS = 10_000_000      # 100 000 DH per operation
PRICE_MAX_CENTS = 1_000_000        # 10 000 DH per unit
QTY_MAX = 10_000
ORDER_ITEMS_MAX = 200
ID_MAX = 2**31 - 1

_ALLOWED_PUNCT = set(" .-'()/")


class ValidationError(ValueError):
    """Bad input. `field` names the offending field; `message` is user-facing (Arabic)."""

    def __init__(self, field: str, message: str):
        super().__init__(f"{field}: {message}")
        self.field = field
        self.message = message


def sanitize_text(value: Any, field: str, max_len: int) -> str:
    """Normalize a free-text value and strip characters that are never legitimate."""
    if not isinstance(value, str):
        raise ValidationError(field, "قيمة غير صالحة")
    if len(value) > max_len * 4:  # cheap guard before doing any work on huge input
        raise ValidationError(field, "النص طويل جدا")
    text = unicodedata.normalize("NFKC", value)
    # Cc = control chars, Cf = invisible format chars (incl. bidi overrides U+202E...),
    # Co/Cs/Cn = private-use, surrogates, unassigned.
    text = "".join(
        " " if ch.isspace() else ch
        for ch in text
        if ch.isspace() or unicodedata.category(ch) not in {"Cc", "Cf", "Co", "Cs", "Cn"}
    )
    text = " ".join(text.split())
    if len(text) > max_len:
        raise ValidationError(field, "النص طويل جدا")
    return text


def _is_allowed_char(ch: str) -> bool:
    cat = unicodedata.category(ch)
    # Letters (any script, incl. Arabic), combining marks (Arabic diacritics), digits.
    return cat[0] in {"L", "M"} or cat == "Nd" or ch in _ALLOWED_PUNCT


def validate_name(value: Any, field: str = "name") -> str:
    """A customer or product name: letters, digits, spaces and . - ' ( ) /"""
    text = sanitize_text(value, field, NAME_MAX)
    if not text:
        raise ValidationError(field, "الاسم مطلوب")
    if not all(_is_allowed_char(ch) for ch in text):
        raise ValidationError(field, "الاسم يحتوي على رموز غير مسموحة")
    if not any(unicodedata.category(ch)[0] == "L" for ch in text):
        raise ValidationError(field, "الاسم يجب أن يحتوي على حروف")
    return text


def validate_search(value: Any) -> str:
    """Search box text from the query string. Empty means 'no filter'."""
    if value is None:
        return ""
    text = sanitize_text(value, "q", SEARCH_MAX)
    if not all(_is_allowed_char(ch) for ch in text):
        raise ValidationError("q", "البحث يحتوي على رموز غير مسموحة")
    return text


def escape_like(text: str) -> str:
    """Escape LIKE wildcards so user text is matched literally (used with ESCAPE '\\')."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _strict_int(value: Any, field: str, lo: int, hi: int, message: str) -> int:
    # bool is a subclass of int in Python: reject it explicitly. Floats/strings are rejected too.
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(field, "يجب إدخال رقم صحيح")
    if not lo <= value <= hi:
        raise ValidationError(field, message)
    return value


def validate_amount_cents(value: Any, field: str = "amount_cents") -> int:
    return _strict_int(value, field, 1, AMOUNT_MAX_CENTS, "المبلغ يجب أن يكون بين 0,01 و 100000 درهم")


def validate_price_cents(value: Any, field: str = "sale_price_cents") -> int:
    return _strict_int(value, field, 1, PRICE_MAX_CENTS, "السعر يجب أن يكون بين 0,01 و 10000 درهم")


def validate_qty(value: Any, field: str = "qty", allow_zero: bool = False) -> int:
    lo = 0 if allow_zero else 1
    return _strict_int(value, field, lo, QTY_MAX, f"الكمية يجب أن تكون بين {lo} و {QTY_MAX}")


def validate_id(value: Any, field: str = "id") -> int:
    return _strict_int(value, field, 1, ID_MAX, "معرّف غير صالح")


def require_json_object(body: Any, allowed: set[str], required: set[str]) -> dict:
    """The body must be a JSON object with exactly the expected keys."""
    if not isinstance(body, dict):
        raise ValidationError("body", "طلب غير صالح")
    unknown = set(body) - allowed
    if unknown:
        raise ValidationError(sorted(unknown)[0], "حقل غير متوقع")
    missing = required - set(body)
    if missing:
        raise ValidationError(sorted(missing)[0], "حقل مطلوب")
    return body


def validate_items(value: Any, allow_zero_qty: bool) -> list[tuple[int, int]]:
    """A list of {product_id, qty}, product ids unique."""
    if not isinstance(value, list) or not value:
        raise ValidationError("items", "القائمة فارغة")
    if len(value) > ORDER_ITEMS_MAX:
        raise ValidationError("items", "عدد المنتجات كبير جدا")
    seen: set[int] = set()
    items: list[tuple[int, int]] = []
    for i, raw in enumerate(value):
        item = require_json_object(raw, {"product_id", "qty"}, {"product_id", "qty"})
        pid = validate_id(item["product_id"], f"items[{i}].product_id")
        if pid in seen:
            raise ValidationError(f"items[{i}].product_id", "منتج مكرر")
        seen.add(pid)
        items.append((pid, validate_qty(item["qty"], f"items[{i}].qty", allow_zero=allow_zero_qty)))
    return items
