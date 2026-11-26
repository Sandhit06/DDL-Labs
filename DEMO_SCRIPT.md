# PulseBI — 3-Minute Demo Video Walkthrough Script (Section 16)

1. **Application Startup (0:00 – 0:25)**
   - Run `uvicorn app.main:app --reload --port 8000` in terminal.
   - Show `/api/health` and the automatic ETL startup ingesting 4,952 raw CSV rows into 4,945 clean SQLite rows (removing 5 duplicates, imputing 5 nulls, quarantining 2 corrupt rows).

2. **Executive Dashboard (0:25 – 0:55)**
   - Open `http://localhost:8000` (PulseBI Studio).
   - Walk through the 4 KPI cards (Total Revenue `$519,045.25`, Completed Orders `1,685`, Customers `260`, AOV `$308.04`) and 4 live charts (Monthly Revenue, Revenue by Category, Top 6 Products, Customer & Order Volume Trend).
   - Toggle Light/Dark Liquid Glass theme briefly to highlight UI polish.

3. **AI Question + Multi-Step Root-Cause Analysis + Glass-Box Trace (0:55 – 1:45)**
   - Click **"Why did revenue decline last month?"**.
   - Highlight the **100% Grounded (24/24 figures verified)** badge, the volume vs. AOV revenue bridge, category/SKU drop, and repeat-customer decline.
   - Click **Inspect Trace (4)** to open the swipeable spring-physics Glass-Box Trace Drawer showing all 4 tools (`get_sales_metrics`, `diagnose_revenue_change`, `get_customer_metrics`, `generate_chart`) with execution latency in ms.

4. **Dynamic Chart Generation & Core BI Questions (1:45 – 2:15)**
   - Click **"Top 5 products by revenue"** and **"Show monthly revenue as a chart"** to show dynamic Chart.js visualizations generated live from SQLite.

5. **Standout Feature: What-If Revenue Recovery Studio (2:15 – 2:40)**
   - Switch to **What-If Studio**, click **Balanced Recovery**, and drag the sliders to show real-time projected revenue, incremental profit, and gap recovery against the Oct 2026 baseline.

6. **Unsupported Question & SQL Injection Guardrail (2:40 – 3:00)**
   - Click **Test Unsupported Query** ("What is the weather in Tokyo today?") → show safe rejection without hallucination.
   - Switch to **Data & SQL** → click **Test DROP TABLE Block** → show `403 UNSAFE_SQL_QUERY` guardrail and ETL Audit table.
