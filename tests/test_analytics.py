"""Tests for exact business KPI calculations, root-cause diagnostics, and What-If simulator."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.analytics.metrics import AnalyticsService
from app.data.database import DatabaseManager
from app.data.generator import generate_raw_datasets
from app.data.ingestion import ingest_datasets


class TestBusinessAnalytics(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        tmp_dir = Path(cls._tmp.name)
        raw_dir = tmp_dir / "raw"
        cls.db = DatabaseManager(tmp_dir / "analytics_test.db")
        generate_raw_datasets(raw_dir, seed=42)
        ingest_datasets(raw_dir=raw_dir, db=cls.db, generate_if_missing=False)
        cls.svc = AnalyticsService(db=cls.db)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_sales_kpis_match_direct_sql_ground_truth(self) -> None:
        sales = self.svc.get_sales_metrics()
        kpis = sales["kpis"]

        # Independent SQL verification
        direct = self.db.execute_readonly(
            """
            SELECT ROUND(SUM(oi.line_revenue), 2) AS rev,
                   COUNT(DISTINCT o.order_id) AS orders
            FROM orders o
            JOIN order_items oi ON oi.order_id = o.order_id
            WHERE o.status = 'completed'
            """
        )["rows"][0]

        self.assertAlmostEqual(kpis["total_revenue"], direct["rev"], places=2)
        self.assertEqual(kpis["total_orders"], direct["orders"])
        expected_aov = round(direct["rev"] / direct["orders"], 2)
        self.assertAlmostEqual(kpis["average_order_value"], expected_aov, places=2)
        self.assertEqual(len(sales["monthly_revenue"]), 12)

    def test_customer_metrics_segment_consistency(self) -> None:
        cust = self.svc.get_customer_metrics(inactive_days=60, top_n=5)
        s = cust["summary"]
        self.assertEqual(s["total_customers"], 260)
        self.assertEqual(s["repeat_customers"] + s["one_time_customers"], s["purchasing_customers"])
        self.assertGreater(s["inactive_customers_count"], 0)
        self.assertEqual(len(cust["top_customers"]), 5)
        # Top customers must be sorted descending by total_spent
        spends = [c["total_spent"] for c in cust["top_customers"]]
        self.assertEqual(spends, sorted(spends, reverse=True))

    def test_product_metrics_rankings(self) -> None:
        prods = self.svc.get_product_metrics(top_n=5)
        self.assertEqual(prods["total_products"], 24)
        top_revs = [p["revenue"] for p in prods["highest_revenue_products"]]
        low_revs = [p["revenue"] for p in prods["low_performing_products"]]
        self.assertEqual(top_revs, sorted(top_revs, reverse=True))
        self.assertEqual(low_revs, sorted(low_revs))
        self.assertGreater(top_revs[0], low_revs[-1])

    def test_root_cause_diagnosis_revenue_bridge_reconciles(self) -> None:
        diag = self.svc.diagnose_revenue_change()
        self.assertEqual(diag["baseline_month"], "2026-09")
        self.assertEqual(diag["target_month"], "2026-10")
        d = diag["deltas"]
        # Revenue declined in 2026-10
        self.assertLess(d["revenue_delta"], 0)
        # Volume effect + AOV effect must reconcile with total revenue delta (within rounding)
        self.assertAlmostEqual(d["volume_effect_usd"] + d["aov_effect_usd"], d["revenue_delta"], delta=0.5)

    def test_what_if_simulator_zero_levers_matches_baseline(self) -> None:
        sim = self.svc.simulate_what_if(0.0, 0.0, 0.0, 0.0)
        self.assertAlmostEqual(sim["projected"]["revenue"], sim["baseline"]["revenue"], places=1)
        # Positive levers must increase projected revenue
        sim_up = self.svc.simulate_what_if(aov_lift_pct=10.0, order_volume_lift_pct=15.0, winback_inactive_pct=20.0, discount_reduction_pp=5.0)
        self.assertGreater(sim_up["projected"]["revenue"], sim_up["baseline"]["revenue"])
        self.assertGreater(sim_up["projected"]["incremental_profit"], 0)


if __name__ == "__main__":
    unittest.main()
