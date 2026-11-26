"""SQLite database management and guarded read-only SQL execution."""

from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from app.core.config import settings
from app.core.exceptions import QueryExecutionError, UnsafeQueryError

FORBIDDEN_SQL_PATTERNS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|TRUNCATE|ATTACH|DETACH|PRAGMA|VACUUM|REINDEX|EXEC|EXECUTE)\b",
    re.IGNORECASE,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS customers (
    customer_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT,
    region TEXT NOT NULL,
    segment TEXT NOT NULL,
    signup_date TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    product_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    unit_price REAL NOT NULL CHECK(unit_price >= 0),
    unit_cost REAL NOT NULL CHECK(unit_cost >= 0)
);

CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    order_date TEXT NOT NULL,
    order_month TEXT NOT NULL,
    status TEXT NOT NULL,
    channel TEXT NOT NULL,
    total_amount REAL NOT NULL CHECK(total_amount >= 0),
    FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
);

CREATE TABLE IF NOT EXISTS order_items (
    item_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK(quantity > 0),
    unit_price REAL NOT NULL CHECK(unit_price >= 0),
    discount_pct REAL NOT NULL CHECK(discount_pct >= 0 AND discount_pct <= 1),
    line_revenue REAL NOT NULL CHECK(line_revenue >= 0),
    line_cost REAL NOT NULL CHECK(line_cost >= 0),
    line_profit REAL NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders(order_id),
    FOREIGN KEY (product_id) REFERENCES products(product_id)
);

CREATE TABLE IF NOT EXISTS ingestion_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_timestamp TEXT NOT NULL,
    table_name TEXT NOT NULL,
    raw_rows INTEGER NOT NULL,
    clean_rows INTEGER NOT NULL,
    duplicates_removed INTEGER NOT NULL,
    nulls_imputed INTEGER NOT NULL,
    quarantined_rows INTEGER NOT NULL,
    notes TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_orders_month ON orders(order_month);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_orders_customer ON orders(customer_id);
CREATE INDEX IF NOT EXISTS idx_items_order ON order_items(order_id);
CREATE INDEX IF NOT EXISTS idx_items_product ON order_items(product_id);
"""


class DatabaseManager:
    """Manages SQLite connections, schema creation, and guarded read-only queries."""

    def __init__(self, db_path: Path | None = None):
        self.db_path = db_path or settings.database_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connect(self, read_only: bool = False) -> Iterator[sqlite3.Connection]:
        if read_only:
            # Resolve to a proper file URI so spaces, #, and other path characters
            # cannot be interpreted as URI syntax. mode=ro also fails closed when
            # the database is missing instead of silently creating a writable file.
            uri = f"{self.db_path.resolve().as_uri()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, timeout=10.0)
        else:
            conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.connect(read_only=False) as conn:
            conn.executescript(SCHEMA_SQL)
            conn.commit()

    def reset_tables(self) -> None:
        with self.connect(read_only=False) as conn:
            conn.executescript(
                """
                DROP TABLE IF EXISTS order_items;
                DROP TABLE IF EXISTS orders;
                DROP TABLE IF EXISTS products;
                DROP TABLE IF EXISTS customers;
                DROP TABLE IF EXISTS ingestion_audit;
                """
            )
            conn.executescript(SCHEMA_SQL)
            conn.commit()

    @staticmethod
    def validate_readonly_sql(sql: str) -> str:
        """Strictly enforce single-statement read-only SELECT/WITH queries."""
        cleaned = (sql or "").strip()
        if not cleaned:
            raise UnsafeQueryError("SQL query cannot be empty.")

        # Strip trailing semicolon only
        if cleaned.endswith(";"):
            cleaned = cleaned[:-1].strip()

        # Block multi-statement SQL injection
        if ";" in cleaned:
            raise UnsafeQueryError("Multiple SQL statements are not allowed.")

        # Block SQL comments used to smuggle payloads
        if "--" in cleaned or "/*" in cleaned:
            raise UnsafeQueryError("SQL comments are not permitted in user queries.")

        upper = cleaned.upper()
        if not re.match(r"^(SELECT|WITH)\b", upper):
            raise UnsafeQueryError("Only SELECT or WITH (CTE) read-only queries are permitted.")

        if FORBIDDEN_SQL_PATTERNS.search(cleaned):
            raise UnsafeQueryError("Query contains forbidden write or schema-modification keywords.")

        return cleaned

    def execute_readonly(
        self,
        sql: str,
        params: tuple[Any, ...] = (),
        max_rows: int | None = None,
    ) -> dict[str, Any]:
        """Execute a validated read-only SELECT query and return structured columns + rows."""
        validated = self.validate_readonly_sql(sql)
        limit = settings.max_sql_rows if max_rows is None else max_rows
        if not 1 <= limit <= 5000:
            raise ValueError("max_rows must be between 1 and 5000.")

        try:
            with self.connect(read_only=True) as conn:
                cur = conn.execute(validated, params)
                columns = [desc[0] for desc in cur.description] if cur.description else []
                fetched = cur.fetchmany(limit + 1)
                truncated = len(fetched) > limit
                rows = [dict(r) for r in fetched[:limit]]
                return {
                    "sql": validated,
                    "columns": columns,
                    "rows": rows,
                    "row_count": len(rows),
                    "truncated": truncated,
                }
        except sqlite3.Error as exc:
            raise QueryExecutionError(f"Database query error: {exc}") from exc


db_manager = DatabaseManager()
