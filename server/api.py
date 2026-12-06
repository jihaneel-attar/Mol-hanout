"""JSON API used by the single-page frontend.

Every route:
  * is rate limited (read_endpoint / write_endpoint),
  * validates and sanitizes its input with server.validators,
  * talks to SQLite only through constant SQL with `?` parameters.
"""
from __future__ import annotations

import sqlite3
from urllib.parse import quote

from flask import Blueprint, current_app, jsonify, request

from .db import get_db, transaction
from .security import read_endpoint, write_endpoint
from .validators import (
    ValidationError,
    escape_like,
    require_json_object,
    validate_amount_cents,
    validate_id,
    validate_items,
    validate_name,
    validate_price_cents,
    validate_qty,
    validate_search,
)

bp = Blueprint("api", __name__, url_prefix="/api")

LIST_LIMIT = 200


class ApiError(Exception):
    def __init__(self, status: int, message: str, field: str | None = None):
        super().__init__(message)
        self.status, self.message, self.field = status, message, field


def _body(allowed: set[str], required: set[str] | None = None) -> dict:
    return require_json_object(request.get_json(silent=True), allowed, allowed if required is None else required)


def _search_pattern() -> str:
    return "%" + escape_like(validate_search(request.args.get("q"))) + "%"


# --------------------------------------------------------------------- queries

_BALANCE_SQL = """
    SELECT COALESCE(SUM(CASE kind WHEN 'debt' THEN amount_cents ELSE -amount_cents END), 0)
    FROM ledger WHERE customer_id = ?
"""


