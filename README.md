<h1 align="center">PulseBI</h1> 
<img width="1774" height="887" alt="PulseBI Executive Intelligence Dashboard" src="https://github.com/user-attachments/assets/cc924161-e21c-48c4-80ff-fab49f5f14a9" />

PulseBI is an AI-assisted business intelligence app for an e-commerce retailer. It ingests customer, product, order, and order-item CSV files, cleans them into a local SQLite database, and serves dashboard metrics and natural-language analysis through a FastAPI API and browser UI.

The project was built for the DDL Labs **AI Data Analyst & Business Intelligence Agent** take-home assignment. Its focus is reproducible data processing, business metrics, controlled database access, grounded answers, clear error handling, and a runnable local project.

## Video
https://drive.google.com/file/d/1f87C913QV3mSnBHSA5rxZcDgPlDKzkd_/view?usp=sharing

## Contents

- [What the app does](#what-the-app-does)
- [Assignment coverage](#assignment-coverage)
- [Technology stack](#technology-stack)
- [Architecture](#architecture)
- [Data model and calculations](#data-model-and-calculations)
- [Agent and grounding approach](#agent-and-grounding-approach)
- [API reference](#api-reference)
- [Run locally](#run-locally)
- [Run with Docker](#run-with-docker)
- [Configuration](#configuration)
- [Tests and verification](#tests-and-verification)
- [Repository layout](#repository-layout)
- [Known limitations and tradeoffs](#known-limitations-and-tradeoffs)
- [Troubleshooting](#troubleshooting)

## What the app does

- **Executive dashboard:** Revenue, profit, gross margin, completed orders, active and total customers, average order value, repeat rate, and inactive customer counts. Charts show monthly revenue and profit, category revenue, highest-revenue products, and monthly customers and orders.
- **Customer and product analytics:** Customer cohorts, top spenders, inactive accounts, highest-revenue products, top-selling products by units, and low-performing products.
- **Natural-language analyst:** Answers common sales, customer, product, category, channel, monthly trend, revenue-diagnosis, and what-if questions using analytics results from SQLite.
- **Multi-step revenue diagnosis:** Compares the two latest months and decomposes the revenue movement into order-volume and average-order-value effects. It also examines discounting, cancellations/refunds, categories, products, and repeat-customer activity.
- **Dynamic charts:** Returns chart specifications based on current database query results; the browser renders them with Chart.js.
- **Revenue recovery simulator:** Recalculates projected revenue and profit from adjustable order volume, average order value, inactive-customer win-back, and discount assumptions.
- **Read-only SQL explorer:** Allows a single `SELECT` or `WITH` query against the database, with row limits and write-operation guardrails.
- **Data quality view:** Shows ingestion counts for raw, cleaned, duplicate, imputed, and quarantined records.
- **Light and dark glass UI:** Responsive single-page interface with keyboard-accessible controls, reduced-motion support, and a trace drawer for tool execution.

The bundled sample data is deterministic and spans **November 2025 through October 2026**. On first startup, the app ingests the CSV files and initializes `data/pulsebi.db`. If any required CSV file is missing, the generator recreates the raw dataset before ingestion.

## Assignment coverage

| Assignment requirement | PulseBI implementation |
| --- | --- |
| Ingest, clean, validate, deduplicate, and handle missing data | `app/data/ingestion.py`, with a per-table `ingestion_audit` record |
| Sales, customer, and product analytics | `app/analytics/metrics.py` |
| Natural-language questions and controlled tools | `app/agent/orchestrator.py` and `app/agent/tools.py` |
| LLM/provider integration and error handling | `app/agent/llm_client.py`; deterministic response fallback when no key is set or the provider fails |
| Grounded answers and unsupported-question handling | `app/agent/verifier.py` and the orchestrator's supported-domain guard |
| Dashboard, visualizations, and dynamic charts | `/api/dashboard`, `/api/charts/generate`, and `frontend/index.html` |
| Multi-step revenue analysis | `diagnose_revenue_change()` and the revenue-decline agent route |
| Backend API and validation | FastAPI routes in `app/api/routes.py` and Pydantic models in `app/models/schemas.py` |
| Tests for processing, calculations, APIs, and agent behavior | `tests/` |
| Local run documentation | This README and `.env.example` |

## Technology stack

| Area | Technology |
| --- | --- |
| Runtime | Python 3.11+ |
| API | FastAPI, Uvicorn, Pydantic 2 |
| ETL and data handling | Pandas, NumPy |
| Analytical store | SQLite (Python standard library `sqlite3`) |
| LLM connectivity | HTTPX REST calls to Gemini, OpenAI, or Anthropic |
| Browser UI | HTML, CSS, JavaScript, Tailwind CSS CDN, Chart.js 4 CDN |
| Tests | pytest and Python `unittest` |
| Container | Docker and Docker Compose |

The app does not require an LLM key to start. Without one, responses use deterministic, rule-based routing and templated summaries built from analytics results.

## Architecture

```text
Browser (frontend/index.html)
        | HTTP / JSON
        v
FastAPI (app/main.py, app/api/routes.py)
        |                    \
        |                     +--> LLMClient (optional narrative refinement)
        v
AgentOrchestrator --> ToolRegistry --> AnalyticsService / ChartService
        |                                      |
        +--> numerical grounding verifier      v
                                           DatabaseManager
                                                |
                                                v
                                            SQLite DB
                                                ^
                                                |
CSV files --> Pandas ingestion and validation
```

### Main modules

- `app/main.py` creates the FastAPI application, loads the frontend, registers error handlers, and initializes data during application lifespan startup.
- `app/core/config.py` loads `.env` settings and resolves the database, data, and provider configuration.
- `app/data/generator.py` creates the reproducible sample CSV files, including deliberately dirty records used to exercise ETL handling.
- `app/data/ingestion.py` normalizes and validates the four files, quarantines invalid rows, enriches order items with cost/profit, reconciles order totals, and persists both data and audit results.
- `app/data/database.py` creates the SQLite schema and indexes, manages connections, and enforces the read-only SQL boundary.
- `app/analytics/metrics.py` contains SQL-backed sales, customer, product, revenue-diagnosis, data-quality, and what-if calculations.
- `app/analytics/charts.py` converts those calculations into frontend-ready chart specifications.
- `app/agent/orchestrator.py` classifies supported questions with deterministic intent rules, calls the relevant tools, creates fallback response text, optionally asks an LLM to refine that text, and checks numeric claims.
- `app/agent/tools.py` exposes the small, audited set of analytics and query functions and records each execution for the trace view.
- `app/agent/llm_client.py` calls configured providers only for narrative summarization. It does **not** ask the LLM to select tools or generate SQL.
- `app/agent/verifier.py` checks numbers in the answer against the numeric values returned by the analytics tools. If the LLM response contains unverified numbers, the orchestrator discards that response and returns the deterministic grounded summary.
- `app/models/schemas.py` defines validated request and response models.
- `app/api/routes.py` maps HTTP endpoints to analytics, chart, query, simulator, and agent functions.
- `frontend/index.html` contains the responsive dashboard, analyst, simulator, SQL view, chart rendering, theme handling, and trace drawer.

### Agent tools

The registry exposes seven functions:

1. `get_sales_metrics(month, category)`
2. `get_top_products(top_n, category)`
3. `get_customer_metrics(inactive_days, top_n)`
4. `diagnose_revenue_change(target_month, baseline_month)`
5. `generate_chart(chart_type, limit)`
6. `simulate_what_if(aov_lift_pct, order_volume_lift_pct, winback_inactive_pct, discount_reduction_pp)`
7. `query_data(sql, max_rows)`

Intent selection is currently a set of explicit keyword and regular-expression rules in `AgentOrchestrator`; those rules determine which functions to call. Provider-based language generation happens after analytics have run and receives the question, intent, and tool results. The verifier provides a second check over numerical claims, and a failed numeric check falls back to the deterministic answer.

## Data model and calculations

SQLite contains four normalized business tables and one ETL audit table:

- `customers`: customer identity, contact, region, segment, and signup date.
- `products`: product identity, category, unit price, and unit cost.
- `orders`: customer, date/month, status, channel, and reconciled order total.
- `order_items`: product/order relationship, quantity, discount, line revenue, cost, and profit.
- `ingestion_audit`: per-file raw/clean counts, duplicate counts, imputed values, quarantined rows, and notes.

Indexes support common filters on order month, status, customer, and product. Revenue and customer-purchase calculations use **completed** orders unless an endpoint explicitly reports cancellations or refunds. Line revenue is sourced from the cleaned item data; missing line revenue can be recomputed from quantity, unit price, and discount. Line cost uses the catalog unit cost. Line profit is revenue minus cost.

On the bundled dataset the ETL audit reports **4,952 raw rows**, **4,945 cleaned rows**, **5 duplicate rows removed**, **5 null values imputed**, and **2 rows quarantined**. The app currently reports **$519,045.25** total completed revenue, **1,685** completed orders, and **$308.04** average order value. These are sample-data results, not constants: the endpoints calculate values from SQLite at runtime.

The monthly diagnosis uses the latest two months present in the database rather than the host's current month. The revenue bridge follows:

```text
Revenue change = (orders change × previous-month AOV)
               + (current-month orders × AOV change)
```

## Agent and grounding approach

1. The request model strips whitespace and enforces question length.
2. An explicit domain guard rejects unsupported or destructive questions before any analytics tool is called.
3. Supported questions are classified by deterministic rules and routed to one or more registered functions.
4. Tool outputs are used to construct a deterministic answer. If a provider key is configured, the LLM can rewrite that result as concise prose.
5. Numeric claims in the returned prose are checked against numeric tool output. An unverified numeric claim causes the full LLM narrative to be replaced with the deterministic answer.
6. The response includes the analytics payload, optional chart, grounding report, provider/fallback metadata, and (when requested) a trace of tools and timings.

Read-only SQL validation accepts a single statement beginning with `SELECT` or `WITH`, rejects semicolons within the statement, comments, and write/schema keywords, and opens the database using SQLite read-only mode. Query results are capped; `max_rows` must be between 1 and 5,000.

## API reference

Interactive OpenAPI documentation is available at `http://localhost:8000/docs` after startup.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Database and runtime status, row counts, active LLM mode |
| `GET` | `/api/dashboard` | Dashboard KPIs, four chart specifications, diagnosis, customer/product summaries, and ETL quality |
| `GET` | `/api/metrics/sales` | Sales KPIs and monthly/category/channel breakdown; optional `month`, `category` |
| `GET` | `/api/metrics/customers` | Customer lifecycle metrics; optional `inactive_days`, `top_n` |
| `GET` | `/api/metrics/products` | Product rankings; optional `top_n`, `category` |
| `GET` | `/api/metrics/diagnosis` | Revenue bridge; optional `target_month`, `baseline_month` |
| `POST` | `/api/agent/ask` | Ask the analyst: `{"question":"Why did revenue decline last month?","include_trace":true}` |
| `POST` | `/api/charts/generate` | Generate a chart from a supported `chart_type` and `limit` |
| `POST` | `/api/simulator/what-if` | Calculate revenue/profit projection from four scenario inputs |
| `GET` | `/api/data/quality` | ETL audit summary |
| `POST` | `/api/data/query` | Execute guarded read-only SQL, for example `{"sql":"SELECT COUNT(*) AS n FROM orders"}` |

Invalid request schemas return FastAPI validation errors (`422`). Unsupported chart names return `400`; unsafe SQL returns `403`. Other expected application errors use a structured `{"error":{"code":"...","message":"..."}}` response.

## Run locally

### Requirements

- Python 3.11 or newer
- pip
- Internet access in the browser for Tailwind CSS and Chart.js CDN assets
- Optional: an API key for Gemini, OpenAI, or Anthropic

Run commands from the `pulsebi` directory (the directory containing this README).

### Windows PowerShell

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m uvicorn app.main:app --reload --port 8000
```

If PowerShell blocks virtual-environment activation, run the environment's interpreter directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
cp .env.example .env
python -m uvicorn app.main:app --reload --port 8000
```

Open `http://localhost:8000` for the app, `http://localhost:8000/docs` for API docs, or `http://localhost:8000/api/health` for a health response. The database and audit log initialize during startup. A live LLM key is optional; without one, the deterministic grounded mode is used.

## Run with Docker

Docker Compose reads a local `.env` file for variable substitution. Create it once from the sample and then start the service:

```powershell
Copy-Item .env.example .env
docker compose up --build
```

On macOS/Linux, use `cp .env.example .env` for the first command. The service is exposed on port `8000`. Database files inside the container are not persisted across container recreation in the current Compose configuration; use a volume or a host-mounted `DATABASE_PATH` if you need persistence.

## Configuration

Copy `.env.example` to `.env`. Empty values are suitable for local use.

| Variable | Default | Description |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | Controls whether unhandled errors include internal details |
| `DATABASE_PATH` | `data/pulsebi.db` | SQLite database file |
| `RAW_DATA_DIR` | `data/raw` | Directory containing the four input CSVs |
| `INACTIVE_DAYS_THRESHOLD` | `60` | Default inactive customer threshold |
| `MAX_SQL_ROWS` | `200` | Default read-only SQL result cap |
| `LLM_PROVIDER` | `auto` | `auto`, `gemini`, `openai`, or `anthropic` |
| `GEMINI_API_KEY` | empty | Optional Gemini API key; model can be set with `GEMINI_MODEL` |
| `OPENAI_API_KEY` | empty | Optional OpenAI API key; model can be set with `OPENAI_MODEL` |
| `ANTHROPIC_API_KEY` | empty | Optional Anthropic API key; model can be set with `ANTHROPIC_MODEL` |
| `LLM_TIMEOUT_SECONDS` | `20` | HTTP timeout for provider calls |

With `LLM_PROVIDER=auto`, the app selects the first configured key in Gemini, OpenAI, Anthropic order. Setting a provider explicitly selects that provider; if its key is missing, the app uses deterministic mode. Provider network, response, and parsing errors also fall back to the deterministic summary. Keep `.env` private; it is excluded from version control.

## Tests and verification

Install dependencies first, then run from `pulsebi`:

```bash
python -m pytest -v
```

The **22-test** suite covers ETL cleanup and audit data, SQL-backed metrics, independently checked analyst questions, revenue-diagnosis workflows, grounding fallback, chart and simulator endpoints, request validation, and read-only SQL protections. The app code can also be byte-compiled with `python -m compileall -q app tests`.

## Repository layout

```text
pulsebi/
├── app/
│   ├── agent/          # Question routing, provider client, tool registry, grounding verifier
│   ├── analytics/      # SQL-backed metrics and chart builders
│   ├── api/            # FastAPI endpoints
│   ├── core/           # Settings and application exceptions
│   ├── data/           # CSV generator, ETL ingestion, SQLite manager
│   ├── models/         # Pydantic request and response schemas
│   └── main.py         # Application startup, lifespan, static UI, error handlers
├── data/raw/           # Sample customer, product, order, and order-item CSV files
├── frontend/index.html # Single-page browser UI
├── tests/              # Unit and API/integration coverage
├── .env.example        # Documented local configuration template
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── DEMO_SCRIPT.md
└── SUBMISSION.md
```

The sibling `DDL Lbs` folder in the supplied workspace contains the assignment PDF; it is reference material and is not required to run PulseBI.

## Known limitations and tradeoffs

- **Rule-based question routing:** The LLM is used for response wording only. Intent detection relies on keyword patterns, so paraphrases outside those rules may be routed poorly or rejected. A future iteration could use structured LLM tool selection with strict schema validation while retaining the same read-only tool layer.
- **Grounding is numeric, not semantic:** The verifier compares numeric tokens with tool output; it does not prove that every qualitative explanation or causal statement is correct. The deterministic diagnosis is an exploratory decomposition of this sample dataset, not causal inference.
- **Static sample period:** The included data ends in October 2026. “Latest month” means the latest month in the database, and inactive customers are measured relative to the latest order date in that database.
- **SQLite deployment scope:** SQLite is appropriate for local evaluation and a single-node demonstration. Concurrent multi-instance production use would need a managed database, connection pooling, migrations, authentication, and deployment-specific security controls.
- **Browser CDN dependencies:** Tailwind CSS and Chart.js are loaded from CDNs, so the UI needs browser network access even though the backend's deterministic mode does not need an LLM connection.
- **Offline browser behavior:** The UI embeds a fixed sample snapshot and a small set of preset demo responses. It labels the dashboard and cached answers as an October 2026 snapshot when the API is unreachable; arbitrary questions are reported as unavailable instead of being mapped to an unrelated cached answer.
- **Simulator implementation:** Slider changes are recalculated in the browser from the most recently loaded dashboard baseline. The `/api/simulator/what-if` endpoint independently runs the corresponding server-side calculation.
- **Docker persistence:** Compose currently keeps the database in the container filesystem. Container recreation resets the database, which is rebuilt from the CSVs at startup.
- **LLM/provider variance:** Provider responses and model availability are external. The configured model names can change or be retired; provider failures fall back to deterministic text.
- **Local development server:** Uvicorn `--reload` is for development. Production deployment needs an appropriate process manager, TLS termination, authentication/authorization, secrets management, and operational monitoring.

## Troubleshooting

- **`ModuleNotFoundError` for pandas/FastAPI/etc.:** Activate `.venv`, then run `python -m pip install -r requirements.txt` with that same interpreter.
- **Port 8000 is already in use:** Choose another port, for example `python -m uvicorn app.main:app --reload --port 8001`, and open that port in the browser.
- **Dashboard fails during startup:** Confirm all four CSV files exist in `data/raw` and that the configured `DATABASE_PATH` parent directory is writable. If a CSV is absent, startup attempts deterministic regeneration.
- **Analyst uses deterministic prose:** This is expected when no provider key is configured, the selected provider has no key, or a provider call fails. Check `/api/health` for the active mode and provider metadata.
- **Charts appear unstyled or blank:** Confirm the browser can reach the Tailwind and Chart.js CDN URLs and inspect the browser console for blocked network requests.
- **Docker ignores an LLM key:** Confirm the key is in the project-root `.env` file and that Compose was started from the directory containing `docker-compose.yml`.

## Developer
<table>
    <tr align="center">
        <td>
        Sandhit Karmakar
        <p align="center">
            <img src = "https://avatars.githubusercontent.com/u/90787826?v=4" width="150" height="150" alt="Dhruv Shah">
        </p>
            <p align="center">
                <a href="https://github.com/Sandhit06">
                    <img src="https://res.cloudinary.com/dyz1paeem/image/upload/v1793130084/round-collaboration-social-github-code-circle-network-icon_rk5x5t.svg" width="36" height="36" alt="GitHub"/>
                </a>
                <a href="https://www.linkedin.com/in/sandhit-karmakar/" target="_blank">
                    <img src="https://res.cloudinary.com/dyz1paeem/image/upload/v1793130084/network-linkedin-social-connection-circular-circle-media-icon_vdou3m.svg" width="36" height="36" alt="LinkedIn"/>
                </a>
                <a href="mailto:sandhitkarmakar@gmail.com" target="_blank">
                    <img src="https://res.cloudinary.com/dyz1paeem/image/upload/v1793129062/share-send-email-chat-circle-message-mail-icon_u4rx53.svg" width="36" height="36" alt="Email"/>
                </a>
            </p>
        </td>
    </tr>
</table>

<p align="center">
    Made with ❤️ by <a href="https://github.com/Sandhit06">Sandhit Karmakar</a>
</p>
