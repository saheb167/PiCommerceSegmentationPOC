"""
E-commerce dataset generator with intentionally mismatched column names
to stress-test relationship inference, semantic type detection, and indirect joins.

Tables & FK naming tricks:
  customers.csv     — customer_id (PK)
  orders.csv        — order_id (PK), buyer_id (FK→customer_id)           # "buyer" not "customer"
  line_items.csv    — item_id (PK), parent_order (FK→order_id),          # "parent_order" not "order_id"
                      sku_code (FK→products.product_sku)                  # different naming convention
  products.csv      — product_sku (PK)                                   # "sku" not "id"
  sessions.csv      — session_id (PK), visitor_id (FK→customer_id)       # "visitor" not "customer"
  campaigns.csv     — campaign_id (PK)
  conversions.csv   — conversion_id (PK), lead_id (FK→customer_id),      # "lead" not "customer"
                      campaign_code (FK→campaign_id),                     # "code" not "id"
                      attributed_order (FK→order_id)                      # totally different name

Indirect join test:
  customer → order (via buyer_id) → line_item (via parent_order) → product (via sku_code)
  customer → conversion (via lead_id) → campaign (via campaign_code)
"""

import csv
import os
import random
import datetime
import uuid
import hashlib

random.seed(2024)

OUT_DIR = os.path.dirname(os.path.abspath(__file__))

# ── Constants ────────────────────────────────────────────────────────────────

FIRST_NAMES = [
    "Alice", "Bob", "Carol", "David", "Eve", "Frank", "Grace", "Hank",
    "Ivy", "Jack", "Karen", "Leo", "Mia", "Noah", "Olivia", "Pete",
    "Quinn", "Rita", "Sam", "Tina", "Uma", "Vince", "Wendy", "Xander",
    "Yara", "Zane", "Aiden", "Bella", "Caleb", "Diana", "Ethan", "Fiona",
    "Gavin", "Harper", "Ian", "Julia", "Kyle", "Luna", "Marco", "Nora",
]
LAST_NAMES = [
    "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller",
    "Davis", "Rodriguez", "Martinez", "Hernandez", "Lopez", "Gonzalez",
    "Wilson", "Anderson", "Thomas", "Taylor", "Moore", "Jackson", "Martin",
    "Lee", "Perez", "Thompson", "White", "Harris", "Sanchez", "Clark",
    "Ramirez", "Lewis", "Robinson", "Walker", "Young", "Allen", "King",
    "Wright", "Scott", "Torres", "Nguyen", "Hill", "Flores",
]
CITIES = [
    "New York", "Los Angeles", "Chicago", "Houston", "Phoenix",
    "San Antonio", "San Diego", "Dallas", "Austin", "Denver",
    "Seattle", "Portland", "Boston", "Atlanta", "Miami",
    "Nashville", "Minneapolis", "Detroit", "Charlotte", "Orlando",
]
STATES = [
    "NY", "CA", "IL", "TX", "AZ", "TX", "CA", "TX", "TX", "CO",
    "WA", "OR", "MA", "GA", "FL", "TN", "MN", "MI", "NC", "FL",
]

PRODUCT_CATALOG = [
    ("SKU-LAPTOP-001", "MacBook Pro 14\"", "Electronics", 1999.99),
    ("SKU-LAPTOP-002", "Dell XPS 15", "Electronics", 1499.99),
    ("SKU-PHONE-001", "iPhone 15 Pro", "Electronics", 1199.99),
    ("SKU-PHONE-002", "Samsung Galaxy S24", "Electronics", 999.99),
    ("SKU-HEADPH-001", "Sony WH-1000XM5", "Electronics", 349.99),
    ("SKU-HEADPH-002", "AirPods Pro", "Electronics", 249.99),
    ("SKU-WATCH-001", "Apple Watch Series 9", "Electronics", 399.99),
    ("SKU-TABLET-001", "iPad Air", "Electronics", 599.99),
    ("SKU-KEYBD-001", "Logitech MX Keys", "Accessories", 99.99),
    ("SKU-MOUSE-001", "Logitech MX Master", "Accessories", 89.99),
    ("SKU-MONTR-001", "LG 27\" 4K Monitor", "Electronics", 449.99),
    ("SKU-CHAIR-001", "Herman Miller Aeron", "Furniture", 1395.00),
    ("SKU-DESK-001", "Standing Desk Pro", "Furniture", 699.99),
    ("SKU-LAMP-001", "BenQ ScreenBar", "Accessories", 109.99),
    ("SKU-CABLE-001", "USB-C Hub 7-in-1", "Accessories", 49.99),
    ("SKU-BAG-001", "Peak Design Everyday", "Accessories", 159.99),
    ("SKU-SPKR-001", "Sonos One", "Electronics", 219.99),
    ("SKU-WEBCAM-001", "Logitech Brio 4K", "Electronics", 179.99),
    ("SKU-SSD-001", "Samsung T7 2TB", "Electronics", 179.99),
    ("SKU-CHARGER-001", "Anker 100W GaN", "Accessories", 69.99),
]

