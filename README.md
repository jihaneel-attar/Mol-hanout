# Mol Lhanout · مول الحانوت

Arabic (RTL) mobile web app for a neighbourhood shop: customer debts (الديون) and
goods/stock (البضاعة). It implements the Figma file
"Mol Lhanout · Wireframes AR · Crédit + Stock", page *Prototype V2 · عربي مبسّط*
(screens A01, D01–D08, B01–B09).

- **Backend:** Python 3.11, Flask, SQLite (standard library), Flask-Limiter, Waitress
- **Frontend:** plain HTML/CSS/JavaScript ES modules with no build step and no third-party scripts

## Run it

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env      # then edit .env
.\.venv\Scripts\python seed.py   # optional demo data (only into an empty database)
.\.venv\Scripts\python run.py    # http://127.0.0.1:5000
```

Tests: `.\.venv\Scripts\python -m unittest discover -s tests -t . -v`

## Deploy on Vercel

Import the GitHub repo in Vercel. No build settings are needed: `vercel.json` sets everything.

- **Frontend:** `client/` is served as static files from Vercel's CDN (`/static/*` is rewritten to it), with the same security headers as Flask.
- **API:** `/api/*` is rewritten to `api/index.py`, which exposes the Flask app as a Python serverless function. Dependencies come from `requirements.txt`.
- **Settings:** set environment variables in *Project → Settings → Environment Variables*, for example `SHOP_NAME` and `SUPPLIER_WHATSAPP`. The `.env` file is never uploaded (see `.vercelignore`).

Vercel sets `VERCEL=1`, which switches three defaults:

| Setting | Local | On Vercel |
|---|---|---|
| `DATABASE_PATH` | `data/mol_hanout.db` | `/tmp/mol_hanout.db` (the only writable place) |
| `AUTO_SEED` | off | on: demo data is loaded when the database file doesn't exist yet |
| `TRUST_PROXY_HOPS` | 0 | 1, so rate limits use the real client IP from Vercel's edge |

**Limits of this setup, read before using it for real:**
- **`/tmp` is temporary.** Each serverless instance has its own copy of the database, and it is wiped when the instance is recycled, often within minutes or hours. Changes vanish and different visitors may see different data. This is fine for a demo; for real use, move to a hosted database such as Turso (SQLite-compatible), Neon or Vercel Postgres.
- **Rate limits are per instance** with `memory://`. For limits shared across instances, set `RATELIMIT_STORAGE_URI` to a Redis URL (for example Upstash).
- **A Vercel URL is public, and the app has no login** (see "Known gap" below). Anyone with the link can change the data.

## Screens → routes

| Figma | Route | Notes |
|---|---|---|
| A01 Accueil | `#/` | today's profit, low-stock alert |
| D01 Dettes : clients | `#/debts` | live search |
| (not in Figma) New customer | `#/debts/new` | built to match the "+ زبون جديد" button |
| D02 Fiche client | `#/debts/:id` | |
| D03–D05 Ajouter une dette | `#/debts/:id/add` | keypad → confirmation |
| D06–D08 Paiement | `#/debts/:id/pay` | can't pay more than the debt |
| B01 Produits | `#/goods` | live search |
| B02 Fiche produit | `#/goods/:id` | |
| B03–B05 Nouveau prix | `#/goods/:id/price` | cents keypad (8 + 00 = 8,00), shows the margin |
| B06–B07 Liste d'achat | `#/goods/purchase-list` | sends the order via a `wa.me` link |
| B08–B09 Réception | `#/goods/receive` | adds received quantities to stock |

`POST /api/sales` records a sale and drives "ربح اليوم" (today's profit). It has no screen yet.

## Security (OWASP)

| Requirement | Where / how |
|---|---|
| **Sanitize all user input** (forms, search, URLs) | `server/validators.py`: NFKC normalisation; control, invisible and bidi-override characters stripped; character allowlist; length limits. Search text is LIKE-escaped. URL ids must be positive integers (`<int:...>` + range check). The client mirrors this (`client/js/validate.js`) and validates hash-route params (`router.js`). Output is XSS-safe: every value is rendered with `textContent` through `client/js/dom.js`, `innerHTML` is never used, and a strict CSP is set (`script-src 'self'`, no inline script). |
| **Rate limiting on every API endpoint** | `server/security.py`: each API route is wrapped in `read_endpoint` (default 120/min) or `write_endpoint` (default 30/min and 300/h, one budget shared by all writes). A global default covers everything else. A test fails if any `/api/` route lacks a limit. Limits come from `.env`; for several workers, use Redis via `RATELIMIT_STORAGE_URI`. |
| **No hardcoded secrets: environment variables** | `server/config.py` reads everything from the environment or `.env` (git-ignored) and validates it at startup. `.env.example` documents the variables. There is no third-party API key today: WhatsApp uses a public `wa.me` link and the supplier number comes from `SUPPLIER_WHATSAPP`. |
| **Parameterized queries** | All SQL is a constant string with `?` placeholders (`server/api.py`, `server/db.py`). A test scans the server code for SQL built with f-strings, `%`, `+` or `.format`. The schema also has `CHECK` constraints. |
| **Validate on frontend and backend** | Same rules on both sides: names, amounts (integer cents, ranges), prices, quantities and search. The server re-checks everything, rejects bad types (`"100"`, `1.5` and `true` are not integers) and rejects unknown JSON fields (no mass assignment). |

Also in place:
- Writes must be JSON and same-origin (blocks cross-site form posts / CSRF).
- 16 KB body limit.
- Security headers: CSP, `X-Frame-Options`, `nosniff`, `Referrer-Policy`, COOP/CORP, HSTS on HTTPS.
- `Cache-Control: no-store` on API responses.
- Generic error messages, with no stack traces or SQL in responses.
- The app binds to `127.0.0.1` by default, uses the Waitress production server, and never enables Flask debug mode.

### ⚠ Known gap: no login yet

The design has no login screen, so the app has **no authentication**. Anyone who can reach
the server can read and change customer debts (OWASP A01 Broken Access Control). Keep
`HOST=127.0.0.1`, or put authentication in front of it (for example a reverse proxy with
login, or a PIN screen added to the app) before exposing it on a network.
