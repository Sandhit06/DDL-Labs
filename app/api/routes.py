"""FastAPI REST API routes for PulseBI."""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.agent.orchestrator import agent_orchestrator
from app.analytics.charts import SUPPORTED_CHART_TYPES, chart_service
from app.analytics.metrics import analytics_service
from app.core.config import settings
from app.core.exceptions import PulseBIError
from app.data.database import db_manager
from app.models.schemas import (
    AskRequest,
    AskResponse,
    ChartGenerateRequest,
    SQLQueryRequest,
    WhatIfRequest,
)

router = APIRouter(prefix="/api", tags=["PulseBI"])


@router.get("/health")
def health_check() -> dict[str, Any]:
    """System health, database connectivity, and active LLM provider metadata."""
    counts = db_manager.execute_readonly(
        """
        SELECT
            (SELECT COUNT(*) FROM customers) AS customers,
            (SELECT COUNT(*) FROM products) AS products,
            (SELECT COUNT(*) FROM orders) AS orders,
            (SELECT COUNT(*) FROM order_items) AS order_items
        """
    )["rows"][0]
    return {
        "status": "healthy",
        "app": settings.app_name,
        "version": settings.app_version,
        "database": "SQLite",
        "record_counts": counts,
        "llm": settings.active_llm_info,
    }


@router.get("/dashboard")
def get_dashboard_overview() -> dict[str, Any]:
    """Unified payload for the Executive Dashboard (KPIs, 4 core charts, customer summary, diagnosis, data quality)."""
    sales = analytics_service.get_sales_metrics()
    customers = analytics_service.get_customer_metrics()
    products = analytics_service.get_product_metrics(top_n=6)
    diagnosis = analytics_service.diagnose_revenue_change()
    quality = analytics_service.get_data_quality_report()

    return {
        "kpis": {
            **sales["kpis"],
            "total_customers": customers["summary"]["total_customers"],
            "repeat_rate_pct": customers["summary"]["repeat_rate_pct"],
            "inactive_customers_count": customers["summary"]["inactive_customers_count"],
        },
        "charts": {
            "monthly_revenue": chart_service.generate_chart("monthly_revenue"),
            "revenue_by_category": chart_service.generate_chart("revenue_by_category"),
            "top_products": chart_service.generate_chart("top_products", limit=6),
            "customer_sales_trend": chart_service.generate_chart("customer_sales_trend"),
        },
        "customers": customers,
        "products": products,
        "diagnosis": diagnosis,
        "data_quality": quality,
        "llm": settings.active_llm_info,
    }


@router.get("/metrics/sales")
def get_sales_metrics(
    month: str | None = Query(default=None),
    category: str | None = Query(default=None, max_length=60),
) -> dict[str, Any]:
    if month and not re.fullmatch(r"\d{4}-\d{2}", month):
        raise HTTPException(status_code=422, detail="month must be in YYYY-MM format")
    return analytics_service.get_sales_metrics(month=month, category=category)


@router.get("/metrics/customers")
def get_customer_metrics(
    inactive_days: int = Query(default=60, ge=7, le=365),
    top_n: int = Query(default=10, ge=1, le=50),
) -> dict[str, Any]:
    return analytics_service.get_customer_metrics(inactive_days=inactive_days, top_n=top_n)


@router.get("/metrics/products")
def get_product_metrics(
    top_n: int = Query(default=5, ge=1, le=24),
    category: str | None = Query(default=None, max_length=60),
) -> dict[str, Any]:
    return analytics_service.get_product_metrics(top_n=top_n, category=category)


@router.get("/metrics/diagnosis")
def get_revenue_diagnosis(
    target_month: str | None = Query(default=None),
    baseline_month: str | None = Query(default=None),
) -> dict[str, Any]:
    for label, val in (("target_month", target_month), ("baseline_month", baseline_month)):
        if val and not re.fullmatch(r"\d{4}-\d{2}", val):
            raise HTTPException(status_code=422, detail=f"{label} must be in YYYY-MM format")
    return analytics_service.diagnose_revenue_change(
        target_month=target_month, baseline_month=baseline_month
    )


@router.post("/charts/generate")
def generate_dynamic_chart(payload: ChartGenerateRequest) -> dict[str, Any]:
    if payload.chart_type.strip().lower() not in SUPPORTED_CHART_TYPES:
        raise PulseBIError(
            f"Unsupported chart_type '{payload.chart_type}'. Supported types: {sorted(SUPPORTED_CHART_TYPES)}",
            status_code=400,
            code="INVALID_CHART_TYPE",
        )
    return chart_service.generate_chart(chart_type=payload.chart_type, limit=payload.limit)


@router.post("/agent/ask", response_model=AskResponse)
def ask_agent(payload: AskRequest) -> dict[str, Any]:
    return agent_orchestrator.ask(question=payload.question, include_trace=payload.include_trace)


@router.post("/simulator/what-if")
def run_what_if_simulation(payload: WhatIfRequest) -> dict[str, Any]:
    return analytics_service.simulate_what_if(
        aov_lift_pct=payload.aov_lift_pct,
        order_volume_lift_pct=payload.order_volume_lift_pct,
        winback_inactive_pct=payload.winback_inactive_pct,
        discount_reduction_pp=payload.discount_reduction_pp,
    )


@router.get("/data/quality")
def get_data_quality() -> dict[str, Any]:
    return analytics_service.get_data_quality_report()


@router.post("/data/query")
def run_readonly_sql(payload: SQLQueryRequest) -> dict[str, Any]:
    return db_manager.execute_readonly(payload.sql, max_rows=payload.max_rows)
