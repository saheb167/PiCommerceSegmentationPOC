#!/usr/bin/env python3
"""
End-to-end e-commerce evaluation script.
Uploads 7 datasets, runs inference, approves/rejects joins,
and tests segmentation + all 3 new features.
"""
import requests
import json
import sys
import os
import time

BASE = "http://localhost:8000"
TENANT = "default"
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "example_data")

PASS = 0
FAIL = 0
ERRORS = []


def check(label, condition, detail=""):
    global PASS, FAIL, ERRORS
    if condition:
        PASS += 1
        print(f"  ✓ {label}")
    else:
        FAIL += 1
        msg = f"  ✗ {label}" + (f" — {detail}" if detail else "")
        print(msg)
        ERRORS.append(msg)


def api(method, path, **kwargs):
    url = f"{BASE}{path}"
    headers = kwargs.pop("headers", {})
    headers["X-Tenant-ID"] = TENANT
    r = getattr(requests, method)(url, headers=headers, **kwargs)
    return r


# ─────────────────────────────────────────────────────────────────────────────
# Phase 1: Upload all 7 CSV files (auto-profiles during upload)
# ─────────────────────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("PHASE 1: Upload 7 e-commerce datasets")
print("=" * 70)

CSV_FILES = [
    "ecom_customers.csv",
    "ecom_products.csv",
    "ecom_orders.csv",
    "ecom_line_items.csv",
    "ecom_sessions.csv",
    "ecom_campaigns.csv",
    "ecom_conversions.csv",
]

dataset_ids = {}
for fname in CSV_FILES:
    path = os.path.join(DATA_DIR, fname)
    with open(path, "rb") as f:
        r = api("post", "/api/datasets/upload", files={"file": (fname, f, "text/csv")})
    data = r.json()
    ok = r.status_code == 200 and "dataset_id" in data
    check(f"Upload {fname}", ok, r.text[:200] if not ok else "")
    if "dataset_id" in data:
        dataset_ids[fname] = data["dataset_id"]
        print(f"      → {data.get('row_count', '?')} rows, {data.get('column_count', '?')} cols, "
              f"entity: {data.get('entity_type', '?')}")

# ─────────────────────────────────────────────────────────────────────────────
# Phase 2: Run relationship inference
# ─────────────────────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("PHASE 2: Run relationship inference")
print("=" * 70)

r = api("post", "/api/relationships/infer")
data = r.json()
proposals = data.get("proposals", [])
check("Inference returns proposals", r.status_code == 200 and len(proposals) > 0,
      f"count={len(proposals)}")

# Expected 7 real relationships:
# 1. orders.buyer_id → customers.customer_id
# 2. line_items.parent_order → orders.order_id
# 3. line_items.sku_code → products.product_sku
# 4. sessions.visitor_id → customers.customer_id
# 5. conversions.lead_id → customers.customer_id
# 6. conversions.campaign_code → campaigns.campaign_id
# 7. conversions.attributed_order → orders.order_id

print(f"\n  Found {len(proposals)} proposals:")
for p in proposals:
    print(f"    {p['child_table']}.{p['child_column']} → {p['parent_table']}.{p['parent_column']}"
          f"  (conf={p.get('confidence', 0):.2f})")

# ─────────────────────────────────────────────────────────────────────────────
# Phase 3: Review proposals — approve real FKs, reject false positives
# ─────────────────────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("PHASE 3: Review proposals (approve/reject)")
print("=" * 70)

EXPECTED_PAIRS = {
    ("buyer_id", "customer_id"),
    ("parent_order", "order_id"),
    ("sku_code", "product_sku"),
    ("visitor_id", "customer_id"),
    ("lead_id", "customer_id"),
    ("campaign_code", "campaign_id"),
    ("attributed_order", "order_id"),
}

approved = 0
rejected = 0
rejected_proposals = []

for p in proposals:
    pair = (p["child_column"], p["parent_column"])
    reverse_pair = (p["parent_column"], p["child_column"])
    is_real = pair in EXPECTED_PAIRS or reverse_pair in EXPECTED_PAIRS

    action = "approved" if is_real else "rejected"
    reason = "correct FK" if is_real else "false positive"

    r = api("post", f"/api/review/proposals/{p['proposal_id']}/decide", json={
        "action": action,
        "reason": reason,
    })
    if action == "approved":
        approved += 1
    else:
        rejected += 1
        rejected_proposals.append(p)
        print(f"    REJECTED: {p['child_table']}.{p['child_column']} → "
              f"{p['parent_table']}.{p['parent_column']}")

