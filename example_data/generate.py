"""
Generate example CSV datasets with intentionally mismatched column names
to demonstrate AI-powered schema inference and relationship discovery.

Tables:
  - customers.csv   (1000 rows) — customer_id, full_name, email, phone, ...
  - orders.csv      (5000 rows) — order_id, user_id (FK→customer_id), ...
  - events.csv      (20000 rows) — event_id, account_id (FK→customer_id), ...
  - payments.csv    (4000 rows) — payment_id, payer_id (FK→customer_id), order_ref (FK→order_id), ...
"""

import csv
import os
import random
import datetime
import uuid

random.seed(42)

OUT_DIR = os.path.dirname(os.path.abspath(__file__))

# ── Helpers ──────────────────────────────────────────────────────────────────

FIRST_NAMES = [
    "Alice", "Bob", "Carol", "David", "Eve", "Frank", "Grace", "Hank",
    "Ivy", "Jack", "Karen", "Leo", "Mia", "Noah", "Olivia", "Pete",
    "Quinn", "Rita", "Sam", "Tina", "Uma", "Vince", "Wendy", "Xander",
    "Yara", "Zane", "Aiden", "Bella", "Caleb", "Diana", "Ethan", "Fiona",
]
LAST_NAMES = [
    "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller",
    "Davis", "Rodriguez", "Martinez", "Hernandez", "Lopez", "Gonzalez",
    "Wilson", "Anderson", "Thomas", "Taylor", "Moore", "Jackson", "Martin",
    "Lee", "Perez", "Thompson", "White", "Harris", "Sanchez", "Clark",
    "Ramirez", "Lewis", "Robinson", "Walker", "Young", "Allen", "King",
]
CITIES = [
    "New York", "Los Angeles", "Chicago", "Houston", "Phoenix", "Philadelphia",
    "San Antonio", "San Diego", "Dallas", "San Jose", "Austin", "Denver",
    "Seattle", "Portland", "Boston", "Atlanta", "Miami", "Nashville",
]
STATES = [
    "NY", "CA", "IL", "TX", "AZ", "PA", "TX", "CA", "TX", "CA",
    "TX", "CO", "WA", "OR", "MA", "GA", "FL", "TN",
]
COUNTRIES = ["US"] * 18
PRODUCTS = [
    ("Laptop", 899.99), ("Headphones", 79.99), ("Keyboard", 49.99),
    ("Mouse", 29.99), ("Monitor", 349.99), ("Webcam", 69.99),
    ("USB Hub", 24.99), ("Desk Lamp", 39.99), ("Chair", 299.99),
    ("Standing Desk", 549.99), ("Cable Kit", 19.99), ("Mousepad", 14.99),
    ("Speaker", 89.99), ("Microphone", 129.99), ("Tablet", 449.99),
]
EVENT_TYPES = [
    "page_view", "add_to_cart", "remove_from_cart", "checkout_started",
    "search", "product_viewed", "signup", "login", "logout",
    "wishlist_add", "review_submitted", "coupon_applied",
]
PAYMENT_METHODS = ["credit_card", "debit_card", "paypal", "bank_transfer", "apple_pay"]
STATUSES = ["completed", "pending", "failed", "refunded"]
TIERS = ["free", "basic", "premium", "enterprise"]


def rand_date(start_year=2023, end_year=2025):
    start = datetime.date(start_year, 1, 1)
    end = datetime.date(end_year, 12, 31)
    delta = (end - start).days
    return start + datetime.timedelta(days=random.randint(0, delta))


def rand_datetime(start_year=2023, end_year=2025):
    d = rand_date(start_year, end_year)
    t = datetime.time(random.randint(0, 23), random.randint(0, 59), random.randint(0, 59))
    return datetime.datetime.combine(d, t)


def rand_email(first, last):
    domains = ["gmail.com", "yahoo.com", "outlook.com", "company.io", "mail.org"]
    sep = random.choice([".", "_", ""])
    return f"{first.lower()}{sep}{last.lower()}{random.randint(1, 999)}@{random.choice(domains)}"


def rand_phone():
    return f"+1{random.randint(200, 999)}{random.randint(1000000, 9999999)}"


