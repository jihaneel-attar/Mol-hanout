"""API + security tests. Run: .venv\\Scripts\\python -m unittest discover -s tests -v"""
from __future__ import annotations

import os
import re
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from server.app import create_app
from server.config import Config, ConfigError
from server.security import RATE_LIMITED_ENDPOINTS, limiter

ROOT = Path(__file__).resolve().parent.parent


def make_config(db: Path, **overrides) -> Config:
    base = Config(
        shop_name="متجر أحمد",
        supplier_whatsapp="212600000000",
        database_path=db,
        host="127.0.0.1",
        port=5000,
        trust_proxy_hops=0,
        ratelimit_storage_uri="memory://",
        rate_limit_default="1000/minute",
        rate_limit_read="1000/minute",
        rate_limit_write="1000/minute",
        max_body_bytes=16 * 1024,
    )
    return replace(base, **overrides)


class ApiTestCase(unittest.TestCase):
    overrides: dict = {}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = create_app(make_config(Path(self.tmp.name) / "test.db", **self.overrides))
        limiter.reset()
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    # helpers
    def post(self, url, body, **kw):
        return self.client.post(url, json=body, **kw)

    def customer(self, name="يوسف"):
        r = self.post("/api/customers", {"name": name})
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["id"]

    def product(self, name="حليب 1 لتر", price=750, cost=650, stock=4):
        with self.app.app_context():
            from server.db import get_db

            cur = get_db().execute(
                "INSERT INTO products (name, sale_price_cents, purchase_price_cents, stock) VALUES (?, ?, ?, ?)",
                (name, price, cost, stock),
            )
            return cur.lastrowid


class SqlInjectionTests(ApiTestCase):
    def test_injection_payloads_in_name_are_rejected(self):
        for payload in ["x'); DROP TABLE customers;--", "a\" OR \"1\"=\"1", "1; DELETE FROM ledger"]:
            r = self.post("/api/customers", {"name": payload})
            self.assertEqual(r.status_code, 400, payload)
        self.assertEqual(self.client.get("/api/customers").status_code, 200)  # table still there

    def test_quotes_are_stored_literally_thanks_to_parameters(self):
        cid = self.customer("O'Brien")
        data = self.client.get(f"/api/customers/{cid}").get_json()
        self.assertEqual(data["name"], "O'Brien")
        found = self.client.get("/api/customers", query_string={"q": "'"}).get_json()
        self.assertEqual([c["name"] for c in found], ["O'Brien"])

    def test_search_injection_and_like_wildcards(self):
        self.customer("فاطمة")
        for q in ["' OR 1=1 --", "%", "_", "a;b", "<script>"]:
            self.assertEqual(self.client.get("/api/customers", query_string={"q": q}).status_code, 400, q)

    def test_no_dynamic_sql_in_server_code(self):
        # Every execute() must use a constant SQL string: no f-strings, %, + or .format on SQL.
        bad = re.compile(r"execute(?:many|script)?\(\s*(f[\"']|[\"'][^\"']*[\"']\s*(%|\+|\.format))")
        for path in (ROOT / "server").glob("*.py"):
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(bad.search(text), f"dynamic SQL in {path.name}")


