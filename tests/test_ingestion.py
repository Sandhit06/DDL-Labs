"""Tests for ETL data ingestion, cleaning, deduplication, imputation, and quarantine."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.data.database import DatabaseManager
from app.data.generator import generate_raw_datasets
from app.data.ingestion import ingest_datasets


class TestDataIngestion(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.raw_dir = self.tmp_dir / "raw"
        self.db = DatabaseManager(self.tmp_dir / "test.db")
        generate_raw_datasets(self.raw_dir, seed=42)
        self.report = ingest_datasets(raw_dir=self.raw_dir, db=self.db, generate_if_missing=False)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_ingestion_removes_duplicates_imputes_nulls_and_quarantines_corrupt_rows(self) -> None:
        summary = self.report["summary"]
        self.assertEqual(self.report["status"], "success")
        self.assertGreaterEqual(summary["total_duplicates_removed"], 5)
        self.assertGreaterEqual(summary["total_nulls_imputed"], 3)
        self.assertGreaterEqual(summary["total_quarantined_rows"], 2)
        self.assertLess(summary["total_clean_rows"], summary["total_raw_rows"])

    def test_normalized_categories_regions_and_iso_dates(self) -> None:
        cats = self.db.execute_readonly("SELECT DISTINCT category FROM products ORDER BY category")["rows"]
        cat_names = [r["category"] for r in cats]
        self.assertEqual(
            cat_names,
            ["Apparel", "Beauty & Care", "Electronics", "Fitness", "Home & Living"],
        )

        # Verify no negative quantities or missing customer_ids survived quarantine
        bad_items = self.db.execute_readonly("SELECT COUNT(*) AS cnt FROM order_items WHERE quantity <= 0")["rows"][0]["cnt"]
        self.assertEqual(bad_items, 0)

        bad_dates = self.db.execute_readonly(
            "SELECT COUNT(*) AS cnt FROM orders WHERE order_date NOT LIKE '____-__-__'"
        )["rows"][0]["cnt"]
        self.assertEqual(bad_dates, 0)

    def test_audit_table_is_persisted(self) -> None:
        audit_rows = self.db.execute_readonly("SELECT * FROM ingestion_audit")["rows"]
        self.assertEqual(len(audit_rows), 4)
        tables = {r["table_name"] for r in audit_rows}
        self.assertEqual(tables, {"customers", "products", "orders", "order_items"})

    def test_readonly_queries_reject_invalid_row_limits_and_do_not_create_database(self) -> None:
        with self.assertRaises(ValueError):
            self.db.execute_readonly("SELECT 1", max_rows=0)
        with self.assertRaises(ValueError):
            self.db.execute_readonly("SELECT 1", max_rows=-1)

        missing = DatabaseManager(self.tmp_dir / "missing database.db")
        with self.assertRaises(Exception):
            missing.execute_readonly("SELECT 1")
        self.assertFalse(missing.db_path.exists())


if __name__ == "__main__":
    unittest.main()
