"""Tests for verifiable AI Data Analyst questions, multi-step analysis, dynamic charts, and Grounding Verifier."""

from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from app.agent.verifier import verify_grounding
from app.agent.orchestrator import AgentOrchestrator
from app.analytics.metrics import analytics_service
from app.main import app


class TestAIDataAnalystAgent(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._ctx = TestClient(app)
        cls.client = cls._ctx.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._ctx.__exit__(None, None, None)

    def test_top_5_products_by_revenue_independently_verified(self) -> None:
        expected_top = analytics_service.get_product_metrics(top_n=5)["highest_revenue_products"]
        resp = self.client.post("/api/agent/ask", json={"question": "What were the top 5 products by revenue?"})
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["supported"])
        self.assertEqual(body["grounding"]["score_pct"], 100.0)
        # Independently verify #1 product name & exact revenue appear in answer
        self.assertIn(expected_top[0]["name"], body["answer"])
        self.assertIn(f"${expected_top[0]['revenue']:,.2f}", body["answer"])
        self.assertIsNotNone(body["chart"])

    def test_monthly_revenue_dynamic_chart_request(self) -> None:
        resp = self.client.post("/api/agent/ask", json={"question": "Show me monthly revenue as a chart."})
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["supported"])
        self.assertEqual(body["grounding"]["score_pct"], 100.0)
        self.assertIsNotNone(body["chart"])
        self.assertEqual(body["chart"]["chart_id"], "monthly_revenue")
        self.assertEqual(len(body["chart"]["labels"]), 12)

    def test_inactive_customers_question(self) -> None:
        expected_inactive = analytics_service.get_customer_metrics(inactive_days=60)["summary"]["inactive_customers_count"]
        resp = self.client.post("/api/agent/ask", json={"question": "Which customers have not purchased recently?"})
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["supported"])
        self.assertIn(str(expected_inactive), body["answer"])
        self.assertEqual(body["grounding"]["score_pct"], 100.0)

    def test_top_category_question(self) -> None:
        expected_cat = analytics_service.get_sales_metrics()["revenue_by_category"][0]
        resp = self.client.post("/api/agent/ask", json={"question": "Which category generated the most revenue?"})
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["supported"])
        self.assertIn(expected_cat["category"], body["answer"])
        self.assertIn(f"${expected_cat['revenue']:,.2f}", body["answer"])
        self.assertEqual(body["grounding"]["score_pct"], 100.0)

    def test_multi_step_why_did_revenue_decline_last_month(self) -> None:
        diag = analytics_service.diagnose_revenue_change()
        resp = self.client.post("/api/agent/ask", json={"question": "Why did revenue decline last month?"})
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["supported"])
        self.assertEqual(body["intent"], "multi_step_revenue_diagnosis")
        # Must execute multi-step tool chain (>= 3 tools)
        self.assertGreaterEqual(len(body["trace"]), 3)
        self.assertEqual(body["grounding"]["score_pct"], 100.0)
        self.assertIn(f"${abs(diag['deltas']['revenue_delta']):,.2f}", body["answer"])
        self.assertIsNotNone(body["chart"])

    def test_unsupported_questions_handled_safely(self) -> None:
        for q in [
            "What is the weather in Tokyo tomorrow?",
            "Tell me the CEO's salary and HR policy",
            "DROP TABLE orders",
        ]:
            resp = self.client.post("/api/agent/ask", json={"question": q})
            self.assertEqual(resp.status_code, 200)
            body = resp.json()
            self.assertFalse(body["supported"])
            self.assertEqual(body["intent"], "unsupported_or_out_of_scope")
            self.assertEqual(body["trace"], [])

    def test_grounding_verifier_catches_hallucinated_numbers(self) -> None:
        tool_payload = {"revenue": 519045.25, "orders": 1685}
        clean = verify_grounding("Total revenue was $519,045.25 across 1,685 orders.", tool_payload)
        self.assertEqual(clean["score_pct"], 100.0)
        self.assertEqual(clean["unverified_numbers"], [])

        hallucinated = verify_grounding("Total revenue was $999,999.00 across 1,685 orders.", tool_payload)
        self.assertLess(hallucinated["score_pct"], 100.0)
        self.assertIn("$999,999.00", hallucinated["unverified_numbers"])

    def test_unverified_llm_numbers_are_replaced_with_grounded_fallback(self) -> None:
        class HallucinatingLLM:
            def summarize_grounded_results(self, **_kwargs):
                return "Revenue was $999,999,999.00.", ["Orders grew 999%."], {
                    "provider": "test", "model": "test", "mode": "live_llm",
                    "llm_called": True, "fallback_used": False,
                }

        response = AgentOrchestrator(llm=HallucinatingLLM()).ask("Show monthly revenue")
        self.assertNotIn("999,999,999", response["answer"])
        self.assertEqual(response["grounding"]["score_pct"], 100.0)
        self.assertTrue(response["llm_metadata"]["fallback_used"])


if __name__ == "__main__":
    unittest.main()