check(f"Approved {approved} real FKs", approved >= 7, f"expected >=7, got {approved}")
print(f"  Rejected {rejected} false positive(s)")

# ─────────────────────────────────────────────────────────────────────────────
# Phase 4: Check entities
# ─────────────────────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("PHASE 4: Verify entity registry")
print("=" * 70)

r = api("get", "/api/registry/entities")
data = r.json()
entities = data.get("entities", [])
entity_names = [e["entity_name"] for e in entities]
check("Entities loaded", len(entities) >= 7, f"count={len(entities)}")
print(f"  Entities: {entity_names}")

for ent in entities:
    rels = ent.get("relationships", [])
    if rels:
        print(f"    {ent['entity_name']}: {len(rels)} relationship(s)")

# ─────────────────────────────────────────────────────────────────────────────
# Phase 5: Test rejection memory (Feature 1)
# ─────────────────────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("PHASE 5: Test rejection memory (Feature 1)")
print("=" * 70)

if rejected > 0:
    initial_count = len(proposals)
    r = api("post", "/api/relationships/infer")
    data2 = r.json()
    proposals2 = data2.get("proposals", [])
    check("Re-inference suppresses rejected pairs",
          len(proposals2) < initial_count,
          f"before={initial_count}, after={len(proposals2)}")
    print(f"  First inference: {initial_count} proposals")
    print(f"  Second inference: {len(proposals2)} proposals (rejected suppressed)")

    # Verify no rejected pair reappears
    rejected_set = {(p["child_column"], p["parent_column"]) for p in rejected_proposals}
    reappeared = [(p["child_column"], p["parent_column"]) for p in proposals2
                  if (p["child_column"], p["parent_column"]) in rejected_set]
    check("No rejected pair reappears", len(reappeared) == 0,
          f"reappeared: {reappeared}")
else:
    print("  No false positives rejected — cannot test rejection memory")
    print("  (This means inference was perfectly precise)")

# ─────────────────────────────────────────────────────────────────────────────
# Phase 6: Segmentation — Realistic e-commerce scenarios
# ─────────────────────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("PHASE 6: Segmentation — realistic e-commerce scenarios")
print("=" * 70)