# ── Generate customers.csv ──────────────────────────────────────────────────

def generate_customers(n=1000):
    rows = []
    for i in range(1, n + 1):
        first = random.choice(FIRST_NAMES)
        last = random.choice(LAST_NAMES)
        city_idx = random.randint(0, len(CITIES) - 1)
        rows.append({
            "customer_id": f"CUST-{i:06d}",
            "full_name": f"{first} {last}",
            "email": rand_email(first, last),
            "phone_number": rand_phone() if random.random() > 0.15 else "",
            "city": CITIES[city_idx],
            "state": STATES[city_idx],
            "country": COUNTRIES[city_idx],
            "signup_date": rand_date(2022, 2024).isoformat(),
            "tier": random.choice(TIERS),
            "is_active": random.choice([True, True, True, False]),
            "lifetime_value": round(random.uniform(0, 5000), 2),
        })
    path = os.path.join(OUT_DIR, "customers.csv")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    print(f"  customers.csv  → {len(rows)} rows")
    return [r["customer_id"] for r in rows]


# ── Generate orders.csv ─────────────────────────────────────────────────────
# NOTE: FK column is "user_id" (not customer_id) — tests relationship inference

def generate_orders(customer_ids, n=5000):
    rows = []
    for i in range(1, n + 1):
        product = random.choice(PRODUCTS)
        qty = random.randint(1, 5)
        rows.append({
            "order_id": f"ORD-{i:07d}",
            "user_id": random.choice(customer_ids),  # Intentionally different name
            "product_name": product[0],
            "quantity": qty,
            "unit_price": product[1],
            "total_amount": round(product[1] * qty, 2),
            "order_date": rand_date(2023, 2025).isoformat(),
            "status": random.choice(["completed", "shipped", "processing", "cancelled"]),
            "shipping_city": random.choice(CITIES),
        })
    path = os.path.join(OUT_DIR, "orders.csv")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    print(f"  orders.csv     → {len(rows)} rows")
    return [r["order_id"] for r in rows]


# ── Generate events.csv ─────────────────────────────────────────────────────
# NOTE: FK column is "account_id" — tests relationship inference

def generate_events(customer_ids, n=20000):
    rows = []
    for i in range(1, n + 1):
        rows.append({
            "event_id": str(uuid.uuid4())[:12],
            "account_id": random.choice(customer_ids),  # Intentionally different name
            "event_type": random.choice(EVENT_TYPES),
            "occurred_at": rand_datetime(2023, 2025).isoformat(),
            "page_url": f"/products/{random.randint(100, 999)}" if random.random() > 0.3 else f"/category/{random.choice(['electronics', 'accessories', 'furniture'])}",
            "session_id": f"sess-{random.randint(10000, 99999)}",
            "device_type": random.choice(["desktop", "mobile", "tablet"]),
        })
    path = os.path.join(OUT_DIR, "events.csv")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    print(f"  events.csv     → {len(rows)} rows")


# ── Generate payments.csv ───────────────────────────────────────────────────
# NOTE: FK columns are "payer_id" (→customer_id) and "order_ref" (→order_id)

def generate_payments(customer_ids, order_ids, n=4000):
    rows = []
    for i in range(1, n + 1):
        rows.append({
            "payment_id": f"PAY-{i:07d}",
            "payer_id": random.choice(customer_ids),  # FK → customer_id
            "order_ref": random.choice(order_ids),     # FK → order_id
            "amount": round(random.uniform(10, 2000), 2),
            "currency": random.choice(["USD", "USD", "USD", "EUR", "GBP"]),
            "payment_method": random.choice(PAYMENT_METHODS),
            "payment_date": rand_date(2023, 2025).isoformat(),
            "status": random.choice(STATUSES),
        })
    path = os.path.join(OUT_DIR, "payments.csv")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    print(f"  payments.csv   → {len(rows)} rows")


# ── Main ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("Generating example datasets...")
    customer_ids = generate_customers(1000)
    order_ids = generate_orders(customer_ids, 5000)
    generate_events(customer_ids, 20000)
    generate_payments(customer_ids, order_ids, 4000)
    print(f"\nAll files written to: {OUT_DIR}")
    print("Upload these via the Streamlit UI to test the pipeline.")