class InputValidationTests(ApiTestCase):
    def test_xss_and_invisible_characters(self):
        self.assertEqual(self.post("/api/customers", {"name": "<img src=x onerror=alert(1)>"}).status_code, 400)
        cid = self.customer("  فاطمة‮​  ")  # bidi override + zero-width space get stripped
        self.assertEqual(self.client.get(f"/api/customers/{cid}").get_json()["name"], "فاطمة")

    def test_name_rules(self):
        for bad in ["", "   ", "123", "a" * 61, None, 5, ["x"]]:
            self.assertEqual(self.post("/api/customers", {"name": bad}).status_code, 400, repr(bad))

    def test_duplicate_customer(self):
        self.customer("سعيد")
        self.assertEqual(self.post("/api/customers", {"name": "سعيد"}).status_code, 409)

    def test_unknown_and_missing_fields(self):
        self.assertEqual(self.post("/api/customers", {"name": "حسن", "id": 1}).status_code, 400)
        self.assertEqual(self.post("/api/customers", {}).status_code, 400)
        self.assertEqual(self.post("/api/customers", ["حسن"]).status_code, 400)

    def test_amount_types_and_ranges(self):
        cid = self.customer()
        url = f"/api/customers/{cid}/debts"
        for bad in ["100", 1.5, True, -100, 0, 10_000_001, None]:
            self.assertEqual(self.post(url, {"amount_cents": bad}).status_code, 400, repr(bad))
        self.assertEqual(self.post(url, {"amount_cents": 8500}).status_code, 201)

    def test_payment_cannot_exceed_balance(self):
        cid = self.customer()
        self.post(f"/api/customers/{cid}/debts", {"amount_cents": 12000})
        r = self.post(f"/api/customers/{cid}/payments", {"amount_cents": 12001})
        self.assertEqual(r.status_code, 422)
        r = self.post(f"/api/customers/{cid}/payments", {"amount_cents": 5000})
        self.assertEqual(r.get_json()["balance_cents"], 7000)
        last = self.client.get(f"/api/customers/{cid}").get_json()["last_payment"]
        self.assertEqual(last["amount_cents"], 5000)

    def test_ids_in_url(self):
        self.assertEqual(self.client.get("/api/customers/99999999999").status_code, 400)
        self.assertEqual(self.client.get("/api/customers/0").status_code, 400)
        self.assertEqual(self.client.get("/api/customers/abc").status_code, 404)
        self.assertEqual(self.client.get("/api/customers/42").status_code, 404)

    def test_price_validation(self):
        pid = self.product()
        url = f"/api/products/{pid}/price"
        for bad in [0, -1, 1_000_001, "8", 8.0]:
            self.assertEqual(self.client.patch(url, json={"sale_price_cents": bad}).status_code, 400, repr(bad))
        r = self.client.patch(url, json={"sale_price_cents": 800})
        self.assertEqual(r.get_json()["sale_price_cents"], 800)


class OrderFlowTests(ApiTestCase):
    def test_purchase_order_and_reception(self):
        milk = self.product("حليب 1 لتر", stock=4)
        yogurt = self.product("زبادي", price=300, cost=220, stock=2)
        self.assertEqual(len(self.client.get("/api/purchase-list").get_json()), 2)

        r = self.post("/api/orders", {"items": [{"product_id": milk, "qty": 24}, {"product_id": yogurt, "qty": 30}]})
        self.assertEqual(r.status_code, 201)
        url = r.get_json()["whatsapp_url"]
        self.assertTrue(url.startswith("https://wa.me/212600000000?text="))
        self.assertNotIn(" ", url)
        self.assertNotIn("\n", url)

        order = self.client.get("/api/orders/pending").get_json()["order"]
        # Wrong product set is refused
        r = self.post(f"/api/orders/{order['id']}/receive", {"items": [{"product_id": milk, "qty": 24}]})
        self.assertEqual(r.status_code, 400)
        r = self.post(
            f"/api/orders/{order['id']}/receive",
            {"items": [{"product_id": milk, "qty": 24}, {"product_id": yogurt, "qty": 28}]},
        )
        self.assertEqual(r.get_json(), {"added_units": 52})
        self.assertEqual(self.client.get(f"/api/products/{milk}").get_json()["stock"], 28)
        # Cannot receive twice
        r = self.post(
            f"/api/orders/{order['id']}/receive",
            {"items": [{"product_id": milk, "qty": 1}, {"product_id": yogurt, "qty": 1}]},
        )
        self.assertEqual(r.status_code, 409)

    def test_duplicate_items_and_bad_qty(self):
        milk = self.product()
        for items in [[{"product_id": milk, "qty": 1}] * 2, [{"product_id": milk, "qty": 0}], [], "x"]:
            self.assertEqual(self.post("/api/orders", {"items": items}).status_code, 400, repr(items))

    def test_sale_updates_profit_and_stock(self):
        milk = self.product(stock=4)
        self.assertEqual(self.post("/api/sales", {"product_id": milk, "qty": 5}).status_code, 409)
        self.assertEqual(self.post("/api/sales", {"product_id": milk, "qty": 2}).status_code, 201)
        self.assertEqual(self.client.get("/api/dashboard").get_json()["today_profit_cents"], 200)


