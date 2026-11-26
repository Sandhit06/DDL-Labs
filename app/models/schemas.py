"""Strict Pydantic request and response schemas for FastAPI (Pydantic v1 & v2 compatible)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

try:
    from pydantic import field_validator as _field_validator

    def _validate_question(fn):
        return _field_validator("question")(classmethod(fn))
except ImportError:
    from pydantic import validator as _validator

    def _validate_question(fn):
        return _validator("question")(fn)


class AskRequest(BaseModel):
    """Natural-language question submitted to the AI Data Analyst."""

    question: str = Field(..., min_length=2, max_length=600, description="Business question in plain English")
    include_trace: bool = Field(default=True, description="Include Glass-Box tool execution trace")

    @_validate_question
    def strip_question(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Question cannot be blank or whitespace only.")
        return cleaned


class SQLQueryRequest(BaseModel):
    """Read-only SQL query request."""

    sql: str = Field(..., min_length=6, max_length=2000)
    max_rows: int = Field(default=100, ge=1, le=500)


class ChartGenerateRequest(BaseModel):
    """Dynamic chart generation request."""

    chart_type: str = Field(..., description="monthly_revenue | revenue_by_category | top_products | customer_sales_trend | aov_trend | revenue_decline_bridge | channel_mix")
    limit: int = Field(default=5, ge=1, le=24)


class WhatIfRequest(BaseModel):
    """Executive What-If Revenue Recovery Simulator inputs."""

    aov_lift_pct: float = Field(default=5.0, ge=-30.0, le=50.0)
    order_volume_lift_pct: float = Field(default=10.0, ge=-40.0, le=80.0)
    winback_inactive_pct: float = Field(default=15.0, ge=0.0, le=100.0)
    discount_reduction_pp: float = Field(default=4.0, ge=0.0, le=20.0)


class ToolTraceStep(BaseModel):
    """Single step in the Glass-Box Agent Execution Trace."""

    step: int
    tool: str
    arguments: dict[str, Any]
    duration_ms: float
    status: str
    summary: str
    sql: str | None = None


class GroundingReport(BaseModel):
    """Numerical grounding verification report for an AI answer."""

    score_pct: float
    verified_numbers: int
    total_numbers_checked: int
    unverified_numbers: list[str]
    status: str


class AskResponse(BaseModel):
    """Structured response from the AI Data Analyst Agent."""

    question: str
    supported: bool
    intent: str
    answer: str
    insights: list[str]
    data: dict[str, Any]
    chart: dict[str, Any] | None = None
    grounding: GroundingReport
    trace: list[ToolTraceStep]
    llm_metadata: dict[str, Any]
