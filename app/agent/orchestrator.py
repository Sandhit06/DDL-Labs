"""AI Data Analyst Agent Orchestrator.

Handles:
1. Input validation & unsupported/out-of-scope question guardrails
2. Intent routing & controlled tool selection
3. Multi-step root-cause investigation ("Why did revenue decline last month?")
4. Dynamic chart generation ("Show me monthly revenue as a chart")
5. LLM synthesis (with deterministic grounded fallback) + Numerical Grounding Verifier
"""

from __future__ import annotations

import re
from typing import Any

from app.agent.llm_client import LLMClient, llm_client
from app.agent.tools import ToolRegistry, tool_registry
from app.agent.verifier import verify_grounding

UNSUPPORTED_PATTERNS = re.compile(
    r"\b(weather|forecast|temperature|stock price|bitcoin|crypto|election|president|"
    r"salary|payroll|hr policy|employee|recipe|joke|poem|horoscope|football|cricket|"
    r"drop table|delete from|truncate|update orders|insert into)\b",
    re.IGNORECASE,
)

DOMAIN_KEYWORDS = re.compile(
    r"\b(revenue|sales|order|orders|aov|average order|product|products|sku|category|categories|"
    r"customer|customers|buyer|buyers|inactive|churn|repeat|new customer|top|best|worst|low|"
    r"month|monthly|trend|decline|drop|fell|decrease|why|chart|graph|plot|visual|visualize|"
    r"profit|margin|discount|channel|simulate|what if|recovery|kpi|summary|overview|dashboard)\b",
    re.IGNORECASE,
)


def _extract_top_n(question: str, default: int = 5) -> int:
    match = re.search(r"\btop\s+(\d{1,2})\b", question, re.IGNORECASE)
    if match:
        return max(1, min(20, int(match.group(1))))
    return default


def _extract_days(question: str, default: int = 60) -> int:
    match = re.search(r"\b(\d{1,3})\s+days?\b", question, re.IGNORECASE)
    if match:
        return max(7, min(365, int(match.group(1))))
    return default


