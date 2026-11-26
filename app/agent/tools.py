"""Controlled Tool Registry for the AI Data Analyst Agent."""

from __future__ import annotations

import time
from typing import Any, Callable

from app.analytics.charts import ChartService, chart_service
from app.analytics.metrics import AnalyticsService, analytics_service
from app.data.database import DatabaseManager, db_manager


class ToolRegistry:
    """Exposes a controlled, audited set of analytical tools to the AI agent."""

    def __init__(
        self,
        db: DatabaseManager | None = None,
        analytics: AnalyticsService | None = None,
        charts: ChartService | None = None,
    ):
        self.db = db or db_manager
        self.analytics = analytics or analytics_service
        self.charts = charts or chart_service

        self._tools: dict[str, Callable[..., dict[str, Any]]] = {
            "query_data": self.query_data,
            "get_sales_metrics": self.get_sales_metrics,
            "get_top_products": self.get_top_products,
            "get_customer_metrics": self.get_customer_metrics,
            "generate_chart": self.generate_chart,
            "diagnose_revenue_change": self.diagnose_revenue_change,
            "simulate_what_if": self.simulate_what_if,
        }

    def list_tool_schemas(self) -> list[dict[str, Any]]:
        """Return OpenAI/Gemini-compatible tool descriptions for LLM function calling."""
        return [
            {
                "name": "get_sales_metrics",
                "description": "Retrieve total revenue, profit, orders, AOV, monthly revenue trend, and category/channel breakdown.",
                "parameters": {"month": "optional YYYY-MM", "category": "optional category name"},
            },
            {
                "name": "get_top_products",
                "description": "Retrieve highest-revenue products, top-selling products by units, and low-performing products.",
                "parameters": {"top_n": "int (default 5)", "category": "optional category name"},
            },
            {
                "name": "get_customer_metrics",
                "description": "Retrieve total, new, repeat, and inactive customers (who have not purchased recently) plus top customers.",
                "parameters": {"inactive_days": "int (default 60)", "top_n": "int (default 10)"},
            },
            {
                "name": "diagnose_revenue_change",
                "description": "Multi-step root-cause analysis comparing latest month vs prior month across revenue, orders, AOV, discounts, categories, products, and repeat customer activity.",
                "parameters": {"target_month": "optional YYYY-MM", "baseline_month": "optional YYYY-MM"},
            },
            {
                "name": "generate_chart",
                "description": "Dynamically generate a chart from live database metrics.",
                "parameters": {
                    "chart_type": "monthly_revenue | revenue_by_category | top_products | customer_sales_trend | aov_trend | revenue_decline_bridge | channel_mix",
                    "limit": "int (default 5)",
                },
            },
            {
                "name": "simulate_what_if",
                "description": "Simulate projected revenue and profit recovery by adjusting AOV lift, order volume lift, inactive customer win-back, and discount reduction.",
                "parameters": {
                    "aov_lift_pct": "float",
                    "order_volume_lift_pct": "float",
                    "winback_inactive_pct": "float",
                    "discount_reduction_pp": "float",
                },
            },
            {
                "name": "query_data",
                "description": "Execute a read-only SQL SELECT query against the e-commerce SQLite database (tables: customers, products, orders, order_items).",
                "parameters": {"sql": "read-only SELECT query"},
            },
        ]

    def query_data(self, sql: str, max_rows: int = 100) -> dict[str, Any]:
        return self.db.execute_readonly(sql, max_rows=max_rows)

    def get_sales_metrics(self, month: str | None = None, category: str | None = None) -> dict[str, Any]:
        return self.analytics.get_sales_metrics(month=month, category=category)

    def get_top_products(self, top_n: int = 5, category: str | None = None) -> dict[str, Any]:
        return self.analytics.get_product_metrics(top_n=top_n, category=category)

    def get_customer_metrics(self, inactive_days: int = 60, top_n: int = 10) -> dict[str, Any]:
        return self.analytics.get_customer_metrics(inactive_days=inactive_days, top_n=top_n)

    def generate_chart(self, chart_type: str = "monthly_revenue", limit: int = 5) -> dict[str, Any]:
        return self.charts.generate_chart(chart_type=chart_type, limit=limit)

    def diagnose_revenue_change(
        self, target_month: str | None = None, baseline_month: str | None = None
    ) -> dict[str, Any]:
        return self.analytics.diagnose_revenue_change(
            target_month=target_month, baseline_month=baseline_month
        )

    def simulate_what_if(
        self,
        aov_lift_pct: float = 5.0,
        order_volume_lift_pct: float = 10.0,
        winback_inactive_pct: float = 15.0,
        discount_reduction_pp: float = 4.0,
    ) -> dict[str, Any]:
        return self.analytics.simulate_what_if(
            aov_lift_pct=aov_lift_pct,
            order_volume_lift_pct=order_volume_lift_pct,
            winback_inactive_pct=winback_inactive_pct,
            discount_reduction_pp=discount_reduction_pp,
        )

    def execute(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        step_index: int,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Run a controlled tool, returning (result_payload, trace_step)."""
        if tool_name not in self._tools:
            raise ValueError(f"Unknown tool requested: {tool_name}")

        t0 = time.perf_counter()
        try:
            result = self._tools[tool_name](**arguments)
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            sql_text = result.get("sql") if isinstance(result, dict) else None
            summary = self._summarize_result(tool_name, result)
            trace_step = {
                "step": step_index,
                "tool": tool_name,
                "arguments": arguments,
                "duration_ms": duration_ms,
                "status": "ok",
                "summary": summary,
                "sql": sql_text,
            }
            return result, trace_step
        except Exception as exc:
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            trace_step = {
                "step": step_index,
                "tool": tool_name,
                "arguments": arguments,
                "duration_ms": duration_ms,
                "status": "error",
                "summary": str(exc),
                "sql": arguments.get("sql"),
            }
            raise RuntimeError(f"Tool {tool_name} failed: {exc}") from exc

    @staticmethod
    def _summarize_result(tool_name: str, result: dict[str, Any]) -> str:
        if tool_name == "get_sales_metrics":
            kpis = result.get("kpis", {})
            return f"Computed sales KPIs: ${kpis.get('total_revenue', 0):,.2f} across {kpis.get('total_orders', 0)} orders."
        if tool_name == "get_top_products":
            top = result.get("highest_revenue_products", [])
            leader = top[0]["name"] if top else "N/A"
            return f"Ranked {result.get('total_products', 0)} products; #1 by revenue is {leader}."
        if tool_name == "get_customer_metrics":
            s = result.get("summary", {})
            return f"Analyzed {s.get('total_customers', 0)} customers ({s.get('inactive_customers_count', 0)} inactive)."
        if tool_name == "diagnose_revenue_change":
            d = result.get("deltas", {})
            return f"Decomposed {result.get('baseline_month')}→{result.get('target_month')} change ({d.get('revenue_delta_pct', 0):+.2f}%)."
        if tool_name == "generate_chart":
            return f"Built {result.get('chart_kind')} chart '{result.get('title')}' ({len(result.get('labels', []))} points)."
        if tool_name == "simulate_what_if":
            p = result.get("projected", {})
            return f"Simulated recovery: ${p.get('revenue', 0):,.2f} ({p.get('revenue_lift_pct', 0):+.2f}%)."
        if tool_name == "query_data":
            return f"Executed read-only SQL returning {result.get('row_count', 0)} rows."
        return "Completed tool execution."


tool_registry = ToolRegistry()