CHANNELS = ["google_ads", "facebook", "instagram", "email", "organic_search",
            "direct", "tiktok", "youtube", "referral", "affiliate"]
CAMPAIGN_TYPES = ["acquisition", "retention", "reactivation", "upsell", "brand_awareness"]
CONVERSION_TYPES = ["purchase", "signup", "add_to_cart", "lead_form", "free_trial"]
DEVICES = ["desktop", "mobile_ios", "mobile_android", "tablet"]
BROWSERS = ["Chrome", "Safari", "Firefox", "Edge"]
EVENT_TYPES = [
    "page_view", "product_view", "add_to_cart", "remove_from_cart",
    "checkout_start", "checkout_complete", "search", "filter_applied",
    "wishlist_add", "review_view", "coupon_entered", "login", "logout",
]
ORDER_STATUSES = ["confirmed", "processing", "shipped", "delivered", "cancelled", "returned"]
PAYMENT_METHODS = ["credit_card", "debit_card", "paypal", "apple_pay", "google_pay", "bank_transfer"]
PAYMENT_STATUSES = ["completed", "pending", "failed", "refunded", "chargeback"]
CURRENCIES = ["USD", "USD", "USD", "USD", "EUR", "GBP", "CAD"]  # weighted toward USD
TIERS = ["free", "basic", "pro", "enterprise"]
GENDERS = ["M", "F", "NB", None]  # None = not provided


def rand_date(start_year=2023, end_year=2025):
    start = datetime.date(start_year, 1, 1)
    end = datetime.date(end_year, 12, 28)
    return start + datetime.timedelta(days=random.randint(0, (end - start).days))


def rand_datetime(start_year=2023, end_year=2025):
    d = rand_date(start_year, end_year)
    t = datetime.time(random.randint(0, 23), random.randint(0, 59), random.randint(0, 59))
    return datetime.datetime.combine(d, t)


def rand_email(first, last):
    domains = ["gmail.com", "yahoo.com", "outlook.com", "protonmail.com", "icloud.com", "hey.com"]
    sep = random.choice([".", "_", ""])
    num = random.randint(1, 9999)
    return f"{first.lower()}{sep}{last.lower()}{num}@{random.choice(domains)}"


def rand_phone():
    return f"+1-{random.randint(200,999)}-{random.randint(100,999)}-{random.randint(1000,9999)}"


def rand_ip():
    return f"{random.randint(1,223)}.{random.randint(0,255)}.{random.randint(0,255)}.{random.randint(1,254)}"


# ── 1. Customers ─────────────────────────────────────────────────────────────

def generate_customers(n=1500):
    rows = []
    for i in range(1, n + 1):
        first = random.choice(FIRST_NAMES)
        last = random.choice(LAST_NAMES)
        city_idx = random.randint(0, len(CITIES) - 1)
        signup = rand_date(2022, 2024)
        gender = random.choice(GENDERS)
        rows.append({
            "customer_id": f"C-{i:06d}",
            "first_name": first,
            "last_name": last,
            "email_address": rand_email(first, last),  # "email_address" not "email"
            "phone": rand_phone() if random.random() > 0.2 else "",
            "gender": gender if gender else "",
            "date_of_birth": rand_date(1960, 2005).isoformat() if random.random() > 0.3 else "",
            "city": CITIES[city_idx],
            "state_province": STATES[city_idx],  # "state_province" not "state"
            "country_code": "US",
            "registration_date": signup.isoformat(),  # "registration_date" not "signup_date"
            "subscription_tier": random.choice(TIERS),  # "subscription_tier" not "tier"
            "is_active": random.choice([True, True, True, True, False]),
            "lifetime_spend": round(random.uniform(0, 15000), 2),  # "lifetime_spend" not "lifetime_value"
            "loyalty_points": random.randint(0, 50000),
            "referral_source": random.choice(["organic", "referral", "paid_ad", "social", "partner", ""]),
        })
    path = os.path.join(OUT_DIR, "ecom_customers.csv")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    print(f"  ecom_customers.csv     → {len(rows):,} rows  (PK: customer_id)")
    return [r["customer_id"] for r in rows]