class AgentOrchestrator:
    """Coordinates controlled tool calling, multi-step analysis, and grounded synthesis."""

    def __init__(
        self,
        tools: ToolRegistry | None = None,
        llm: LLMClient | None = None,
    ):
        self.tools = tools or tool_registry
        self.llm = llm or llm_client

    def ask(self, question: str, include_trace: bool = True) -> dict[str, Any]:
        q = question.strip()
        q_lower = q.lower()
        trace: list[dict[str, Any]] = []

        # 1. Unsupported / out-of-scope / destructive guardrail
        if UNSUPPORTED_PATTERNS.search(q) or not DOMAIN_KEYWORDS.search(q):
            answer = (
                "I cannot answer that question because it falls outside the e-commerce business dataset "
                "(or requests an unsupported operation). I only have verified access to customers, products, "
                "orders, and sales transactions (2025-11 through 2026-10). Try asking about monthly revenue, "
                "top products, category performance, inactive customers, or why revenue declined last month."
            )
            return {
                "question": q,
                "supported": False,
                "intent": "unsupported_or_out_of_scope",
                "answer": answer,
                "insights": [
                    "Supported domains: Sales & Revenue, Orders & AOV, Product Performance, Customer Retention, and Dynamic Charts.",
                    "Write or schema-modifying SQL operations are strictly blocked by the read-only guardrail.",
                ],
                "data": {},
                "chart": None,
                "grounding": verify_grounding(answer, {}),
                "trace": [],
                "llm_metadata": {**self.llm.get_provider_info(), "llm_called": False, "fallback_used": False},
            }

        # 2. Intent classification & multi-step execution
        wants_chart = bool(re.search(r"\b(chart|graph|plot|visual|visualize|diagram)\b", q_lower))
        is_root_cause = bool(
            re.search(r"\b(why|decline|declined|drop|dropped|fell|decrease|decreased|cause|dip)\b", q_lower)
        )
        is_what_if = bool(re.search(r"\b(what if|simulate|simulation|recover|recovery)\b", q_lower))
        is_inactive_or_customer = bool(
            re.search(r"\b(inactive|not purchased|haven't purchased|churn|repeat customer|new customer|top customer|customers?)\b", q_lower)
        )
        is_low_product = bool(re.search(r"\b(low[- ]performing|worst|bottom|lowest|underperforming)\b", q_lower))
        is_top_product = bool(re.search(r"\b(product|products|sku|best[- ]selling|top[- ]selling)\b", q_lower))
        is_category = bool(re.search(r"\b(category|categories)\b", q_lower))
        is_monthly = bool(re.search(r"\b(month|monthly|trend|over time)\b", q_lower))
        is_channel = bool(re.search(r"\b(channel|channels|web|mobile|marketplace)\b", q_lower))

        tool_data: dict[str, Any] = {}
        chart_payload: dict[str, Any] | None = None
        step = 1

        # --- Route A: Multi-Step Root-Cause Analysis ---
        if is_root_cause:
            intent = "multi_step_revenue_diagnosis"
            sales_res, s1 = self.tools.execute("get_sales_metrics", {}, step)
            trace.append(s1)
            step += 1

            diag_res, s2 = self.tools.execute("diagnose_revenue_change", {}, step)
            trace.append(s2)
            step += 1

            cust_res, s3 = self.tools.execute("get_customer_metrics", {"inactive_days": 60, "top_n": 5}, step)
            trace.append(s3)
            step += 1

            chart_payload, s4 = self.tools.execute("generate_chart", {"chart_type": "revenue_decline_bridge"}, step)
            trace.append(s4)

            tool_data = {
                "diagnosis": diag_res,
                "customer_summary": cust_res["summary"],
                "inactive_threshold_days": cust_res["inactive_threshold_days"],
                "latest_kpis": sales_res["kpis"],
            }
            d = diag_res["deltas"]
            base = diag_res["baseline"]
            curr = diag_res["target"]
            ca = diag_res["customer_activity"]
            worst_cat = diag_res["category_deltas"][0]
            second_cat = diag_res["category_deltas"][1] if len(diag_res["category_deltas"]) > 1 else None
            worst_prod = diag_res["top_declining_products"][0]

            fallback_answer = (
                f"Revenue declined by ${abs(d['revenue_delta']):,.2f} ({d['revenue_delta_pct']}%) "
                f"in {curr['month']} (${curr['revenue']:,.2f}) compared to {base['month']} (${base['revenue']:,.2f}). "
                f"Three primary factors drove this drop: (1) completed orders fell by {abs(d['orders_delta'])} orders "
                f"({d['orders_delta_pct']}%), contributing ${d['volume_effect_usd']:,.2f} to the decline; "
                f"(2) Average Order Value dropped from ${base['aov']:,.2f} to ${curr['aov']:,.2f} "
                f"({d['aov_delta_pct']}%) as average discounts rose by +{d['discount_delta_pp']} percentage points "
                f"to {curr['avg_discount_pct']}%; and (3) {worst_cat['category']} saw the steepest category contraction "
                f"(${worst_cat['revenue_delta']:,.2f}, {worst_cat['revenue_delta_pct']}%)."
            )
            fallback_insights = [
                f"Volume vs. Price Bridge: Lower order volume accounted for ${d['volume_effect_usd']:,.2f} while lower AOV accounted for ${d['aov_effect_usd']:,.2f}.",
                f"Category & SKU Drag: {worst_cat['category']} dropped ${abs(worst_cat['revenue_delta']):,.2f}"
                + (f" and {second_cat['category']} dropped ${abs(second_cat['revenue_delta']):,.2f}" if second_cat and second_cat["revenue_delta"] < 0 else "")
                + f"; {worst_prod['name']} had the largest SKU drop (${worst_prod['revenue_delta']:,.2f}).",
                f"Customer Retention Signal: Repeat-customer orders fell from {ca['prev_repeat_orders']} to {ca['curr_repeat_orders']} ({ca['repeat_orders_delta']} orders), with {cust_res['summary']['inactive_customers_count']} customers now inactive (60+ days).",
            ]

        # --- Route B: What-If Simulation ---
        elif is_what_if:
            intent = "what_if_simulation"
            sim_res, s1 = self.tools.execute(
                "simulate_what_if",
                {
                    "aov_lift_pct": 6.0,
                    "order_volume_lift_pct": 12.0,
                    "winback_inactive_pct": 15.0,
                    "discount_reduction_pp": 4.0,
                },
                step,
            )
            trace.append(s1)
            step += 1
            chart_payload, s2 = self.tools.execute("generate_chart", {"chart_type": "monthly_revenue"}, step)
            trace.append(s2)

            tool_data = {"simulation": sim_res}
            b = sim_res["baseline"]
            p = sim_res["projected"]
            fallback_answer = (
                f"Under a balanced recovery plan (+12% order volume, +6% AOV, 15% inactive win-back, and -4pp discount rate), "
                f"projected monthly revenue reaches ${p['revenue']:,.2f} (+${p['incremental_revenue']:,.2f}, +{p['revenue_lift_pct']}% vs. {sim_res['baseline_month']}), "
                f"recovering {p['gap_recovery_pct']}% of the ${b['gap_to_prior_month']:,.2f} gap to {sim_res['prior_peak_month']}."
            )
            fallback_insights = [
                f"Projected Orders: {p['orders']} total orders (including {p['winback_orders_added']} reactivated inactive customers).",
                f"Projected AOV: ${p['aov']:,.2f} vs. ${b['aov']:,.2f} baseline.",
                f"Projected Profit Lift: +${p['incremental_profit']:,.2f} incremental gross profit.",
            ]

        # --- Route C: Customer Metrics / Inactive Customers ---
        elif is_inactive_or_customer and not is_category:
            intent = "customer_analysis"
            days = _extract_days(q, default=60)
            top_n = _extract_top_n(q, default=5)
            cust_res, s1 = self.tools.execute("get_customer_metrics", {"inactive_days": days, "top_n": top_n}, step)
            trace.append(s1)
            step += 1

            if wants_chart or "trend" in q_lower:
                chart_payload, s2 = self.tools.execute("generate_chart", {"chart_type": "customer_sales_trend"}, step)
                trace.append(s2)

            tool_data = {"customers": cust_res}
            s = cust_res["summary"]
            if "inactive" in q_lower or "not purchased" in q_lower or "churn" in q_lower:
                sample = cust_res["inactive_customers"][:5]
                names = ", ".join(
                    f"{c['name']} (${c['total_spent']:,.2f}, last order {c['last_order_date'] or 'never'})"
                    for c in sample
                )
                fallback_answer = (
                    f"{s['inactive_customers_count']} out of {s['total_customers']} customers have not made a completed purchase "
                    f"in the past {days} days (cutoff {cust_res['cutoff_date']}). Highest-value inactive accounts include: {names}."
                )
                fallback_insights = [
                    f"Repeat Customer Rate: {s['repeat_rate_pct']}% ({s['repeat_customers']} repeat vs. {s['one_time_customers']} one-time buyers).",
                    f"Latest-Month New Customers: {s['new_customers_latest_month']} first-time buyers acquired.",
                    f"Win-Back Opportunity: {s['inactive_customers_count']} inactive accounts can be targeted in the What-If Recovery Simulator to quantify reactivation impact.",
                ]
            else:
                top_c = cust_res["top_customers"][:top_n]
                top_list = ", ".join(f"{c['name']} (${c['total_spent']:,.2f}, {c['order_count']} orders)" for c in top_c)
                fallback_answer = (
                    f"Out of {s['total_customers']} total customers ({s['purchasing_customers']} active purchasers), "
                    f"{s['repeat_customers']} are repeat buyers ({s['repeat_rate_pct']}% repeat rate) and "
                    f"{s['inactive_customers_count']} are inactive ({days}+ days). Top {len(top_c)} customers by spend: {top_list}."
                )
                fallback_insights = [
                    f"Top VIP Account: {top_c[0]['name']} ({top_c[0]['region']}) spent ${top_c[0]['total_spent']:,.2f} across {top_c[0]['order_count']} orders.",
                    f"Customer Lifecycle Split: {s['repeat_customers']} repeat, {s['one_time_customers']} one-time, and {s['new_customers_latest_month']} new in the latest month.",
                    f"Churn Watchlist: {s['inactive_customers_count']} accounts have had no completed order since {cust_res['cutoff_date']}.",
                ]

        # --- Route D: Product Performance (Top / Low-Performing) ---
        elif is_top_product or is_low_product:
            intent = "product_performance"
            top_n = _extract_top_n(q, default=5)
            prod_res, s1 = self.tools.execute("get_top_products", {"top_n": top_n}, step)
            trace.append(s1)
            step += 1

            if wants_chart or True:
                chart_payload, s2 = self.tools.execute("generate_chart", {"chart_type": "top_products", "limit": top_n}, step)
                trace.append(s2)

            tool_data = {"products": prod_res}
            if is_low_product:
                lows = prod_res["low_performing_products"]
                items_str = "; ".join(
                    f"{p['name']} (${p['revenue']:,.2f}, {p['units_sold']} units)" for p in lows
                )
                fallback_answer = f"The {len(lows)} lowest-performing products by revenue are: {items_str}."
                fallback_insights = [
                    f"Lowest Revenue SKU: {lows[0]['name']} ({lows[0]['category']}) generated ${lows[0]['revenue']:,.2f} across {lows[0]['units_sold']} units.",
                    f"Catalog Benchmark: Top SKU {prod_res['highest_revenue_products'][0]['name']} generated ${prod_res['highest_revenue_products'][0]['revenue']:,.2f}.",
                    "Recommendation: Bundle low-velocity SKUs as cart add-ons or review pricing/placement.",
                ]
            else:
                tops = prod_res["highest_revenue_products"]
                items_str = "; ".join(
                    f"#{idx + 1} {p['name']} (${p['revenue']:,.2f}, {p['units_sold']} units)"
                    for idx, p in enumerate(tops)
                )
                fallback_answer = f"The top {len(tops)} products by revenue are: {items_str}."
                top_units = prod_res["top_selling_products"][0]
                fallback_insights = [
                    f"Revenue Leader: {tops[0]['name']} ({tops[0]['category']}) generated ${tops[0]['revenue']:,.2f} with a {tops[0]['margin_pct']}% gross margin.",
                    f"Highest Unit Volume: {top_units['name']} led with {top_units['units_sold']} units sold.",
                    f"Lowest Performer: {prod_res['low_performing_products'][0]['name']} generated ${prod_res['low_performing_products'][0]['revenue']:,.2f}.",
                ]

        # --- Route E: Category Revenue ---
        elif is_category:
            intent = "category_analysis"
            sales_res, s1 = self.tools.execute("get_sales_metrics", {}, step)
            trace.append(s1)
            step += 1
            chart_payload, s2 = self.tools.execute("generate_chart", {"chart_type": "revenue_by_category"}, step)
            trace.append(s2)

            tool_data = {"sales": sales_res, "category_lead_usd": round(sales_res["revenue_by_category"][0]["revenue"] - sales_res["revenue_by_category"][1]["revenue"], 2) if len(sales_res["revenue_by_category"]) > 1 else 0.0}
            cats = sales_res["revenue_by_category"]
            leader = cats[0]
            runner_up = cats[1]
            summary_str = "; ".join(f"{c['category']}: ${c['revenue']:,.2f} ({c['revenue_share_pct']}%)" for c in cats)
            fallback_answer = (
                f"{leader['category']} generated the most revenue at ${leader['revenue']:,.2f} "
                f"({leader['revenue_share_pct']}% of total revenue across {leader['orders']} orders). "
                f"Full breakdown: {summary_str}."
            )
            fallback_insights = [
                f"Top Category Lead: {leader['category']} outperformed #{2} {runner_up['category']} (${runner_up['revenue']:,.2f}) by ${leader['revenue'] - runner_up['revenue']:,.2f}.",
                f"Profit Contribution: {leader['category']} delivered ${leader['profit']:,.2f} in gross profit.",
                f"Smallest Category: {cats[-1]['category']} accounted for ${cats[-1]['revenue']:,.2f} ({cats[-1]['revenue_share_pct']}%).",
            ]

        # --- Route F: Channel Mix ---
        elif is_channel:
            intent = "channel_analysis"
            sales_res, s1 = self.tools.execute("get_sales_metrics", {}, step)
            trace.append(s1)
            step += 1
            chart_payload, s2 = self.tools.execute("generate_chart", {"chart_type": "channel_mix"}, step)
            trace.append(s2)
            tool_data = {"sales": sales_res, "category_lead_usd": round(sales_res["revenue_by_category"][0]["revenue"] - sales_res["revenue_by_category"][1]["revenue"], 2) if len(sales_res["revenue_by_category"]) > 1 else 0.0}
            chans = sales_res["revenue_by_channel"]
            ch_str = "; ".join(f"{c['channel']}: ${c['revenue']:,.2f} ({c['orders']} orders)" for c in chans)
            fallback_answer = f"Revenue by sales channel: {ch_str}."
            fallback_insights = [
                f"Primary Channel: {chans[0]['channel']} leads with ${chans[0]['revenue']:,.2f} across {chans[0]['orders']} orders.",
            ]

        # --- Route G: Monthly Revenue / Dynamic Chart / General Sales Overview ---
        else:
            intent = "monthly_revenue_and_sales"
            sales_res, s1 = self.tools.execute("get_sales_metrics", {}, step)
            trace.append(s1)
            step += 1

            chart_type = "aov_trend" if "aov" in q_lower or "average order" in q_lower else "monthly_revenue"
            if wants_chart or is_monthly or "aov" in q_lower:
                chart_payload, s2 = self.tools.execute("generate_chart", {"chart_type": chart_type}, step)
                trace.append(s2)

            tool_data = {"sales": sales_res, "category_lead_usd": round(sales_res["revenue_by_category"][0]["revenue"] - sales_res["revenue_by_category"][1]["revenue"], 2) if len(sales_res["revenue_by_category"]) > 1 else 0.0}
            kpis = sales_res["kpis"]
            monthly = sales_res["monthly_revenue"]
            peak = max(monthly, key=lambda m: m["revenue"])
            latest = monthly[-1]
            fallback_answer = (
                f"Across the 12-month period, total completed revenue was ${kpis['total_revenue']:,.2f} "
                f"from {kpis['total_orders']} orders (AOV: ${kpis['average_order_value']:,.2f}, gross margin: {kpis['gross_margin_pct']}%). "
                f"Peak revenue occurred in {peak['month']} (${peak['revenue']:,.2f}), while the latest month ({latest['month']}) "
                f"recorded ${latest['revenue']:,.2f} ({kpis['mom_revenue_change_pct']:+.2f}% MoM)."
            )
            fallback_insights = [
                f"Peak Month: {peak['month']} reached ${peak['revenue']:,.2f} across {peak['orders']} orders.",
                f"Latest Month ({latest['month']}): ${latest['revenue']:,.2f} revenue, {latest['orders']} orders, and ${latest['aov']:,.2f} AOV.",
                f"Overall Profitability: ${kpis['total_profit']:,.2f} gross profit ({kpis['gross_margin_pct']}% margin).",
            ]

        # 3. Optional LLM refinement (graceful fallback if no API key or API failure)
        final_answer, final_insights, llm_meta = self.llm.summarize_grounded_results(
            question=q,
            intent=intent,
            tool_results=tool_data,
            fallback_answer=fallback_answer,
            fallback_insights=fallback_insights,
        )

        # 4. Run Numerical Grounding Verifier
        combined_text = final_answer + " " + " ".join(final_insights)
        grounding = verify_grounding(combined_text, tool_data)

        # The verifier is an enforcement boundary, not just a UI badge. If an
        # LLM invents a figure, discard its entire narrative and use the
        # deterministic copy built from the same tool results.
        if grounding["status"] not in ("verified", "no_numeric_claims"):
            final_answer, final_insights = fallback_answer, fallback_insights
            grounding = verify_grounding(
                final_answer + " " + " ".join(final_insights), tool_data
            )
            llm_meta = {
                **llm_meta,
                "fallback_used": True,
                "fallback_reason": "LLM output contained unverified numeric claims.",
            }

        return {
            "question": q,
            "supported": True,
            "intent": intent,
            "answer": final_answer,
            "insights": final_insights,
            "data": tool_data,
            "chart": chart_payload,
            "grounding": grounding,
            "trace": trace if include_trace else [],
            "llm_metadata": llm_meta,
        }


agent_orchestrator = AgentOrchestrator()
