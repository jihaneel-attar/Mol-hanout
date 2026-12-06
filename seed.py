"""Load demo data matching the wireframes into an EMPTY database: `python seed.py`."""
from server.config import Config
from server.db import connect, init_schema, transaction

CUSTOMERS = [  # name, [(kind, cents)]
    ("فاطمة", [("debt", 62000)]),
    ("سعيد", [("debt", 30000)]),
    ("يوسف", [("debt", 15000), ("payment", 3000)]),
    ("حسن", [("debt", 4500)]),
]

PRODUCTS = [  # name, sale, purchase, stock, low threshold, reorder qty
    ("حليب 1 لتر", 750, 650, 4, 5, 24),
    ("سكر 1 كلغ", 1000, 850, 3, 5, 20),
    ("زبادي", 300, 220, 12, 6, 30),
    ("زيت 1 لتر", 1900, 1650, 24, 5, 12),
    ("شاي 200 غ", 1600, 1300, 18, 5, 12),
]

SALES_TODAY = [("شاي 200 غ", 40), ("زيت 1 لتر", 48), ("سكر 1 كلغ", 68)]  # = 342 DH profit


def main() -> None:
    conn = connect(Config.from_env().database_path)
    init_schema(conn)
    if conn.execute("SELECT EXISTS(SELECT 1 FROM customers) OR EXISTS(SELECT 1 FROM products)").fetchone()[0]:
        print("Database is not empty; nothing seeded.")
        return
    with transaction(conn):
        for name, lines in CUSTOMERS:
            cid = conn.execute("INSERT INTO customers (name) VALUES (?)", (name,)).lastrowid
            for kind, cents in lines:
                conn.execute(
                    "INSERT INTO ledger (customer_id, kind, amount_cents) VALUES (?, ?, ?)", (cid, kind, cents)
                )
        for row in PRODUCTS:
            conn.execute(
                """INSERT INTO products (name, sale_price_cents, purchase_price_cents, stock,
                                         low_stock_threshold, reorder_qty) VALUES (?, ?, ?, ?, ?, ?)""",
                row,
            )
        for name, qty in SALES_TODAY:
            conn.execute(
                """INSERT INTO sales (product_id, qty, unit_price_cents, unit_cost_cents)
                   SELECT id, ?, sale_price_cents, purchase_price_cents FROM products WHERE name = ?""",
                (qty, name),
            )
    print("Demo data loaded.")


if __name__ == "__main__":
    main()
