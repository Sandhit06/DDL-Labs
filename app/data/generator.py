"""Deterministic realistic e-commerce dataset generator.

Generates 4 relational CSV files (customers.csv, products.csv, orders.csv, order_items.csv)
spanning 12 months (2025-11 to 2026-10) with:
- Realistic customer cohorts (new, repeat, VIP, inactive/churned)
- 24 products across 5 retail categories (Electronics, Home & Living, Apparel, Beauty & Care, Fitness)
- Deliberate business narrative: October 2026 experiences a measurable ~21% revenue decline
  driven by (1) lower order volume in Electronics & Fitness, (2) a drop in repeat-customer orders,
  and (3) higher promotional discounting reducing Average Order Value (AOV).
- Deliberate dirty records (duplicate rows, missing emails/regions, mixed date formats,
  whitespace/casing inconsistencies, negative quantities) to demonstrate & test the ETL pipeline.
"""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path


FIRST_NAMES = [
    "Aarav", "Maya", "Liam", "Sophia", "Noah", "Priya", "Ethan", "Zara",
    "Lucas", "Ananya", "Oliver", "Chloe", "Rohan", "Emma", "Mateo", "Nadia",
    "Daniel", "Kavya", "Julian", "Hannah", "Vikram", "Elena", "Marcus", "Meera",
    "Caleb", "Sana", "Owen", "Tessa", "Arjun", "Clara",
]

LAST_NAMES = [
    "Patel", "Chen", "Martinez", "Kowalski", "Singh", "Thompson", "Nakamura",
    "Alvarez", "Brooks", "Reddy", "Sullivan", "Kim", "Okafor", "Bennett",
    "Sharma", "Reyes", "Foster", "Gupta", "Morales", "Hayes",
]

REGIONS = ["North America", "Europe", "Asia-Pacific", "Latin America"]
SEGMENTS = ["Consumer", "Pro", "Enterprise"]
CHANNELS = ["Web", "Mobile App", "Marketplace"]

PRODUCTS = [
    # (sku, name, category, unit_price, unit_cost)
    ("PRD-101", "Aero ANC Headphones", "Electronics", 299.00, 128.00),
    ("PRD-102", "Studio 4K Webcam", "Electronics", 189.00, 74.00),
    ("PRD-103", "MagCharge Pro Dock", "Electronics", 119.00, 42.00),
    ("PRD-104", "Mechanical Tactile Keyboard", "Electronics", 159.00, 62.00),
    ("PRD-105", "USB-C Thunderbolt Hub", "Electronics", 89.00, 31.00),
    ("PRD-106", "Smart Ambient Lamp", "Home & Living", 129.00, 48.00),
    ("PRD-107", "Ceramic Pour-Over Set", "Home & Living", 78.00, 26.00),
    ("PRD-108", "HEPA Air Purifier Mini", "Home & Living", 219.00, 92.00),
    ("PRD-109", "Weighted Linen Throw", "Home & Living", 145.00, 55.00),
    ("PRD-110", "Acoustic Felt Desk Mat", "Home & Living", 44.00, 14.00),
    ("PRD-111", "Merino Tech Hoodie", "Apparel", 138.00, 49.00),
    ("PRD-112", "All-Weather Commuter Jacket", "Apparel", 225.00, 88.00),
    ("PRD-113", "Everyday Chino Trousers", "Apparel", 92.00, 32.00),
    ("PRD-114", "Organic Cotton Crew Tee", "Apparel", 38.00, 11.00),
    ("PRD-115", "Performance Merino Socks", "Apparel", 24.00, 7.00),
    ("PRD-116", "Botanical Vitamin C Serum", "Beauty & Care", 68.00, 18.00),
    ("PRD-117", "Hydra-Barrier Night Cream", "Beauty & Care", 84.00, 23.00),
    ("PRD-118", "Mineral SPF 50 Fluid", "Beauty & Care", 42.00, 12.00),
    ("PRD-119", "Cedarwood Beard & Face Oil", "Beauty & Care", 36.00, 10.00),
    ("PRD-120", "Smart Jump Rope Pro", "Fitness", 74.00, 25.00),
    ("PRD-121", "Adjustable Dumbbell Pair", "Fitness", 289.00, 134.00),
    ("PRD-122", "Cork Alignment Yoga Mat", "Fitness", 98.00, 34.00),
    ("PRD-123", "Percussion Recovery Mini", "Fitness", 165.00, 68.00),
    ("PRD-124", "Silicone Resistance Bands", "Fitness", 29.00, 8.00),
]