# ── 2. Products ──────────────────────────────────────────────────────────────

def generate_products():
    rows = []
    for sku, name, category, price in PRODUCT_CATALOG:
        rows.append({
            "product_sku": sku,         # PK — intentionally "sku" not "id"
            "product_name": name,
            "category": category,
            "base_price": price,
            "weight_kg": round(random.uniform(0.1, 10.0), 2),
            "is_active": True,
            "created_at": rand_date(2022, 2023).isoformat(),
        })
    path = os.path.join(OUT_DIR, "ecom_products.csv")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    print(f"  ecom_products.csv      → {len(rows):,} rows  (PK: product_sku)")
    return [r["product_sku"] for r in rows]


# ── 3. Orders ────────────────────────────────────────────────────────────────
# FK: buyer_id → customer_id  (intentionally "buyer" not "customer")

def generate_orders(customer_ids, n=8000):
    rows = []
    for i in range(1, n + 1):
        order_date = rand_date(2023, 2025)
        status = random.choice(ORDER_STATUSES)
        rows.append({
            "order_id": f"ORD-{i:07d}",
            "buyer_id": random.choice(customer_ids),  # FK → customer_id ← TRICK: "buyer" not "customer"
            "order_date": order_date.isoformat(),
            "status": status,
            "shipping_method": random.choice(["standard", "express", "overnight", "pickup"]),
            "shipping_city": random.choice(CITIES),
            "discount_pct": round(random.choice([0, 0, 0, 5, 10, 15, 20, 25]), 1),
            "coupon_code": f"PROMO{random.randint(100,999)}" if random.random() > 0.7 else "",
            "order_total": 0,  # will be computed from line items
            "currency": random.choice(CURRENCIES),
        })
    # Write after line items backfill order_total (see generate_line_items)
    print(f"  ecom_orders.csv        → {len(rows):,} rows  (PK: order_id, FK: buyer_id→customer_id)")
    return rows  # return full rows for backfill


# ── 4. Line Items ────────────────────────────────────────────────────────────
# FK: parent_order → order_id, sku_code → product_sku
# Tests indirect join: customer → order → line_item → product

def generate_line_items(order_ids, product_skus, n=20000):
    rows = []
    for i in range(1, n + 1):
        sku = random.choice(product_skus)
        price = next(p[3] for p in PRODUCT_CATALOG if p[0] == sku)
        qty = random.randint(1, 4)
        rows.append({
            "item_id": f"LI-{i:08d}",
            "parent_order": random.choice(order_ids),  # FK → order_id ← TRICK: "parent_order"
            "sku_code": sku,                            # FK → product_sku ← TRICK: "sku_code" vs "product_sku"
            "quantity": qty,
            "unit_price": price,
            "line_total": round(price * qty, 2),
            "is_gift": random.random() < 0.05,
        })
    path = os.path.join(OUT_DIR, "ecom_line_items.csv")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    print(f"  ecom_line_items.csv    → {len(rows):,} rows  (FK: parent_order→order_id, sku_code→product_sku)")

    # Backfill order_total from line items
    order_totals = {}
    for li in rows:
        oid = li["parent_order"]
        order_totals[oid] = order_totals.get(oid, 0) + li["line_total"]

    return rows, order_totals


# ── 5. Sessions (app/web analytics) ─────────────────────────────────────────
# FK: visitor_id → customer_id  (intentionally "visitor" not "customer")

def generate_sessions(customer_ids, n=30000):
    rows = []
    # Some sessions are anonymous (no visitor_id)
    for i in range(1, n + 1):
        is_anon = random.random() < 0.15
        started = rand_datetime(2023, 2025)
        duration = random.randint(5, 3600)
        ended = started + datetime.timedelta(seconds=duration)
        rows.append({
            "session_id": f"sess-{uuid.uuid4().hex[:12]}",
            "visitor_id": "" if is_anon else random.choice(customer_ids),  # FK → customer_id
            "started_at": started.isoformat(),
            "ended_at": ended.isoformat(),
            "duration_seconds": duration,
            "device_type": random.choice(DEVICES),
            "browser": random.choice(BROWSERS),
            "ip_address": rand_ip(),
            "landing_page": random.choice(["/", "/products", "/sale", "/category/electronics", "/search"]),
            "exit_page": random.choice(["/cart", "/checkout", "/products", "/", "/account"]),
            "page_views": random.randint(1, 25),
            "events_count": random.randint(1, 50),
            "utm_source": random.choice(["google", "facebook", "direct", "email", "tiktok", ""]),
            "utm_medium": random.choice(["cpc", "organic", "social", "email", ""]),
            "utm_campaign": random.choice(["spring_sale", "black_friday", "loyalty", "new_user", ""]),
            "converted": random.random() < 0.12,  # ~12% conversion rate
        })
    path = os.path.join(OUT_DIR, "ecom_sessions.csv")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    print(f"  ecom_sessions.csv      → {len(rows):,} rows  (FK: visitor_id→customer_id)")
    return rows


