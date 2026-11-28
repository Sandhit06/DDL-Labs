# Solution Executive Summary

- **Assignment:** DDL Labs Technical Assignment — AI Data Analyst & Business Intelligence Agent
- **Submission deadline:** 26 November 2026
- **Submission method:**  GitHub repository

## Executive Summary (500 Words)

PulseBI is a business intelligence application developed for the DDL Labs AI Data Analyst and Business Intelligence Agent assignment. It helps retail teams review sales and customer performance, ask questions in plain language, and explore possible recovery scenarios. The application runs locally on the supplied sample data; an LLM key is optional.

The pipeline reads four CSV files containing customers, products, orders, and order items. Pandas normalizes dates and categories, removes duplicate records, fills missing values where appropriate, validates identifiers and numeric fields, and quarantines invalid rows. It enriches order items with cost and profit, reconciles order totals with cleaned line items, and logs per table ingestion results. The supplied dataset spans November 2025 through October 2026. A sample run processes 4,952 raw rows into 4,945 clean rows, removing five duplicates, imputing five values, and quarantining two invalid rows.

Cleaned records are stored in an indexed, normalized SQLite database. The analytics layer computes revenue, profit, gross margin, completed orders, average order value, customer lifecycle segments, product rankings, and channel and category performance from SQL queries. The dashboard presents the core KPIs and four charts. Additional endpoints support metrics, dynamic chart specifications, read only SQL, data quality reporting, and scenario simulation. On the bundled data, completed revenue is $519,045.25 from 1,685 orders, with a $308.04 average order value. These values are computed at runtime.

The analyst routes questions with explicit intent rules and selects from seven controlled functions. These cover sales, customers, products, categories, channels, charts, revenue diagnosis, and what if analysis. For a decline question, several tools compare the latest two months, separate order volume and average order value effects, and examine discounts, cancellations, category and product movements, and repeat customer activity. It returns the answer, relevant data, optional chart, and an execution trace. Unsupported topics are rejected before analytics tools run.

Gemini, OpenAI, and Anthropic can optionally refine response wording through REST APIs. The language model does not select tools or write SQL. When credentials are absent or a provider call fails, deterministic summaries keep the application usable. A numerical verifier checks answer figures against tool outputs and replaces unverified LLM responses with deterministic summaries. SQL access accepts a single read only SELECT or WITH query, applies row limits, and blocks write and schema changing operations.

FastAPI, Pydantic, Uvicorn, Pandas, NumPy, SQLite, HTTPX, and a responsive HTML, CSS, and JavaScript interface make up the stack. Chart.js renders visuals; Docker Compose supports container startup. The interface includes light and dark appearances, accessible focus, motion and transparency preferences, a revenue recovery studio, and a trace drawer. The 22 tests cover ETL, analytics, APIs, agent workflows, grounding fallback, input validation, and SQL guardrails.

The design favors reproducibility and transparent calculations. Key tradeoffs remain: routing is rule based, SQLite suits single node evaluation, sample data is static, browser libraries load from CDNs, and numeric verification cannot establish qualitative causality. Production deployment would require authentication, stronger operational controls, persistent database hosting, and broader question understanding. Its modular API keeps responsibilities clear for local evaluation.