segment_tests = [
    # ── A. Simple field conditions ──
    {
        "name": "Active Customers",
        "desc": "Customers with is_active = true",
        "base": "Customer",
        "condition": {"type": "field", "entity": "Customer", "field": "is_active",
                      "operator": "eq", "value": True},
        "expect_positive": True,
    },
    {
        "name": "Enterprise Tier",
        "desc": "Customers on enterprise subscription",
        "base": "Customer",
        "condition": {"type": "field", "entity": "Customer", "field": "subscription_tier",
                      "operator": "eq", "value": "enterprise"},
        "expect_positive": True,
    },
    {
        "name": "High Lifetime Spend",
        "desc": "Customers with lifetime spend > $10,000",
        "base": "Customer",
        "condition": {"type": "field", "entity": "Customer", "field": "lifetime_spend",
                      "operator": "gt", "value": 10000},
        "expect_positive": True,
    },
    {
        "name": "New Customers (2024+)",
        "desc": "Customers registered in 2024 or later",
        "base": "Customer",
        "condition": {"type": "field", "entity": "Customer", "field": "registration_date",
                      "operator": "gte", "value": "2024-01-01"},
        "expect_positive": True,
    },

    # ── B. Cross-entity EXISTS ──
    {
        "name": "Customers With Orders",
        "desc": "Any customer who placed at least one order",
        "base": "Customer",
        "condition": {"type": "field", "entity": "Order", "field": "order_id",
                      "operator": "is_not_null", "value": None},
        "expect_positive": True,
    },
    {
        "name": "Customers With Sessions",
        "desc": "Customers who have browsed the site",
        "base": "Customer",
        "condition": {"type": "field", "entity": "Session", "field": "session_id",
                      "operator": "is_not_null", "value": None},
        "expect_positive": True,
    },
    {
        "name": "Customers With Delivered Orders",
        "desc": "Customers whose orders have been delivered",
        "base": "Customer",
        "condition": {"type": "field", "entity": "Order", "field": "status",
                      "operator": "eq", "value": "delivered"},
        "expect_positive": True,
    },

    # ── C. Aggregates ──
    {
        "name": "Frequent Buyers (5+ orders)",
        "desc": "Customers with at least 5 orders",
        "base": "Customer",
        "condition": {"type": "aggregate", "entity": "Order", "function": "count",
                      "field": None, "operator": "gte", "value": 5},
        "expect_positive": True,
    },
    {
        "name": "Big Spenders (order total > $5000)",
        "desc": "Customers with total order value exceeding $5000",
        "base": "Customer",
        "condition": {"type": "aggregate", "entity": "Order", "function": "sum",
                      "field": "order_total", "operator": "gt", "value": 5000},
        "expect_positive": True,
    },
    {
        "name": "Avg Order > $500",
        "desc": "Customers with average order value above $500",
        "base": "Customer",
        "condition": {"type": "aggregate", "entity": "Order", "function": "avg",
                      "field": "order_total", "operator": "gt", "value": 500},
        "expect_positive": True,
    },
    {
        "name": "Multi-Channel Converts",
        "desc": "Customers with 3+ distinct conversion channels",
        "base": "Customer",
        "condition": {"type": "aggregate", "entity": "Conversion", "function": "count_distinct",
                      "field": "first_touch_channel", "operator": "gte", "value": 3},
        "expect_positive": True,
    },

    # ── D. Aggregates with filters ──
    {
        "name": "Express Buyers (3+ express orders)",
        "desc": "Customers with 3+ orders shipped via express",
        "base": "Customer",
        "condition": {"type": "aggregate", "entity": "Order", "function": "count",
                      "field": None, "operator": "gte", "value": 3,
                      "filter": {"type": "field", "entity": "Order", "field": "shipping_method",
                                 "operator": "eq", "value": "express"}},
        "expect_positive": True,
    },
    {
        "name": "Heavy Desktop Users",
        "desc": "Customers with 10+ desktop sessions",
        "base": "Customer",
        "condition": {"type": "aggregate", "entity": "Session", "function": "count",
                      "field": None, "operator": "gte", "value": 10,
                      "filter": {"type": "field", "entity": "Session", "field": "device_type",
                                 "operator": "eq", "value": "desktop"}},
        "expect_positive": True,
    },

    # ── E. Composite conditions ──
    {
        "name": "VIP Segment",
        "desc": "Active enterprise customers with high spend",
        "base": "Customer",
        "condition": {"type": "and", "conditions": [
            {"type": "field", "entity": "Customer", "field": "is_active",
             "operator": "eq", "value": True},
            {"type": "field", "entity": "Customer", "field": "subscription_tier",
             "operator": "eq", "value": "enterprise"},
            {"type": "field", "entity": "Customer", "field": "lifetime_spend",
             "operator": "gt", "value": 5000},
        ]},
        "expect_positive": True,
    },
    {
        "name": "Churning Risk",
        "desc": "Inactive customers who were once high spenders",
        "base": "Customer",
        "condition": {"type": "and", "conditions": [
            {"type": "field", "entity": "Customer", "field": "is_active",
             "operator": "eq", "value": False},
            {"type": "field", "entity": "Customer", "field": "lifetime_spend",
             "operator": "gt", "value": 3000},
        ]},
        "expect_positive": True,
    },
    {
        "name": "Mobile-First High Engagers",
        "desc": "Customers with mobile sessions and high page views",
        "base": "Customer",
        "condition": {"type": "and", "conditions": [
            {"type": "field", "entity": "Session", "field": "device_type",
             "operator": "in", "value": ["mobile_ios", "mobile_android"]},
            {"type": "aggregate", "entity": "Session", "function": "sum",
             "field": "page_views", "operator": "gte", "value": 50},
        ]},
        "expect_positive": True,
    },
    {
        "name": "New OR Referral Customers",
        "desc": "Customers who are new (2024+) or came via referral",
        "base": "Customer",
        "condition": {"type": "or", "conditions": [
            {"type": "field", "entity": "Customer", "field": "registration_date",
             "operator": "gte", "value": "2024-01-01"},
            {"type": "field", "entity": "Customer", "field": "referral_source",
             "operator": "eq", "value": "referral"},
        ]},
        "expect_positive": True,
    },
    {
        "name": "Non-Converting Browsers",
        "desc": "Customers with sessions but no orders",
        "base": "Customer",
        "condition": {"type": "and", "conditions": [
            {"type": "field", "entity": "Session", "field": "session_id",
             "operator": "is_not_null", "value": None},
            {"type": "not", "condition": {
                "type": "field", "entity": "Order", "field": "order_id",
                "operator": "is_not_null", "value": None,
            }},
        ]},
        "expect_positive": True,
    },

    # ── F. Aggregate + time window ──
    {
        "name": "Recent Active (orders in last 180 days)",
        "desc": "Customers who placed orders in the last 180 days",
        "base": "Customer",
        "condition": {"type": "aggregate", "entity": "Order", "function": "count",
                      "field": None, "operator": "gte", "value": 1,
                      "time_window": {"field": "order_date", "last_n_days": 180}},
        "expect_positive": True,
    },

    # ── G. Multi-hop cross-entity ──
    {
        "name": "Campaign-Attributed Customers",
        "desc": "Customers with at least one conversion from an acquisition campaign",
        "base": "Customer",
        "condition": {"type": "field", "entity": "Conversion", "field": "conversion_type",
                      "operator": "eq", "value": "purchase"},
        "expect_positive": True,
    },
]