def _customer_or_404(conn: sqlite3.Connection, customer_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT id, name FROM customers WHERE id = ?", (validate_id(customer_id),)).fetchone()
    if row is None:
        raise ApiError(404, "الزبون غير موجود")
    return row


def _balance(conn: sqlite3.Connection, customer_id: int) -> int:
    return conn.execute(_BALANCE_SQL, (customer_id,)).fetchone()[0]


_PRODUCT_SQL = """
    SELECT id, name, sale_price_cents, purchase_price_cents, stock,
           (stock <= low_stock_threshold) AS is_low
    FROM products WHERE id = ?
"""


def _product_json(row: sqlite3.Row, with_cost: bool = False) -> dict:
    data = {
        "id": row["id"],
        "name": row["name"],
        "sale_price_cents": row["sale_price_cents"],
        "stock": row["stock"],
        "is_low": bool(row["is_low"]),
    }
    if with_cost:
        data["purchase_price_cents"] = row["purchase_price_cents"]
    return data


def _product_or_404(conn: sqlite3.Connection, product_id: int) -> sqlite3.Row:
    row = conn.execute(_PRODUCT_SQL, (validate_id(product_id),)).fetchone()
    if row is None:
        raise ApiError(404, "المنتج غير موجود")
    return row


_LOW_STOCK_SQL = """
    SELECT id, name, stock, reorder_qty FROM products
    WHERE stock <= low_stock_threshold ORDER BY stock ASC, name LIMIT ?
"""

# ------------------------------------------------------------------- dashboard


@bp.get("/dashboard")
@read_endpoint
def dashboard():
    conn = get_db()
    profit = conn.execute(
        """
        SELECT COALESCE(SUM(qty * (unit_price_cents - unit_cost_cents)), 0)
        FROM sales WHERE date(created_at) = date('now', 'localtime')
        """
    ).fetchone()[0]
    low = conn.execute("SELECT COUNT(*) FROM products WHERE stock <= low_stock_threshold").fetchone()[0]
    return jsonify(
        shop_name=current_app.config["APP"].shop_name,
        today_profit_cents=profit,
        low_stock_count=low,
    )


# ------------------------------------------------------------------- customers


@bp.get("/customers")
@read_endpoint
def list_customers():
    rows = get_db().execute(
        """
        SELECT c.id, c.name,
               COALESCE(SUM(CASE l.kind WHEN 'debt' THEN l.amount_cents ELSE -l.amount_cents END), 0)
                   AS balance_cents
        FROM customers c LEFT JOIN ledger l ON l.customer_id = c.id
        WHERE c.name LIKE ? ESCAPE '\\'
        GROUP BY c.id
        ORDER BY balance_cents DESC, c.name
        LIMIT ?
        """,
        (_search_pattern(), LIST_LIMIT),
    ).fetchall()
    return jsonify([dict(r) for r in rows])


@bp.post("/customers")
@write_endpoint
def create_customer():
    name = validate_name(_body({"name"})["name"])
    conn = get_db()
    try:
        with transaction(conn):
            cur = conn.execute("INSERT INTO customers (name) VALUES (?)", (name,))
    except sqlite3.IntegrityError:
        raise ApiError(409, "يوجد زبون بنفس الاسم", "name")
    return jsonify(id=cur.lastrowid, name=name, balance_cents=0), 201


@bp.get("/customers/<int:customer_id>")
@read_endpoint
def get_customer(customer_id: int):
    conn = get_db()
    customer = _customer_or_404(conn, customer_id)
    last = conn.execute(
        """
        SELECT amount_cents, created_at FROM ledger
        WHERE customer_id = ? AND kind = 'payment'
        ORDER BY created_at DESC, id DESC LIMIT 1
        """,
        (customer["id"],),
    ).fetchone()
    return jsonify(
        id=customer["id"],
        name=customer["name"],
        balance_cents=_balance(conn, customer["id"]),
        last_payment=None if last is None else {"amount_cents": last["amount_cents"], "date": last["created_at"]},
    )


def _add_ledger_line(customer_id: int, kind: str):
    amount = validate_amount_cents(_body({"amount_cents"})["amount_cents"])
    conn = get_db()
    with transaction(conn):
        customer = _customer_or_404(conn, customer_id)
        balance = _balance(conn, customer["id"])
        if kind == "payment" and amount > balance:
            raise ApiError(422, "المبلغ المدفوع أكبر من الدين", "amount_cents")
        conn.execute(
            "INSERT INTO ledger (customer_id, kind, amount_cents) VALUES (?, ?, ?)",
            (customer["id"], kind, amount),
        )
        new_balance = _balance(conn, customer["id"])
    return jsonify(balance_cents=new_balance), 201


@bp.post("/customers/<int:customer_id>/debts")
@write_endpoint
def add_debt(customer_id: int):
    return _add_ledger_line(customer_id, "debt")


@bp.post("/customers/<int:customer_id>/payments")
@write_endpoint
def add_payment(customer_id: int):
    return _add_ledger_line(customer_id, "payment")


# -------------------------------------------------------------------- products


@bp.get("/products")
@read_endpoint
def list_products():
    rows = get_db().execute(
        """
        SELECT id, name, sale_price_cents, purchase_price_cents, stock,
               (stock <= low_stock_threshold) AS is_low
        FROM products
        WHERE name LIKE ? ESCAPE '\\'
        ORDER BY is_low DESC, name
        LIMIT ?
        """,
        (_search_pattern(), LIST_LIMIT),
    ).fetchall()
    return jsonify([_product_json(r) for r in rows])


@bp.get("/products/<int:product_id>")
@read_endpoint
def get_product(product_id: int):
    return jsonify(_product_json(_product_or_404(get_db(), product_id), with_cost=True))


@bp.patch("/products/<int:product_id>/price")
@write_endpoint
def set_price(product_id: int):
    price = validate_price_cents(_body({"sale_price_cents"})["sale_price_cents"])
    conn = get_db()
    with transaction(conn):
        product = _product_or_404(conn, product_id)
        conn.execute("UPDATE products SET sale_price_cents = ? WHERE id = ?", (price, product["id"]))
        row = conn.execute(_PRODUCT_SQL, (product["id"],)).fetchone()
    return jsonify(_product_json(row, with_cost=True))


@bp.post("/sales")
@write_endpoint
def record_sale():
    body = _body({"product_id", "qty"})
    product_id, qty = validate_id(body["product_id"], "product_id"), validate_qty(body["qty"])
    conn = get_db()
    with transaction(conn):
        product = conn.execute(
            "SELECT id, sale_price_cents, purchase_price_cents, stock FROM products WHERE id = ?", (product_id,)
        ).fetchone()
        if product is None:
            raise ApiError(404, "المنتج غير موجود", "product_id")
        if qty > product["stock"]:
            raise ApiError(409, "المخزون غير كافٍ", "qty")
        conn.execute(
            "INSERT INTO sales (product_id, qty, unit_price_cents, unit_cost_cents) VALUES (?, ?, ?, ?)",
            (product_id, qty, product["sale_price_cents"], product["purchase_price_cents"]),
        )
        conn.execute("UPDATE products SET stock = stock - ? WHERE id = ?", (qty, product_id))
    return jsonify(ok=True), 201


# ------------------------------------------------------- purchase list / orders


@bp.get("/purchase-list")
@read_endpoint
def purchase_list():
    rows = get_db().execute(_LOW_STOCK_SQL, (LIST_LIMIT,)).fetchall()
    return jsonify([
        {"product_id": r["id"], "name": r["name"], "stock": r["stock"], "suggested_qty": r["reorder_qty"]}
        for r in rows
    ])


def _whatsapp_url(lines: list[tuple[str, int]]) -> str:
    cfg = current_app.config["APP"]
    text = "\n".join(
        [f"السلام عليكم، طلبية {cfg.shop_name}:"] + [f"- {name} × {qty}" for name, qty in lines]
    )
    # Phone comes from validated config; the text is fully percent-encoded.
    return f"https://wa.me/{cfg.supplier_whatsapp or ''}?text={quote(text, safe='')}"


@bp.post("/orders")
@write_endpoint
def create_order():
    items = validate_items(_body({"items"})["items"], allow_zero_qty=False)
    conn = get_db()
    lines: list[tuple[str, int]] = []
    with transaction(conn):
        order_id = conn.execute("INSERT INTO orders DEFAULT VALUES").lastrowid
        for product_id, qty in items:
            row = conn.execute("SELECT name FROM products WHERE id = ?", (product_id,)).fetchone()
            if row is None:
                raise ApiError(404, "المنتج غير موجود", "items")
            conn.execute(
                "INSERT INTO order_items (order_id, product_id, qty_ordered) VALUES (?, ?, ?)",
                (order_id, product_id, qty),
            )
            lines.append((row["name"], qty))
    return jsonify(order_id=order_id, whatsapp_url=_whatsapp_url(lines)), 201


@bp.get("/orders/pending")
@read_endpoint
def pending_order():
    conn = get_db()
    order = conn.execute(
        "SELECT id FROM orders WHERE status = 'sent' ORDER BY created_at DESC, id DESC LIMIT 1"
    ).fetchone()
    if order is None:
        return jsonify(order=None)
    items = conn.execute(
        """
        SELECT oi.product_id, p.name, oi.qty_ordered
        FROM order_items oi JOIN products p ON p.id = oi.product_id
        WHERE oi.order_id = ? ORDER BY p.name
        """,
        (order["id"],),
    ).fetchall()
    return jsonify(order={"id": order["id"], "items": [dict(r) for r in items]})


@bp.post("/orders/<int:order_id>/receive")
@write_endpoint
def receive_order(order_id: int):
    order_id = validate_id(order_id)
    items = validate_items(_body({"items"})["items"], allow_zero_qty=True)
    conn = get_db()
    with transaction(conn):
        order = conn.execute("SELECT status FROM orders WHERE id = ?", (order_id,)).fetchone()
        if order is None:
            raise ApiError(404, "الطلبية غير موجودة")
        if order["status"] != "sent":
            raise ApiError(409, "تم استلام هذه الطلبية من قبل")
        ordered = {
            r["product_id"]
            for r in conn.execute("SELECT product_id FROM order_items WHERE order_id = ?", (order_id,))
        }
        if {pid for pid, _ in items} != ordered:
            raise ApiError(400, "المنتجات لا تطابق الطلبية", "items")
        for product_id, qty in items:
            conn.execute(
                "UPDATE order_items SET qty_received = ? WHERE order_id = ? AND product_id = ?",
                (qty, order_id, product_id),
            )
            conn.execute("UPDATE products SET stock = stock + ? WHERE id = ?", (qty, product_id))
        conn.execute(
            "UPDATE orders SET status = 'received', received_at = datetime('now', 'localtime') WHERE id = ?",
            (order_id,),
        )
    return jsonify(added_units=sum(q for _, q in items))


# ------------------------------------------------------------------ error JSON


def _err(status: int, message: str, field: str | None = None):
    payload = {"error": {"message": message}}
    if field:
        payload["error"]["field"] = field
    return jsonify(payload), status


@bp.errorhandler(ValidationError)
def _on_validation(e: ValidationError):
    return _err(400, e.message, e.field)


@bp.errorhandler(ApiError)
def _on_api_error(e: ApiError):
    return _err(e.status, e.message, e.field)