# Monthly order volume targets across 12 months (2025-11 -> 2026-10)
# Deliberate dip in 2026-10 ("last month") so multi-step root-cause analysis has a clear story.
MONTHLY_SPECS = [
    (2025, 11, 138, 0.06, 1.00),
    (2025, 12, 172, 0.10, 1.12),  # Holiday peak
    (2026, 1, 124, 0.05, 0.96),
    (2026, 2, 128, 0.05, 0.98),
    (2026, 3, 142, 0.06, 1.02),
    (2026, 4, 146, 0.06, 1.03),
    (2026, 5, 154, 0.07, 1.04),
    (2026, 6, 160, 0.07, 1.05),
    (2026, 7, 164, 0.08, 1.05),
    (2026, 8, 168, 0.07, 1.06),
    (2026, 9, 174, 0.06, 1.08),   # Strong prior month
    (2026, 10, 134, 0.14, 0.88),  # Last month: -23% orders, higher discounts, lower Electronics/Fitness share
]


def generate_raw_datasets(output_dir: Path, seed: int = 42) -> dict[str, int]:
    """Generate deterministic e-commerce CSV files including controlled dirty records."""
    rng = random.Random(seed)
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. Customers (260 clean + 6 dirty/duplicate records)
    customers = []
    start_signup = date(2024, 6, 1)
    for idx in range(1, 261):
        cid = f"CUST-{idx:04d}"
        first = rng.choice(FIRST_NAMES)
        last = rng.choice(LAST_NAMES)
        name = f"{first} {last}"
        email = f"{first.lower()}.{last.lower()}.{idx}@example.com"
        region = rng.choices(REGIONS, weights=[0.42, 0.28, 0.20, 0.10])[0]
        segment = rng.choices(SEGMENTS, weights=[0.68, 0.22, 0.10])[0]
        signup = start_signup + timedelta(days=rng.randint(0, 820))
        customers.append({
            "customer_id": cid,
            "name": name,
            "email": email,
            "region": region,
            "segment": segment,
            "signup_date": signup.isoformat(),
        })

    # Inject deliberate dirty data into customers
    customers[4]["email"] = ""  # missing email
    customers[11]["region"] = "  north america "  # inconsistent casing/whitespace
    customers[19]["region"] = ""  # missing region -> should impute "Unknown"
    customers[27]["name"] = "  " + customers[27]["name"] + "  "
    # Duplicate rows
    customers.append(dict(customers[0]))
    customers.append(dict(customers[15]))

    with open(output_dir / "customers.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f, fieldnames=["customer_id", "name", "email", "region", "segment", "signup_date"]
        )
        writer.writeheader()
        writer.writerows(customers)

    # 2. Products (24 clean + 1 duplicate + 1 messy category casing)
    product_rows = []
    for sku, name, cat, price, cost in PRODUCTS:
        product_rows.append({
            "product_id": sku,
            "name": name,
            "category": cat,
            "unit_price": f"{price:.2f}",
            "unit_cost": f"{cost:.2f}",
        })
    product_rows[3]["category"] = " electronics "  # messy whitespace/case
    product_rows.append(dict(product_rows[0]))  # duplicate product row

    with open(output_dir / "products.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f, fieldnames=["product_id", "name", "category", "unit_price", "unit_cost"]
        )
        writer.writeheader()
        writer.writerows(product_rows)

    # 3. Orders & Order Items
    # Partition customers so ~55 customers are intentionally inactive (no purchases in last 90+ days)
    active_pool = [f"CUST-{i:04d}" for i in range(1, 206)]
    vip_pool = [f"CUST-{i:04d}" for i in range(1, 36)]
    churned_pool = [f"CUST-{i:04d}" for i in range(206, 261)]

    orders = []
    order_items = []
    order_seq = 10001
    item_seq = 1

    # Base product popularity weights (some high-performers, some intentionally low-performing)
    base_weights = [
        8.0, 5.5, 6.0, 5.0, 4.0,   # Electronics
        4.5, 3.8, 5.2, 3.6, 1.2,   # Home & Living (PRD-110 low)
        5.8, 4.6, 4.0, 6.2, 1.1,   # Apparel (PRD-115 low)
        4.8, 4.2, 3.5, 1.0,        # Beauty & Care (PRD-119 low)
        3.2, 4.9, 3.6, 4.4, 1.3,   # Fitness (PRD-124 low)
    ]

    for year, month, n_orders, avg_disc, basket_factor in MONTHLY_SPECS:
        is_last_month = (year == 2026 and month == 10)
        is_early_period = (year == 2025 or month <= 7)

        # In October 2026, Electronics and Fitness demand dips sharply (stockout + promo fatigue)
        weights = list(base_weights)
        if is_last_month:
            for idx in range(0, 5):  # Electronics
                weights[idx] *= 0.55
            for idx in range(19, 24):  # Fitness
                weights[idx] *= 0.65

        for _ in range(n_orders):
            oid = f"ORD-{order_seq}"
            order_seq += 1

            day = rng.randint(1, 28)
            odate = date(year, month, day)

            # Customer selection
            if is_early_period and rng.random() < 0.22:
                cid = rng.choice(churned_pool)
            elif is_last_month:
                # Repeat/VIP drop in Oct 2026
                cid = rng.choice(vip_pool) if rng.random() < 0.14 else rng.choice(active_pool)
            else:
                cid = rng.choice(vip_pool) if rng.random() < 0.30 else rng.choice(active_pool)

            channel = rng.choices(CHANNELS, weights=[0.52, 0.34, 0.14])[0]
            status = rng.choices(
                ["completed", "completed", "completed", "completed", "cancelled", "refunded"],
                weights=[0.84, 0.04, 0.04, 0.02, 0.04, 0.02],
            )[0]
            # Slight increase in cancellations in Oct 2026
            if is_last_month and rng.random() < 0.03:
                status = "cancelled"

            num_items = 1 if rng.random() < (0.64 if is_last_month else 0.48) else (2 if rng.random() < 0.78 else 3)
            chosen_products = rng.choices(PRODUCTS, weights=weights, k=num_items)

            # Deduplicate products within same order
            seen_skus = set()
            order_total = 0.0
            for sku, _, _, price, _ in chosen_products:
                if sku in seen_skus:
                    continue
                seen_skus.add(sku)
                qty = 1 if rng.random() < (0.82 if is_last_month else 0.68) else rng.randint(2, 3)
                disc_pct = round(max(0.0, min(0.30, rng.gauss(avg_disc, 0.03))), 3)
                line_rev = round(price * qty * (1.0 - disc_pct), 2)
                order_total += line_rev
                order_items.append({
                    "item_id": f"ITM-{item_seq:05d}",
                    "order_id": oid,
                    "product_id": sku,
                    "quantity": str(qty),
                    "unit_price": f"{price:.2f}",
                    "discount_pct": f"{disc_pct:.3f}",
                    "line_revenue": f"{line_rev:.2f}",
                })
                item_seq += 1

            orders.append({
                "order_id": oid,
                "customer_id": cid,
                "order_date": odate.isoformat(),
                "status": status,
                "channel": channel,
                "total_amount": f"{order_total:.2f}",
            })

    # Inject deliberate dirty records into orders & order_items for ETL validation
    # 1) Mixed date format (MM/DD/YYYY)
    orders[10]["order_date"] = "11/14/2025"
    # 2) Uppercase/whitespace status
    orders[25]["status"] = " COMPLETED "
    # 3) Duplicate order row
    orders.append(dict(orders[3]))
    # 4) Corrupt order with missing customer_id (should be quarantined)
    orders.append({
        "order_id": "ORD-99991",
        "customer_id": "",
        "order_date": "2026-05-12",
        "status": "completed",
        "channel": "Web",
        "total_amount": "149.00",
    })
    # 5) Corrupt order_item with negative quantity (should be quarantined)
    order_items.append({
        "item_id": "ITM-99991",
        "order_id": orders[5]["order_id"],
        "product_id": "PRD-101",
        "quantity": "-3",
        "unit_price": "299.00",
        "discount_pct": "0.000",
        "line_revenue": "-897.00",
    })
    # 6) Order item with missing line_revenue (should be recomputed from price * qty * (1-disc))
    order_items[8]["line_revenue"] = ""
    # 7) Duplicate order_item row
    order_items.append(dict(order_items[2]))

    with open(output_dir / "orders.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f, fieldnames=["order_id", "customer_id", "order_date", "status", "channel", "total_amount"]
        )
        writer.writeheader()
        writer.writerows(orders)

    with open(output_dir / "order_items.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "item_id", "order_id", "product_id", "quantity",
                "unit_price", "discount_pct", "line_revenue",
            ],
        )
        writer.writeheader()
        writer.writerows(order_items)

    return {
        "customers_raw": len(customers),
        "products_raw": len(product_rows),
        "orders_raw": len(orders),
        "order_items_raw": len(order_items),
    }


if __name__ == "__main__":
    from app.core.config import settings
    counts = generate_raw_datasets(settings.raw_data_dir)
    print("Generated raw datasets:", counts)