# ── 6. Campaigns ─────────────────────────────────────────────────────────────

def generate_campaigns(n=50):
    rows = []
    for i in range(1, n + 1):
        start = rand_date(2023, 2025)
        end = start + datetime.timedelta(days=random.randint(7, 90))
        rows.append({
            "campaign_id": f"CAMP-{i:04d}",
            "campaign_name": f"{random.choice(['Spring', 'Summer', 'Fall', 'Winter', 'Holiday', 'Flash', 'VIP', 'New'])} {random.choice(['Sale', 'Promo', 'Launch', 'Bundle', 'Clearance', 'Rewards'])} {random.randint(2023, 2025)}",
            "channel": random.choice(CHANNELS),
            "campaign_type": random.choice(CAMPAIGN_TYPES),
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "budget_usd": round(random.uniform(500, 50000), 2),
            "target_audience": random.choice(["all", "new_users", "churned", "high_value", "mobile_users"]),
        })
    path = os.path.join(OUT_DIR, "ecom_campaigns.csv")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    print(f"  ecom_campaigns.csv     → {len(rows):,} rows  (PK: campaign_id)")
    return [r["campaign_id"] for r in rows]


# ── 7. Conversions (attribution) ─────────────────────────────────────────────
# FK: lead_id → customer_id, campaign_code → campaign_id, attributed_order → order_id
# This table has the trickiest naming: all three FKs use completely different names

def generate_conversions(customer_ids, campaign_ids, order_ids, n=6000):
    rows = []
    for i in range(1, n + 1):
        has_order = random.random() < 0.6
        rows.append({
            "conversion_id": f"CONV-{i:07d}",
            "lead_id": random.choice(customer_ids),            # FK → customer_id  ← "lead" not "customer"
            "campaign_code": random.choice(campaign_ids),       # FK → campaign_id  ← "code" not "id"
            "attributed_order": random.choice(order_ids) if has_order else "",  # FK → order_id ← totally different
            "conversion_type": random.choice(CONVERSION_TYPES),
            "conversion_date": rand_datetime(2023, 2025).isoformat(),
            "revenue_attributed": round(random.uniform(0, 2000), 2) if has_order else 0,
            "touchpoints": random.randint(1, 12),
            "first_touch_channel": random.choice(CHANNELS),
            "last_touch_channel": random.choice(CHANNELS),
            "days_to_convert": random.randint(0, 90),
        })
    path = os.path.join(OUT_DIR, "ecom_conversions.csv")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    print(f"  ecom_conversions.csv   → {len(rows):,} rows  (FK: lead_id→customer, campaign_code→campaign, attributed_order→order)")
    return rows


# ── Main ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 70)
    print("Generating e-commerce test datasets")
    print("=" * 70)
    print()
    customer_ids = generate_customers(1500)
    product_skus = generate_products()
    order_rows = generate_orders(customer_ids, 8000)
    order_ids = [r["order_id"] for r in order_rows]
    _line_items, order_totals = generate_line_items(order_ids, product_skus, 20000)

    # Backfill order_total from line items and write orders CSV
    for r in order_rows:
        r["order_total"] = round(order_totals.get(r["order_id"], 0), 2)
    path = os.path.join(OUT_DIR, "ecom_orders.csv")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=order_rows[0].keys())
        w.writeheader()
        w.writerows(order_rows)

    generate_sessions(customer_ids, 30000)
    campaign_ids = generate_campaigns(50)
    generate_conversions(customer_ids, campaign_ids, order_ids, 6000)

    print()
    print("=" * 70)
    print("FK naming tricks for inference testing:")
    print("=" * 70)
    print("  orders.buyer_id           → customers.customer_id")
    print("  sessions.visitor_id       → customers.customer_id")
    print("  conversions.lead_id       → customers.customer_id")
    print("  conversions.campaign_code → campaigns.campaign_id")
    print("  conversions.attributed_order → orders.order_id")
    print("  line_items.parent_order   → orders.order_id")
    print("  line_items.sku_code       → products.product_sku")
    print()
    print("Indirect join chains:")
    print("  customer → order → line_item → product")
    print("  customer → conversion → campaign")
    print()
    print(f"Files written to: {OUT_DIR}")
