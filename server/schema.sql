-- Mol Lhanout schema. Money is stored as integer cents (centimes) to avoid
-- floating-point rounding. CHECK constraints repeat the application rules as
-- a last line of defence.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS customers (
    id          INTEGER PRIMARY KEY,
    name        TEXT    NOT NULL UNIQUE COLLATE NOCASE CHECK (length(name) BETWEEN 1 AND 60),
    created_at  TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Every debt ("دين") and payment ("دفعة") is an immutable ledger line;
-- the balance is SUM(debt) - SUM(payment).
CREATE TABLE IF NOT EXISTS ledger (
    id           INTEGER PRIMARY KEY,
    customer_id  INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    kind         TEXT    NOT NULL CHECK (kind IN ('debt', 'payment')),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    created_at   TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_ledger_customer ON ledger (customer_id, created_at);

CREATE TABLE IF NOT EXISTS products (
    id                   INTEGER PRIMARY KEY,
    name                 TEXT    NOT NULL UNIQUE COLLATE NOCASE CHECK (length(name) BETWEEN 1 AND 60),
    sale_price_cents     INTEGER NOT NULL CHECK (sale_price_cents > 0),
    purchase_price_cents INTEGER NOT NULL DEFAULT 0 CHECK (purchase_price_cents >= 0),
    stock                INTEGER NOT NULL DEFAULT 0 CHECK (stock >= 0),
    low_stock_threshold  INTEGER NOT NULL DEFAULT 5 CHECK (low_stock_threshold >= 0),
    reorder_qty          INTEGER NOT NULL DEFAULT 12 CHECK (reorder_qty > 0)
);

-- Sales feed the "today's profit" card on the home screen.
CREATE TABLE IF NOT EXISTS sales (
    id               INTEGER PRIMARY KEY,
    product_id       INTEGER NOT NULL REFERENCES products(id),
    qty              INTEGER NOT NULL CHECK (qty > 0),
    unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents > 0),
    unit_cost_cents  INTEGER NOT NULL CHECK (unit_cost_cents >= 0),
    created_at       TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_sales_created ON sales (created_at);

-- Supplier orders: sent over WhatsApp, then received into stock.
CREATE TABLE IF NOT EXISTS orders (
    id          INTEGER PRIMARY KEY,
    status      TEXT NOT NULL DEFAULT 'sent' CHECK (status IN ('sent', 'received')),
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    received_at TEXT
);

CREATE TABLE IF NOT EXISTS order_items (
    order_id     INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id   INTEGER NOT NULL REFERENCES products(id),
    qty_ordered  INTEGER NOT NULL CHECK (qty_ordered > 0),
    qty_received INTEGER CHECK (qty_received >= 0),
    PRIMARY KEY (order_id, product_id)
);
