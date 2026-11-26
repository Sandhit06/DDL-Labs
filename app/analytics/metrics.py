"""Core business analytics engine backed directly by SQLite queries.

Every single figure returned by this module is computed directly from the cleaned
SQLite database (completed orders unless otherwise stated).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.core.config import settings
from app.data.database import DatabaseManager, db_manager


def _round(val: float | int | None, digits: int = 2) -> float:
    return round(float(val or 0.0), digits)


def _pct_change(current: float, previous: float) -> float:
    if previous == 0:
        return 0.0
    return round(((current - previous) / previous) * 100.0, 2)


class AnalyticsService:
    """Computes Sales, Customer, Product, Root-Cause, and What-If metrics from SQLite."""

    def __init__(self, db: DatabaseManager | None = None):
        self.db = db or db_manager

    def get_reference_date(self) -> str:
        """Return the latest order_date present in the dataset."""
        res = self.db.execute_readonly("SELECT MAX(order_date) AS max_date FROM orders")
        return res["rows"][0]["max_date"] or date.today().isoformat()

    def get_sales_metrics(self, month: str | None = None, category: str | None = None) -> dict[str, Any]:
        """Compute core sales KPIs, monthly revenue trend, category breakdown, and channel split."""
        where_clauses = ["o.status = 'completed'"]
        params: list[Any] = []
        if month:
            where_clauses.append("o.order_month = ?")
            params.append(month)
        if category:
            where_clauses.append("LOWER(p.category) = LOWER(?)")
            params.append(category)
        where_sql = " AND ".join(where_clauses)

        kpi_sql = f"""
            SELECT
                COALESCE(SUM(oi.line_revenue), 0) AS total_revenue,
                COALESCE(SUM(oi.line_profit), 0) AS total_profit,
                COUNT(DISTINCT o.order_id) AS total_orders,
                COUNT(DISTINCT o.customer_id) AS active_customers,
                COALESCE(SUM(oi.quantity), 0) AS total_units,
                COALESCE(AVG(oi.discount_pct), 0) AS avg_discount_pct
            FROM orders o
            JOIN order_items oi ON oi.order_id = o.order_id
            JOIN products p ON p.product_id = oi.product_id
            WHERE {where_sql}
        """
        kpi_row = self.db.execute_readonly(kpi_sql, tuple(params))["rows"][0]
        total_revenue = _round(kpi_row["total_revenue"])
        total_profit = _round(kpi_row["total_profit"])
        total_orders = int(kpi_row["total_orders"] or 0)
        aov = _round(total_revenue / total_orders) if total_orders > 0 else 0.0
        gross_margin_pct = _round((total_profit / total_revenue) * 100.0) if total_revenue > 0 else 0.0

        monthly_sql = """
            SELECT
                o.order_month AS month,
                ROUND(SUM(oi.line_revenue), 2) AS revenue,
                ROUND(SUM(oi.line_profit), 2) AS profit,
                COUNT(DISTINCT o.order_id) AS orders,
                COUNT(DISTINCT o.customer_id) AS customers,
                ROUND(SUM(oi.line_revenue) / COUNT(DISTINCT o.order_id), 2) AS aov,
                ROUND(AVG(oi.discount_pct) * 100.0, 2) AS avg_discount_pct
            FROM orders o
            JOIN order_items oi ON oi.order_id = o.order_id
            WHERE o.status = 'completed'
            GROUP BY o.order_month
            ORDER BY o.order_month ASC
        """
        monthly = self.db.execute_readonly(monthly_sql)["rows"]

        cat_sql = f"""
            SELECT
                p.category,
                ROUND(SUM(oi.line_revenue), 2) AS revenue,
                ROUND(SUM(oi.line_profit), 2) AS profit,
                COUNT(DISTINCT o.order_id) AS orders,
                SUM(oi.quantity) AS units_sold
            FROM orders o
            JOIN order_items oi ON oi.order_id = o.order_id
            JOIN products p ON p.product_id = oi.product_id
            WHERE {where_sql}
            GROUP BY p.category
            ORDER BY revenue DESC
        """
        by_category = self.db.execute_readonly(cat_sql, tuple(params))["rows"]
        for row in by_category:
            row["revenue_share_pct"] = _round((row["revenue"] / total_revenue) * 100.0) if total_revenue > 0 else 0.0

        channel_sql = """
            SELECT
                o.channel,
                ROUND(SUM(oi.line_revenue), 2) AS revenue,
                COUNT(DISTINCT o.order_id) AS orders
            FROM orders o
            JOIN order_items oi ON oi.order_id = o.order_id
            WHERE o.status = 'completed'
            GROUP BY o.channel
            ORDER BY revenue DESC
        """
        by_channel = self.db.execute_readonly(channel_sql)["rows"]

        # Latest MoM delta
        mom_revenue_pct = 0.0
        latest_month = monthly[-1]["month"] if monthly else None
        prev_month = monthly[-2]["month"] if len(monthly) >= 2 else None
        if len(monthly) >= 2:
            mom_revenue_pct = _pct_change(monthly[-1]["revenue"], monthly[-2]["revenue"])

        return {
            "filters": {"month": month, "category": category},
            "kpis": {
                "total_revenue": total_revenue,
                "total_profit": total_profit,
                "gross_margin_pct": gross_margin_pct,
                "total_orders": total_orders,
                "active_customers": int(kpi_row["active_customers"] or 0),
                "average_order_value": aov,
                "total_units_sold": int(kpi_row["total_units"] or 0),
                "avg_discount_pct": _round(float(kpi_row["avg_discount_pct"] or 0) * 100.0),
                "latest_month": latest_month,
                "previous_month": prev_month,
                "mom_revenue_change_pct": mom_revenue_pct,
            },
            "monthly_revenue": monthly,
            "revenue_by_category": by_category,
            "revenue_by_channel": by_channel,
        }

    def get_customer_metrics(self, inactive_days: int | None = None, top_n: int = 10) -> dict[str, Any]:
        """Compute total, new, repeat, inactive customers, and top customers by spend."""
        days = inactive_days if inactive_days is not None else settings.inactive_days_threshold
        ref_date_str = self.get_reference_date()
        ref_dt = date.fromisoformat(ref_date_str)
        cutoff_str = (ref_dt - timedelta(days=days)).isoformat()
        latest_month = ref_date_str[:7]

        total_customers = int(
            self.db.execute_readonly("SELECT COUNT(*) AS cnt FROM customers")["rows"][0]["cnt"]
        )

        # Customer purchase stats
        stats_sql = """
            SELECT
                c.customer_id,
                c.name,
                c.email,
                c.region,
                c.segment,
                COUNT(DISTINCT o.order_id) AS order_count,
                COALESCE(ROUND(SUM(oi.line_revenue), 2), 0) AS total_spent,
                MIN(o.order_date) AS first_order_date,
                MAX(o.order_date) AS last_order_date
            FROM customers c
            LEFT JOIN orders o ON o.customer_id = c.customer_id AND o.status = 'completed'
            LEFT JOIN order_items oi ON oi.order_id = o.order_id
            GROUP BY c.customer_id
        """
        rows = self.db.execute_readonly(stats_sql, max_rows=5000)["rows"]

        purchasing = [r for r in rows if r["order_count"] > 0]
        repeat_customers = [r for r in purchasing if r["order_count"] >= 2]
        one_time_customers = [r for r in purchasing if r["order_count"] == 1]
        new_customers_latest_month = [
            r for r in purchasing if (r["first_order_date"] or "").startswith(latest_month)
        ]
        inactive_customers = [
            {
                "customer_id": r["customer_id"],
                "name": r["name"],
                "region": r["region"],
                "segment": r["segment"],
                "order_count": r["order_count"],
                "total_spent": _round(r["total_spent"]),
                "last_order_date": r["last_order_date"],
                "days_since_last_order": (
                    (ref_dt - date.fromisoformat(r["last_order_date"])).days
                    if r["last_order_date"]
                    else None
                ),
            }
            for r in rows
            if r["last_order_date"] is None or r["last_order_date"] < cutoff_str
        ]
        inactive_customers.sort(key=lambda x: (-x["total_spent"], x["customer_id"]))

        top_customers = sorted(
            purchasing, key=lambda x: (-x["total_spent"], -x["order_count"])
        )[:top_n]

        repeat_rate_pct = _round((len(repeat_customers) / len(purchasing)) * 100.0) if purchasing else 0.0

        return {
            "reference_date": ref_date_str,
            "inactive_threshold_days": days,
            "cutoff_date": cutoff_str,
            "summary": {
                "total_customers": total_customers,
                "purchasing_customers": len(purchasing),
                "new_customers_latest_month": len(new_customers_latest_month),
                "repeat_customers": len(repeat_customers),
                "one_time_customers": len(one_time_customers),
                "inactive_customers_count": len(inactive_customers),
                "repeat_rate_pct": repeat_rate_pct,
            },
            "top_customers": [
                {
                    "customer_id": r["customer_id"],
                    "name": r["name"],
                    "region": r["region"],
                    "segment": r["segment"],
                    "order_count": r["order_count"],
                    "total_spent": _round(r["total_spent"]),
                    "last_order_date": r["last_order_date"],
                }
                for r in top_customers
            ],
            "inactive_customers": inactive_customers[:20],
        }

    def get_product_metrics(self, top_n: int = 5, category: str | None = None) -> dict[str, Any]:
        """Compute top-selling (by units), highest-revenue, and low-performing products."""
        where_sql = "o.status = 'completed'"
        params: tuple[Any, ...] = ()
        if category:
            where_sql += " AND LOWER(p.category) = LOWER(?)"
            params = (category,)

        sql = f"""
            SELECT
                p.product_id,
                p.name,
                p.category,
                p.unit_price,
                p.unit_cost,
                COALESCE(SUM(oi.quantity), 0) AS units_sold,
                COALESCE(ROUND(SUM(oi.line_revenue), 2), 0) AS revenue,
                COALESCE(ROUND(SUM(oi.line_profit), 2), 0) AS profit,
                COUNT(DISTINCT o.order_id) AS order_count
            FROM products p
            LEFT JOIN order_items oi ON oi.product_id = p.product_id
            LEFT JOIN orders o ON o.order_id = oi.order_id AND {where_sql}
            GROUP BY p.product_id
        """
        products = self.db.execute_readonly(sql, params, max_rows=500)["rows"]
        if category:
            products = [p for p in products if p["category"].lower() == category.lower()]

        for p in products:
            p["margin_pct"] = _round((p["profit"] / p["revenue"]) * 100.0) if p["revenue"] > 0 else 0.0

        highest_revenue = sorted(products, key=lambda x: (-x["revenue"], -x["units_sold"]))[:top_n]
        top_selling_units = sorted(products, key=lambda x: (-x["units_sold"], -x["revenue"]))[:top_n]
        low_performing = sorted(products, key=lambda x: (x["revenue"], x["units_sold"]))[:top_n]

        return {
            "total_products": len(products),
            "category_filter": category,
            "highest_revenue_products": highest_revenue,
            "top_selling_products": top_selling_units,
            "low_performing_products": low_performing,
        }

    def diagnose_revenue_change(
        self, target_month: str | None = None, baseline_month: str | None = None
    ) -> dict[str, Any]:
        """Multi-step root-cause diagnostic comparing target_month vs baseline_month."""
        months_rows = self.db.execute_readonly(
            "SELECT DISTINCT order_month FROM orders WHERE status = 'completed' ORDER BY order_month ASC"
        )["rows"]
        months = [r["order_month"] for r in months_rows]
        if len(months) < 2:
            return {"error": "At least two months of data are required for MoM root-cause analysis."}

        curr_m = target_month or months[-1]
        prev_m = baseline_month or (months[months.index(curr_m) - 1] if curr_m in months and months.index(curr_m) > 0 else months[-2])

        def _month_snapshot(m: str) -> dict[str, Any]:
            row = self.db.execute_readonly(
                """
                SELECT
                    ROUND(COALESCE(SUM(oi.line_revenue), 0), 2) AS revenue,
                    ROUND(COALESCE(SUM(oi.line_profit), 0), 2) AS profit,
                    COUNT(DISTINCT o.order_id) AS orders,
                    COUNT(DISTINCT o.customer_id) AS customers,
                    COALESCE(SUM(oi.quantity), 0) AS units,
                    ROUND(COALESCE(AVG(oi.discount_pct) * 100.0, 0), 2) AS avg_discount_pct
                FROM orders o
                JOIN order_items oi ON oi.order_id = o.order_id
                WHERE o.status = 'completed' AND o.order_month = ?
                """,
                (m,),
            )["rows"][0]
            cancels = self.db.execute_readonly(
                "SELECT COUNT(*) AS cnt FROM orders WHERE status IN ('cancelled', 'refunded') AND order_month = ?",
                (m,),
            )["rows"][0]["cnt"]
            total_all_orders = int(row["orders"] or 0) + int(cancels or 0)
            aov = _round(row["revenue"] / row["orders"]) if row["orders"] else 0.0
            cancel_rate = _round((cancels / total_all_orders) * 100.0) if total_all_orders else 0.0
            return {
                "month": m,
                "revenue": _round(row["revenue"]),
                "profit": _round(row["profit"]),
                "orders": int(row["orders"] or 0),
                "customers": int(row["customers"] or 0),
                "units": int(row["units"] or 0),
                "aov": aov,
                "avg_discount_pct": _round(row["avg_discount_pct"]),
                "cancelled_or_refunded": int(cancels or 0),
                "cancellation_rate_pct": cancel_rate,
            }

        prev = _month_snapshot(prev_m)
        curr = _month_snapshot(curr_m)

        # Category deltas
        cat_sql = """
            SELECT
                p.category,
                ROUND(SUM(CASE WHEN o.order_month = ? THEN oi.line_revenue ELSE 0 END), 2) AS prev_revenue,
                ROUND(SUM(CASE WHEN o.order_month = ? THEN oi.line_revenue ELSE 0 END), 2) AS curr_revenue,
                COUNT(DISTINCT CASE WHEN o.order_month = ? THEN o.order_id END) AS prev_orders,
                COUNT(DISTINCT CASE WHEN o.order_month = ? THEN o.order_id END) AS curr_orders
            FROM orders o
            JOIN order_items oi ON oi.order_id = o.order_id
            JOIN products p ON p.product_id = oi.product_id
            WHERE o.status = 'completed' AND o.order_month IN (?, ?)
            GROUP BY p.category
        """
        cat_rows = self.db.execute_readonly(
            cat_sql, (prev_m, curr_m, prev_m, curr_m, prev_m, curr_m)
        )["rows"]
        category_deltas = []
        for r in cat_rows:
            delta = _round(r["curr_revenue"] - r["prev_revenue"])
            category_deltas.append({
                "category": r["category"],
                "prev_revenue": _round(r["prev_revenue"]),
                "curr_revenue": _round(r["curr_revenue"]),
                "revenue_delta": delta,
                "revenue_delta_pct": _pct_change(r["curr_revenue"], r["prev_revenue"]),
                "prev_orders": int(r["prev_orders"] or 0),
                "curr_orders": int(r["curr_orders"] or 0),
            })
        category_deltas.sort(key=lambda x: x["revenue_delta"])

        # Top declining products
        prod_sql = """
            SELECT
                p.product_id,
                p.name,
                p.category,
                ROUND(SUM(CASE WHEN o.order_month = ? THEN oi.line_revenue ELSE 0 END), 2) AS prev_revenue,
                ROUND(SUM(CASE WHEN o.order_month = ? THEN oi.line_revenue ELSE 0 END), 2) AS curr_revenue
            FROM orders o
            JOIN order_items oi ON oi.order_id = o.order_id
            JOIN products p ON p.product_id = oi.product_id
            WHERE o.status = 'completed' AND o.order_month IN (?, ?)
            GROUP BY p.product_id
        """
        prod_rows = self.db.execute_readonly(prod_sql, (prev_m, curr_m, prev_m, curr_m))["rows"]
        product_deltas = [
            {
                "product_id": r["product_id"],
                "name": r["name"],
                "category": r["category"],
                "prev_revenue": _round(r["prev_revenue"]),
                "curr_revenue": _round(r["curr_revenue"]),
                "revenue_delta": _round(r["curr_revenue"] - r["prev_revenue"]),
            }
            for r in prod_rows
        ]
        product_deltas.sort(key=lambda x: x["revenue_delta"])

        # Repeat vs new customer order activity in each month
        repeat_sql = """
            WITH first_orders AS (
                SELECT customer_id, MIN(order_date) AS first_date
                FROM orders
                WHERE status = 'completed'
                GROUP BY customer_id
            )
            SELECT
                o.order_month AS month,
                SUM(CASE WHEN o.order_date = fo.first_date THEN 1 ELSE 0 END) AS new_customer_orders,
                SUM(CASE WHEN o.order_date > fo.first_date THEN 1 ELSE 0 END) AS repeat_customer_orders
            FROM orders o
            JOIN first_orders fo ON fo.customer_id = o.customer_id
            WHERE o.status = 'completed' AND o.order_month IN (?, ?)
            GROUP BY o.order_month
        """
        rep_rows = {r["month"]: r for r in self.db.execute_readonly(repeat_sql, (prev_m, curr_m))["rows"]}
        prev_rep = int(rep_rows.get(prev_m, {}).get("repeat_customer_orders", 0) or 0)
        curr_rep = int(rep_rows.get(curr_m, {}).get("repeat_customer_orders", 0) or 0)
        prev_new = int(rep_rows.get(prev_m, {}).get("new_customer_orders", 0) or 0)
        curr_new = int(rep_rows.get(curr_m, {}).get("new_customer_orders", 0) or 0)

        # Revenue bridge decomposition (volume effect vs AOV effect)
        rev_delta = _round(curr["revenue"] - prev["revenue"])
        volume_effect = _round((curr["orders"] - prev["orders"]) * prev["aov"])
        aov_effect = _round(curr["orders"] * (curr["aov"] - prev["aov"]))

        return {
            "baseline_month": prev_m,
            "target_month": curr_m,
            "baseline": prev,
            "target": curr,
            "deltas": {
                "revenue_delta": rev_delta,
                "revenue_delta_pct": _pct_change(curr["revenue"], prev["revenue"]),
                "orders_delta": curr["orders"] - prev["orders"],
                "orders_delta_pct": _pct_change(curr["orders"], prev["orders"]),
                "aov_delta": _round(curr["aov"] - prev["aov"]),
                "aov_delta_pct": _pct_change(curr["aov"], prev["aov"]),
                "discount_delta_pp": _round(curr["avg_discount_pct"] - prev["avg_discount_pct"]),
                "cancellation_rate_delta_pp": _round(curr["cancellation_rate_pct"] - prev["cancellation_rate_pct"]),
                "volume_effect_usd": volume_effect,
                "aov_effect_usd": aov_effect,
            },
            "customer_activity": {
                "prev_repeat_orders": prev_rep,
                "curr_repeat_orders": curr_rep,
                "repeat_orders_delta": curr_rep - prev_rep,
                "prev_new_orders": prev_new,
                "curr_new_orders": curr_new,
                "new_orders_delta": curr_new - prev_new,
            },
            "category_deltas": category_deltas,
            "top_declining_products": product_deltas[:5],
        }

    def simulate_what_if(
        self,
        aov_lift_pct: float = 0.0,
        order_volume_lift_pct: float = 0.0,
        winback_inactive_pct: float = 0.0,
        discount_reduction_pp: float = 0.0,
    ) -> dict[str, Any]:
        """Standout executive simulator: project next-month recovery from actual SQLite baseline."""
        diag = self.diagnose_revenue_change()
        curr = diag["target"]
        prev = diag["baseline"]
        cust = self.get_customer_metrics()

        base_orders = curr["orders"]
        base_aov = curr["aov"]
        base_rev = curr["revenue"]
        base_margin = (curr["profit"] / base_rev) if base_rev > 0 else 0.58

        inactive_cnt = cust["summary"]["inactive_customers_count"]
        winback_orders = round(inactive_cnt * (winback_inactive_pct / 100.0))

        projected_orders = round(base_orders * (1.0 + order_volume_lift_pct / 100.0)) + winback_orders
        # Reducing discount rate directly lifts realized AOV
        discount_aov_multiplier = 1.0 + (discount_reduction_pp / 100.0)
        exact_base_aov = (base_rev / base_orders) if base_orders > 0 else base_aov
        exact_projected_aov = exact_base_aov * (1.0 + aov_lift_pct / 100.0) * discount_aov_multiplier
        projected_aov = _round(exact_projected_aov)
        projected_revenue = _round(projected_orders * exact_projected_aov)
        incremental_revenue = _round(projected_revenue - base_rev)
        projected_margin = min(0.85, base_margin + (discount_reduction_pp / 100.0) * 0.65)
        projected_profit = _round(projected_revenue * projected_margin)
        incremental_profit = _round(projected_profit - curr["profit"])

        gap_to_prior_month = _round(prev["revenue"] - base_rev)
        recovery_pct = (
            _round((incremental_revenue / gap_to_prior_month) * 100.0)
            if gap_to_prior_month > 0
            else 100.0
        )

        return {
            "baseline_month": curr["month"],
            "prior_peak_month": prev["month"],
            "inputs": {
                "aov_lift_pct": aov_lift_pct,
                "order_volume_lift_pct": order_volume_lift_pct,
                "winback_inactive_pct": winback_inactive_pct,
                "discount_reduction_pp": discount_reduction_pp,
            },
            "baseline": {
                "orders": base_orders,
                "aov": base_aov,
                "revenue": base_rev,
                "profit": curr["profit"],
                "prior_month_revenue": prev["revenue"],
                "gap_to_prior_month": gap_to_prior_month,
            },
            "projected": {
                "orders": projected_orders,
                "winback_orders_added": winback_orders,
                "aov": projected_aov,
                "revenue": projected_revenue,
                "profit": projected_profit,
                "incremental_revenue": incremental_revenue,
                "incremental_profit": incremental_profit,
                "revenue_lift_pct": _pct_change(projected_revenue, base_rev),
                "gap_recovery_pct": recovery_pct,
            },
        }

    def get_data_quality_report(self) -> dict[str, Any]:
        """Return latest ETL ingestion audit rows from SQLite."""
        rows = self.db.execute_readonly(
            "SELECT * FROM ingestion_audit ORDER BY id ASC"
        )["rows"]
        return {
            "tables": rows,
            "summary": {
                "total_raw_rows": sum(r["raw_rows"] for r in rows),
                "total_clean_rows": sum(r["clean_rows"] for r in rows),
                "total_duplicates_removed": sum(r["duplicates_removed"] for r in rows),
                "total_nulls_imputed": sum(r["nulls_imputed"] for r in rows),
                "total_quarantined_rows": sum(r["quarantined_rows"] for r in rows),
            },
        }


analytics_service = AnalyticsService()