created_segment_ids = {}
segment_counts = {}

for i, test in enumerate(segment_tests, 1):
    r = api("post", "/api/segments", json={
        "name": test["name"],
        "description": test["desc"],
        "base_entity": test["base"],
        "condition": test["condition"],
    })
    data = r.json()
    ok = r.status_code == 200 and "segment_id" in data
    check(f"[{i:02d}] Create '{test['name']}'", ok, r.text[:200] if not ok else "")
    if ok:
        sid = data["segment_id"]
        created_segment_ids[test["name"]] = sid

        # Preview (compile + count)
        rp = api("post", "/api/segments/preview", json={
            "base_entity": test["base"],
            "condition": test["condition"],
        })
        pd = rp.json()
        count = pd.get("count", 0)
        segment_counts[test["name"]] = count

        if test["expect_positive"]:
            check(f"     Preview '{test['name']}' count > 0", count > 0,
                  f"count={count}, err={pd.get('error', pd.get('detail', ''))}")
        else:
            check(f"     Preview '{test['name']}' count = 0", count == 0, f"count={count}")

        print(f"      → {count:,} members")

# ─────────────────────────────────────────────────────────────────────────────
# Phase 7: Materialize a segment + test golden query lifecycle
# ─────────────────────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("PHASE 7: Materialize + Golden Query lifecycle (Feature 3)")
print("=" * 70)

# Pick "VIP Segment" for golden query promotion
vip_sid = created_segment_ids.get("VIP Segment")
if vip_sid:
    # Materialize
    r = api("post", f"/api/segments/{vip_sid}/materialize")
    data = r.json()
    check("Materialize VIP Segment", r.status_code == 200 and data.get("status") == "success",
          r.text[:200])
    print(f"  → member_count={data.get('count', '?')}, "
          f"eligible_for_golden={data.get('eligible_for_golden', '?')}")

    check("eligible_for_golden is True", data.get("eligible_for_golden") is True)

    # Promote to golden query
    r = api("post", "/api/golden-queries", json={
        "segment_id": vip_sid,
        "name": "VIP Customers",
        "description": "Active enterprise tier with lifetime spend > $5k"
    })
    data = r.json()
    check("Promote VIP to golden query", r.status_code == 200 and "golden_id" in data, r.text[:200])
    golden_id_1 = data.get("golden_id")
    print(f"  → golden_id={golden_id_1}")

    # Re-materialize should show eligible_for_golden=False
    r = api("post", f"/api/segments/{vip_sid}/materialize")
    data = r.json()
    check("Re-materialize: eligible_for_golden=False",
          data.get("eligible_for_golden") is False)

    # Materialize and promote a second segment
    freq_sid = created_segment_ids.get("Frequent Buyers (5+ orders)")
    if freq_sid:
        r = api("post", f"/api/segments/{freq_sid}/materialize")
        data = r.json()
        check("Materialize Frequent Buyers", data.get("status") == "success")

        r = api("post", "/api/golden-queries", json={
            "segment_id": freq_sid,
            "name": "Frequent Buyers",
            "description": "Customers who placed 5 or more orders"
        })
        data = r.json()
        check("Promote Frequent Buyers to golden", "golden_id" in data, r.text[:200])
        golden_id_2 = data.get("golden_id")

    # List golden queries
    r = api("get", "/api/golden-queries")
    gqs = r.json().get("items", [])
    check("List golden queries returns 2", len(gqs) == 2, f"count={len(gqs)}")
    for gq in gqs:
        print(f"    Golden: {gq.get('name')} (members={gq.get('member_count', '?')})")

    # Try duplicate promotion — should fail
    r = api("post", "/api/golden-queries", json={
        "segment_id": vip_sid,
        "name": "Duplicate VIP",
    })
    check("Duplicate promotion blocked", r.status_code != 200, r.text[:200])

    # Delete one golden query
    if golden_id_1:
        r = api("delete", f"/api/golden-queries/{golden_id_1}")
        check("Delete golden query", r.status_code == 200)

        r = api("get", "/api/golden-queries")
        gqs = r.json().get("items", [])
        check("Golden queries count after delete = 1", len(gqs) == 1)
