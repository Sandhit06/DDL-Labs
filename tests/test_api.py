"""Integration tests for FastAPI endpoints, validation, and SQL security guardrails."""

from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from app.main import app


class TestFastAPIEndpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._ctx = TestClient(app)
        cls.client = cls._ctx.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._ctx.__exit__(None, None, None)

    def test_health_and_dashboard_endpoints(self) -> None:
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        body = health.json()
        self.assertEqual(body["status"], "healthy")
        self.assertEqual(body["record_counts"]["customers"], 260)
        self.assertEqual(body["record_counts"]["products"], 24)

        dash = self.client.get("/api/dashboard")
        self.assertEqual(dash.status_code, 200)
        d = dash.json()
        self.assertIn("kpis", d)
        self.assertIn("charts", d)
        self.assertEqual(len(d["charts"]), 4)

    def test_dynamic_chart_endpoint_and_invalid_type_error(self) -> None:
        ok = self.client.post("/api/charts/generate", json={"chart_type": "monthly_revenue", "limit": 5})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["chart_kind"], "line")
        self.assertEqual(len(ok.json()["labels"]), 12)

        bad = self.client.post("/api/charts/generate", json={"chart_type": "pie_of_mars", "limit": 5})
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(bad.json()["error"]["code"], "INVALID_CHART_TYPE")

    def test_sql_injection_and_write_queries_are_blocked(self) -> None:
        malicious_queries = [
            "DROP TABLE orders",
            "DELETE FROM customers WHERE 1=1",
            "SELECT * FROM orders; DROP TABLE products;",
            "SELECT * FROM orders -- comment",
            "UPDATE products SET unit_price = 0",
        ]
        for sql in malicious_queries:
            resp = self.client.post("/api/data/query", json={"sql": sql})
            self.assertEqual(resp.status_code, 403, f"Expected 403 for: {sql}")
            self.assertEqual(resp.json()["error"]["code"], "UNSAFE_SQL_QUERY")

        # Valid SELECT succeeds
        ok = self.client.post("/api/data/query", json={"sql": "SELECT COUNT(*) AS cnt FROM products"})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["rows"][0]["cnt"], 24)

    def test_input_validation_errors(self) -> None:
        empty_q = self.client.post("/api/agent/ask", json={"question": "   "})
        self.assertEqual(empty_q.status_code, 422)

        bad_month = self.client.get("/api/metrics/sales?month=not-a-month")
        self.assertEqual(bad_month.status_code, 422)

    def test_what_if_endpoint(self) -> None:
        resp = self.client.post(
            "/api/simulator/what-if",
            json={
                "aov_lift_pct": 8.0,
                "order_volume_lift_pct": 15.0,
                "winback_inactive_pct": 20.0,
                "discount_reduction_pp": 5.0,
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertGreater(data["projected"]["revenue"], data["baseline"]["revenue"])


if __name__ == "__main__":
    unittest.main()
