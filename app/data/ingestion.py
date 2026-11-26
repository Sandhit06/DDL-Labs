"""ETL data ingestion, cleaning, validation, and audit logging pipeline."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from app.core.config import settings
from app.data.database import DatabaseManager, db_manager
from app.data.generator import generate_raw_datasets

CANONICAL_REGIONS = {
    "north america": "North America",
    "europe": "Europe",
    "asia-pacific": "Asia-Pacific",
    "latin america": "Latin America",
}

CANONICAL_CATEGORIES = {
    "electronics": "Electronics",
    "home & living": "Home & Living",
    "apparel": "Apparel",
    "beauty & care": "Beauty & Care",
    "fitness": "Fitness",
}

VALID_STATUSES = {"completed", "cancelled", "refunded"}


def _parse_iso_date(series: pd.Series) -> pd.Series:
    """Parse mixed date formats (ISO, MM/DD/YYYY, etc.) into YYYY-MM-DD strings."""
    parsed = pd.to_datetime(series, format="mixed", errors="coerce")
    return parsed.dt.strftime("%Y-%m-%d")


def ingest_datasets(
    raw_dir: Path | None = None,
    db: DatabaseManager | None = None,
    generate_if_missing: bool = True,
) -> dict[str, Any]:
    """Load raw CSVs, clean/validate them, persist to SQLite, and return audit report."""
    source_dir = raw_dir or settings.raw_data_dir
    target_db = db or db_manager

    required_files = ["customers.csv", "products.csv", "orders.csv", "order_items.csv"]
    if generate_if_missing and not all((source_dir / fn).exists() for fn in required_files):
        generate_raw_datasets(source_dir)

    target_db.reset_tables()
    run_ts = datetime.now(timezone.utc).isoformat()
    audits: list[dict[str, Any]] = []

    # --- 1. Customers ---
    c_raw = pd.read_csv(source_dir / "customers.csv", dtype=str)
    c_raw_count = len(c_raw)
    c_df = c_raw.copy()
    c_df["customer_id"] = c_df["customer_id"].fillna("").str.strip()
    c_df = c_df[c_df["customer_id"] != ""]
    c_before_dedupe = len(c_df)
    c_df = c_df.drop_duplicates(subset=["customer_id"], keep="first")
    c_dupes = c_before_dedupe - len(c_df)

    c_df["name"] = c_df["name"].fillna("Unknown Customer").str.strip()
    email_missing = int(c_df["email"].isna().sum() + (c_df["email"].fillna("").str.strip() == "").sum())
    c_df["email"] = c_df["email"].fillna("").str.strip()
    c_df.loc[c_df["email"] == "", "email"] = "missing@unknown.local"

    region_missing = int(c_df["region"].isna().sum() + (c_df["region"].fillna("").str.strip() == "").sum())
    c_df["region"] = (
        c_df["region"]
        .fillna("")
        .str.strip()
        .str.lower()
        .map(CANONICAL_REGIONS)
        .fillna("Unknown")
    )
    c_df["segment"] = c_df["segment"].fillna("Consumer").str.strip()
    c_df["signup_date"] = _parse_iso_date(c_df["signup_date"]).fillna("2025-01-01")

    audits.append({
        "run_timestamp": run_ts,
        "table_name": "customers",
        "raw_rows": c_raw_count,
        "clean_rows": len(c_df),
        "duplicates_removed": int(c_dupes),
        "nulls_imputed": int(email_missing + region_missing),
        "quarantined_rows": int(c_raw_count - c_before_dedupe),
        "notes": "Trimmed names/regions, normalized casing, imputed missing emails & regions.",
    })

    # --- 2. Products ---
    p_raw = pd.read_csv(source_dir / "products.csv", dtype=str)
    p_raw_count = len(p_raw)
    p_df = p_raw.copy()
    p_df["product_id"] = p_df["product_id"].fillna("").str.strip()
    p_df = p_df[p_df["product_id"] != ""]
    p_before_dedupe = len(p_df)
    p_df = p_df.drop_duplicates(subset=["product_id"], keep="first")
    p_dupes = p_before_dedupe - len(p_df)

    p_df["name"] = p_df["name"].fillna("Unnamed Product").str.strip()
    p_df["category"] = (
        p_df["category"]
        .fillna("")
        .str.strip()
        .str.lower()
        .map(CANONICAL_CATEGORIES)
        .fillna("Uncategorized")
    )
    p_df["unit_price"] = pd.to_numeric(p_df["unit_price"], errors="coerce")
    p_df["unit_cost"] = pd.to_numeric(p_df["unit_cost"], errors="coerce")
    p_quarantined = int((p_df["unit_price"].isna() | (p_df["unit_price"] < 0) | p_df["unit_cost"].isna() | (p_df["unit_cost"] < 0)).sum())
    p_df = p_df[(p_df["unit_price"] >= 0) & (p_df["unit_cost"] >= 0)]

    audits.append({
        "run_timestamp": run_ts,
        "table_name": "products",
        "raw_rows": p_raw_count,
        "clean_rows": len(p_df),
        "duplicates_removed": int(p_dupes),
        "nulls_imputed": 0,
        "quarantined_rows": p_quarantined,
        "notes": "Deduplicated SKUs, normalized category names, validated positive unit price & cost.",
    })

    valid_customer_ids = set(c_df["customer_id"].tolist())
    valid_product_map = p_df.set_index("product_id")[["unit_price", "unit_cost"]].to_dict("index")

    # --- 3. Orders ---
    o_raw = pd.read_csv(source_dir / "orders.csv", dtype=str)
    o_raw_count = len(o_raw)
    o_df = o_raw.copy()
    o_df["order_id"] = o_df["order_id"].fillna("").str.strip()
    o_df["customer_id"] = o_df["customer_id"].fillna("").str.strip()
    o_before_dedupe = len(o_df)
    o_df = o_df.drop_duplicates(subset=["order_id"], keep="first")
    o_dupes = o_before_dedupe - len(o_df)

    o_df["order_date"] = _parse_iso_date(o_df["order_date"])
    o_df["status"] = o_df["status"].fillna("completed").str.strip().str.lower()
    o_df.loc[~o_df["status"].isin(VALID_STATUSES), "status"] = "completed"
    o_df["channel"] = o_df["channel"].fillna("Web").str.strip()
    o_df["total_amount"] = pd.to_numeric(o_df["total_amount"], errors="coerce")

    valid_order_mask = (
        (o_df["order_id"] != "")
        & o_df["customer_id"].isin(valid_customer_ids)
        & o_df["order_date"].notna()
        & o_df["total_amount"].notna()
        & (o_df["total_amount"] >= 0)
    )
    o_quarantined = int((~valid_order_mask).sum())
    o_df = o_df[valid_order_mask].copy()
    o_df["order_month"] = o_df["order_date"].str.slice(0, 7)

    audits.append({
        "run_timestamp": run_ts,
        "table_name": "orders",
        "raw_rows": o_raw_count,
        "clean_rows": len(o_df),
        "duplicates_removed": int(o_dupes),
        "nulls_imputed": 0,
        "quarantined_rows": o_quarantined,
        "notes": "Normalized mixed dates to ISO, standardized order status, quarantined missing-customer rows.",
    })

    valid_order_ids = set(o_df["order_id"].tolist())

    # --- 4. Order Items ---
    i_raw = pd.read_csv(source_dir / "order_items.csv", dtype=str)
    i_raw_count = len(i_raw)
    i_df = i_raw.copy()
    i_df["item_id"] = i_df["item_id"].fillna("").str.strip()
    i_df["order_id"] = i_df["order_id"].fillna("").str.strip()
    i_df["product_id"] = i_df["product_id"].fillna("").str.strip()
    i_before_dedupe = len(i_df)
    i_df = i_df.drop_duplicates(subset=["item_id"], keep="first")
    i_dupes = i_before_dedupe - len(i_df)

    i_df["quantity"] = pd.to_numeric(i_df["quantity"], errors="coerce")
    i_df["unit_price"] = pd.to_numeric(i_df["unit_price"], errors="coerce")
    i_df["discount_pct"] = pd.to_numeric(i_df["discount_pct"], errors="coerce").fillna(0.0).clip(0.0, 1.0)
    i_df["line_revenue"] = pd.to_numeric(i_df["line_revenue"], errors="coerce")

    missing_rev_mask = i_df["line_revenue"].isna() & i_df["quantity"].notna() & i_df["unit_price"].notna()
    i_imputed = int(missing_rev_mask.sum())
    i_df.loc[missing_rev_mask, "line_revenue"] = (
        i_df.loc[missing_rev_mask, "unit_price"]
        * i_df.loc[missing_rev_mask, "quantity"]
        * (1.0 - i_df.loc[missing_rev_mask, "discount_pct"])
    ).round(2)

    valid_item_mask = (
        (i_df["item_id"] != "")
        & i_df["order_id"].isin(valid_order_ids)
        & i_df["product_id"].isin(valid_product_map.keys())
        & i_df["quantity"].notna()
        & (i_df["quantity"] > 0)
        & i_df["unit_price"].notna()
        & (i_df["unit_price"] >= 0)
        & i_df["line_revenue"].notna()
        & (i_df["line_revenue"] >= 0)
    )
    i_quarantined = int((~valid_item_mask).sum())
    i_df = i_df[valid_item_mask].copy()
    i_df["quantity"] = i_df["quantity"].astype(int)
    i_df["line_cost"] = i_df.apply(
        lambda r: round(valid_product_map[r["product_id"]]["unit_cost"] * r["quantity"], 2),
        axis=1,
    )
    i_df["line_profit"] = (i_df["line_revenue"] - i_df["line_cost"]).round(2)

    audits.append({
        "run_timestamp": run_ts,
        "table_name": "order_items",
        "raw_rows": i_raw_count,
        "clean_rows": len(i_df),
        "duplicates_removed": int(i_dupes),
        "nulls_imputed": i_imputed,
        "quarantined_rows": i_quarantined,
        "notes": "Recomputed missing line_revenue, quarantined negative quantities, enriched line_cost & line_profit.",
    })

    # Reconcile order total_amount with cleaned order_items so order totals and line sums match 100%
    reconciled_totals = i_df.groupby("order_id")["line_revenue"].sum().round(2)
    o_df["total_amount"] = o_df["order_id"].map(reconciled_totals).fillna(o_df["total_amount"]).round(2)

    # Persist to SQLite
    with target_db.connect(read_only=False) as conn:
        c_df.to_sql("customers", conn, if_exists="append", index=False)
        p_df.to_sql("products", conn, if_exists="append", index=False)
        o_df[["order_id", "customer_id", "order_date", "order_month", "status", "channel", "total_amount"]].to_sql(
            "orders", conn, if_exists="append", index=False
        )
        i_df[
            ["item_id", "order_id", "product_id", "quantity", "unit_price", "discount_pct", "line_revenue", "line_cost", "line_profit"]
        ].to_sql("order_items", conn, if_exists="append", index=False)
        pd.DataFrame(audits).to_sql("ingestion_audit", conn, if_exists="append", index=False)
        conn.commit()

    return {
        "status": "success",
        "run_timestamp": run_ts,
        "tables": audits,
        "summary": {
            "total_raw_rows": sum(a["raw_rows"] for a in audits),
            "total_clean_rows": sum(a["clean_rows"] for a in audits),
            "total_duplicates_removed": sum(a["duplicates_removed"] for a in audits),
            "total_nulls_imputed": sum(a["nulls_imputed"] for a in audits),
            "total_quarantined_rows": sum(a["quarantined_rows"] for a in audits),
        },
    }