else:
    print("  VIP Segment not created — skipping")

# ─────────────────────────────────────────────────────────────────────────────
# Phase 8: Test segment suggestion (Feature 2)
# ─────────────────────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("PHASE 8: Segment suggestion (Feature 2)")
print("=" * 70)

r = api("post", "/api/segments/suggest", json={
    "goal": "customers who spent more than $5000 and placed at least 3 orders"
})
data = r.json()

if r.status_code == 200 and data.get("status") == "success":
    check("Suggest segment — success", True)
    print(f"  → base_entity={data.get('base_entity')}")
    print(f"  → preview_count={data.get('preview_count')}")
    print(f"  → explanation={data.get('explanation', '')[:120]}")
elif r.status_code == 503:
    check("Suggest segment — LLM disabled (expected if no API key)", True)
    print(f"  → LLM disabled, skipping suggestion tests")
elif r.status_code == 200 and data.get("status") in ("validation_error", "compilation_error"):
    check("Suggest segment — LLM returned invalid DSL", False,
          f"status={data.get('status')}, error={data.get('error', '')[:100]}")
else:
    check("Suggest segment", False, f"status={r.status_code}, body={r.text[:200]}")

# Second suggestion test
if r.status_code != 503:
    r = api("post", "/api/segments/suggest", json={
        "goal": "find customers who browse on mobile but never purchase"
    })
    data2 = r.json()
    if r.status_code == 200 and data2.get("status") == "success":
        check("Suggest segment #2 — success", True)
        print(f"  → preview_count={data2.get('preview_count')}")

# ─────────────────────────────────────────────────────────────────────────────
# Phase 9: Diagnostics
# ─────────────────────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print("PHASE 9: Diagnostics")
print("=" * 70)

r = api("get", "/api/diagnostics")
data = r.json()
check("Diagnostics returns entity cache info",
      data.get("entity_cache", {}).get("entity_count", 0) >= 7,
      f"entity_count={data.get('entity_cache', {}).get('entity_count')}")
print(f"  → entities={data.get('entity_cache', {}).get('entity_count')}, "
      f"cache_warm={data.get('entity_cache', {}).get('is_warm')}")

# ─────────────────────────────────────────────────────────────────────────────
# Summary
# ─────────────────────────────────────────────────────────────────────────────
print("\n" + "=" * 70)
print(f"EVALUATION COMPLETE: {PASS} passed, {FAIL} failed")
print("=" * 70)

if segment_counts:
    print("\n┌─────────────────────────────────────────────────────┬──────────┐")
    print("│ Segment                                             │ Members  │")
    print("├─────────────────────────────────────────────────────┼──────────┤")
    for name, count in segment_counts.items():
        print(f"│ {name:51s} │ {count:>8,} │")
    print("└─────────────────────────────────────────────────────┴──────────┘")

if ERRORS:
    print(f"\nFailures:")
    for e in ERRORS:
        print(e)

sys.exit(0 if FAIL == 0 else 1)
