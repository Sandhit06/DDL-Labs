# DDL Labs Technical Assignment — Submission Summary

| Field | Details |
| :--- | :--- |
| **Candidate Name** | Sandhit Karmakar |
| **GitHub Repository** | `https://github.com/Sandhit06/DDL-Labs/` |
| **Demo Video** | `https://drive.google.com/file/d/1f87C913QV3mSnBHSA5rxZcDgPlDKzkd_/view?usp=sharing` |
| **LLM Used** | Google Gemini (`gemini-2.5-flash`) via configurable multi-provider REST adapter (also supports OpenAI `gpt-4o-mini` & Anthropic `claude-3-5-sonnet-latest`, with automatic Deterministic Grounded Fallback when no API key is configured) |
| **Database Used** | SQLite (4 normalized tables: `customers`, `products`, `orders`, `order_items` + `ingestion_audit` ETL telemetry table, enforced by a read-only SQL guardrail) |
| **Main Technologies** | Python 3.11, FastAPI, Pydantic, Pandas, NumPy, SQLite, HTTPX, Chart.js, Tailwind CSS, Apple Fluid Design (custom harmonic spring physics), Docker, pytest/unittest |
| **Known Limitations** | Local SQLite is scoped for single-node reproducibility (production deployments should migrate to PostgreSQL); offline mode without an API key uses deterministic intent routing + grounded synthesis rather than open-ended LLM prose. |
