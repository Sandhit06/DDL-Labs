"""Dynamic chart specification generator backed by live SQLite analytics."""

from __future__ import annotations

from typing import Any

from app.analytics.metrics import AnalyticsService, analytics_service

SUPPORTED_CHART_TYPES = {
    "monthly_revenue",
    "revenue_by_category",
    "top_products",
    "customer_sales_trend",
    "aov_trend",
    "revenue_decline_bridge",
    "channel_mix",
}


class ChartService:
    """Produces Chart.js-ready structured visualization payloads from actual database data."""

    def __init__(self, analytics: AnalyticsService | None = None):
        self.analytics = analytics or analytics_service

    def generate_chart(self, chart_type: str, limit: int = 8) -> dict[str, Any]:
        key = (chart_type or "monthly_revenue").strip().lower()
        if key not in SUPPORTED_CHART_TYPES:
            key = "monthly_revenue"

        if key == "monthly_revenue":
            sales = self.analytics.get_sales_metrics()
            monthly = sales["monthly_revenue"]
            return {
                "chart_id": "monthly_revenue",
                "title": "Monthly Revenue & Gross Profit",
                "subtitle": "Completed orders across the trailing 12 months (USD)",
                "chart_kind": "line",
                "labels": [m["month"] for m in monthly],
                "datasets": [
                    {
                        "label": "Revenue ($)",
                        "data": [m["revenue"] for m in monthly],
                        "color": "#0071E3",
                    },
                    {
                        "label": "Gross Profit ($)",
                        "data": [m["profit"] for m in monthly],
                        "color": "#34C759",
                    },
                ],
                "unit": "USD",
                "source_metric": "get_sales_metrics.monthly_revenue",
            }

        if key == "revenue_by_category":
            sales = self.analytics.get_sales_metrics()
            cats = sales["revenue_by_category"]
            return {
                "chart_id": "revenue_by_category",
                "title": "Revenue by Product Category",
                "subtitle": "Total completed-order revenue by retail category",
                "chart_kind": "bar",
                "labels": [c["category"] for c in cats],
                "datasets": [
                    {
                        "label": "Revenue ($)",
                        "data": [c["revenue"] for c in cats],
                        "color": "#5E5CE6",
                    }
                ],
                "unit": "USD",
                "source_metric": "get_sales_metrics.revenue_by_category",
            }

        if key == "top_products":
            prods = self.analytics.get_product_metrics(top_n=limit)
            items = prods["highest_revenue_products"]
            return {
                "chart_id": "top_products",
                "title": f"Top {len(items)} Products by Revenue",
                "subtitle": "Highest-grossing SKUs across completed orders",
                "chart_kind": "horizontal_bar",
                "labels": [p["name"] for p in items],
                "datasets": [
                    {
                        "label": "Revenue ($)",
                        "data": [p["revenue"] for p in items],
                        "color": "#0071E3",
                    }
                ],
                "unit": "USD",
                "source_metric": "get_product_metrics.highest_revenue_products",
            }

        if key == "customer_sales_trend":
            sales = self.analytics.get_sales_metrics()
            monthly = sales["monthly_revenue"]
            return {
                "chart_id": "customer_sales_trend",
                "title": "Active Customers & Order Volume Trend",
                "subtitle": "Monthly unique purchasing customers vs completed orders",
                "chart_kind": "bar_line",
                "labels": [m["month"] for m in monthly],
                "datasets": [
                    {
                        "label": "Completed Orders",
                        "data": [m["orders"] for m in monthly],
                        "color": "#0071E3",
                    },
                    {
                        "label": "Active Customers",
                        "data": [m["customers"] for m in monthly],
                        "color": "#FF9F0A",
                    },
                ],
                "unit": "count",
                "source_metric": "get_sales_metrics.monthly_revenue",
            }

        if key == "aov_trend":
            sales = self.analytics.get_sales_metrics()
            monthly = sales["monthly_revenue"]
            return {
                "chart_id": "aov_trend",
                "title": "Average Order Value (AOV) & Discount Trend",
                "subtitle": "Monthly AOV ($) alongside average discount rate (%)",
                "chart_kind": "line",
                "labels": [m["month"] for m in monthly],
                "datasets": [
                    {
                        "label": "Average Order Value ($)",
                        "data": [m["aov"] for m in monthly],
                        "color": "#AF52DE",
                    }
                ],
                "unit": "USD",
                "source_metric": "get_sales_metrics.monthly_revenue",
            }

        if key == "revenue_decline_bridge":
            diag = self.analytics.diagnose_revenue_change()
            cats = diag.get("category_deltas", [])
            return {
                "chart_id": "revenue_decline_bridge",
                "title": f"Category Revenue Change ({diag['baseline_month']} → {diag['target_month']})",
                "subtitle": "Month-over-month revenue delta by category (USD)",
                "chart_kind": "bar",
                "labels": [c["category"] for c in cats],
                "datasets": [
                    {
                        "label": "MoM Revenue Delta ($)",
                        "data": [c["revenue_delta"] for c in cats],
                        "color": "#FF3B30",
                    }
                ],
                "unit": "USD",
                "source_metric": "diagnose_revenue_change.category_deltas",
            }

        # channel_mix
        sales = self.analytics.get_sales_metrics()
        channels = sales["revenue_by_channel"]
        return {
            "chart_id": "channel_mix",
            "title": "Revenue by Sales Channel",
            "subtitle": "Completed order revenue distribution across channels",
            "chart_kind": "doughnut",
            "labels": [c["channel"] for c in channels],
            "datasets": [
                {
                    "label": "Revenue ($)",
                    "data": [c["revenue"] for c in channels],
                    "color": "#32ADE6",
                }
            ],
            "unit": "USD",
            "source_metric": "get_sales_metrics.revenue_by_channel",
        }


chart_service = ChartService()