class HttpSecurityTests(ApiTestCase):
    def test_every_api_route_is_rate_limited(self):
        api_endpoints = {
            rule.endpoint.split(".", 1)[1]
            for rule in self.app.url_map.iter_rules()
            if rule.rule.startswith("/api/")
        }
        self.assertTrue(api_endpoints)
        self.assertEqual(api_endpoints - RATE_LIMITED_ENDPOINTS, set())

    def test_security_headers(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("script-src 'self'", r.headers["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", r.headers["Content-Security-Policy"])
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")
        self.assertEqual(self.client.get("/api/dashboard").headers["Cache-Control"], "no-store")

    def test_writes_require_json_and_same_origin(self):
        r = self.client.post("/api/customers", data="name=x", content_type="application/x-www-form-urlencoded")
        self.assertEqual(r.status_code, 415)
        r = self.post("/api/customers", {"name": "حسن"}, headers={"Origin": "https://evil.example"})
        self.assertEqual(r.status_code, 403)
        r = self.post("/api/customers", {"name": "حسن"}, headers={"Origin": "http://localhost"})
        self.assertEqual(r.status_code, 201)

    def test_body_size_limit(self):
        r = self.post("/api/customers", {"name": "a" * 20_000})
        self.assertEqual(r.status_code, 413)

    def test_errors_do_not_leak_internals(self):
        r = self.client.get("/api/nope")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(set(r.get_json()), {"error"})


class RateLimitTests(ApiTestCase):
    overrides = {"rate_limit_write": "3/minute", "rate_limit_read": "5/minute"}

    def test_write_limit_is_shared_across_endpoints(self):
        cid = self.customer("أ")
        self.assertEqual(self.post(f"/api/customers/{cid}/debts", {"amount_cents": 100}).status_code, 201)
        self.assertEqual(self.post("/api/customers", {"name": "ب"}).status_code, 201)
        r = self.post(f"/api/customers/{cid}/debts", {"amount_cents": 100})
        self.assertEqual(r.status_code, 429)
        self.assertIn("error", r.get_json())
        self.assertIn("Retry-After", r.headers)

    def test_read_limit(self):
        codes = [self.client.get("/api/customers").status_code for _ in range(6)]
        self.assertEqual(codes, [200] * 5 + [429])


class ConfigTests(unittest.TestCase):
    def test_config_comes_from_environment(self):
        old = dict(os.environ)
        try:
            os.environ["SUPPLIER_WHATSAPP"] = "+212 6 00-00-00-00"
            self.assertEqual(Config.from_env().supplier_whatsapp, "212600000000")
            os.environ["SUPPLIER_WHATSAPP"] = "call-me"
            with self.assertRaises(ConfigError):
                Config.from_env()
            os.environ["SUPPLIER_WHATSAPP"] = ""
            os.environ["RATE_LIMIT_WRITE"] = "lots"
            with self.assertRaises(ConfigError):
                Config.from_env()
        finally:
            os.environ.clear()
            os.environ.update(old)


if __name__ == "__main__":
    unittest.main()


class VercelDeploymentTests(unittest.TestCase):
    def setUp(self):
        self.old_env = dict(os.environ)
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.old_env)
        self.tmp.cleanup()

    def test_vercel_defaults(self):
        os.environ.pop("DATABASE_PATH", None)
        os.environ.pop("TRUST_PROXY_HOPS", None)
        os.environ.pop("AUTO_SEED", None)
        os.environ["VERCEL"] = "1"
        cfg = Config.from_env()
        self.assertEqual(cfg.database_path.parent, Path(tempfile.gettempdir()))
        self.assertEqual(cfg.trust_proxy_hops, 1)
        self.assertTrue(cfg.auto_seed)
        os.environ.pop("VERCEL")
        local = Config.from_env()
        self.assertEqual(local.database_path, ROOT / "data" / "mol_hanout.db")
        self.assertFalse(local.auto_seed)

    def test_auto_seed_only_for_a_new_database(self):
        db = Path(self.tmp.name) / "fresh.db"
        app = create_app(make_config(db, auto_seed=True))
        client = app.test_client()
        self.assertEqual(len(client.get("/api/customers").get_json()), 4)
        self.assertEqual(client.get("/api/dashboard").get_json()["today_profit_cents"], 34200)
        client.post("/api/customers", json={"name": "جديد"})
        create_app(make_config(db, auto_seed=True))  # second cold start: no re-seed
        self.assertEqual(len(client.get("/api/customers").get_json()), 5)

    def test_entry_point_imports(self):
        import importlib

        os.environ["VERCEL"] = "1"
        os.environ["DATABASE_PATH"] = str(Path(self.tmp.name) / "vercel.db")
        module = importlib.import_module("api.index")
        self.assertEqual(module.app.config["APP"].database_path, Path(self.tmp.name) / "vercel.db")
        self.assertTrue((Path(self.tmp.name) / "vercel.db").exists())

    def test_vercel_json_routes_and_headers(self):
        import json

        from server.security import CSP

        conf = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
        self.assertEqual(conf["outputDirectory"], "client")
        self.assertIn({"source": "/api/(.*)", "destination": "/api/index"}, conf["rewrites"])
        headers = {h["key"]: h["value"] for h in conf["headers"][0]["headers"]}
        self.assertEqual(headers["Content-Security-Policy"], CSP)
        self.assertTrue((ROOT / "client" / "index.html").exists())
