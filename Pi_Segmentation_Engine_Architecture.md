# Pi Segmentation Engine

## Architecture, Capabilities & Strategic Assessment

**Document Version:** 1.0
**Date:** May 2025
**Classification:** Internal - Strategic

---

# 1. Executive Summary

Pi Segmentation Engine is a rule-based customer segmentation platform built as the foundation for an in-house campaign manager. It ingests CSV datasets, automatically profiles columns and detects semantic types, infers foreign-key relationships between tables using statistical and name-based signals, and compiles a structured condition DSL into optimized SQL for audience extraction.

The current MVP is functional and validated across 64 end-to-end tests with a 7-table e-commerce dataset (65,000+ rows, 7 entities, 20 segment scenarios). It handles field filters, cross-entity joins, aggregates with filters, time windows, composite AND/OR/NOT logic, and multi-hop relationship traversal.

This document covers what the MVP includes, what Phase 2 must add, how the platform compares to market alternatives, and whether building in-house is the right strategic choice for selling to external enterprise clients.

---

# 2. Current Architecture (MVP)

## 2.1 Technology Stack

| Layer | Technology | Role |
|-------|-----------|------|
| API Server | FastAPI (Python) | REST API, 20 endpoints |
| Analytics Engine | DuckDB | Column-oriented SQL execution, CSV ingestion, segment materialization |
| Metadata Store | SQLite (WAL mode) | 10 tables for datasets, profiles, relationships, segments, golden queries, audit |
| LLM Integration | Claude API (optional) | Table classification, join validation, natural language segment suggestion |
| Frontend | React 18 + Tailwind CSS | Single HTML file SPA served by FastAPI, no build tools |
| Parallelism | ThreadPoolExecutor | 4 workers for profiling, 4 for inference, 1 for LLM |

## 2.2 Core Pipeline

The pipeline operates in five sequential stages:

**Stage 1: Ingest** - Upload CSV files. DuckDB auto-detects column types. Tables stored in raw schema with tenant prefix.

**Stage 2: Profile** - Parallel column profiling (4 workers). Computes null rates, distinct counts, min/max, top-K frequencies, regex pattern matching (email, phone, UUID, URL, IP, date). Infers 17 semantic types with confidence scores. Detects PK candidates and PII tiers.

**Stage 3: Classify** - AI or rule-based entity classification. Maps tables to entity types (Customer, Order, Product, Session, Campaign, etc.) using table name and column heuristics. Auto-registers entities in the registry with fields and metadata.

**Stage 4: Infer Relationships** - Statistical FK inference across all profiled tables. Evaluates every column pair using inclusion ratio, parent uniqueness, Jaccard name similarity with synonym expansion, and semantic type matching. Produces scored proposals for human review. Supports rejection memory to suppress previously rejected false positives.

**Stage 5: Segment** - Visual condition builder compiles a structured AST into DuckDB SQL. Supports 7 condition types, 12 operators, cross-entity EXISTS subqueries, aggregate CTEs with filters and time windows, and nested AND/OR/NOT logic. Preview returns count + sample IDs + compiled SQL. Materialize creates persistent tables.

## 2.3 Segment DSL

The condition DSL is a discriminated union on the "type" field:

| Condition Type | Purpose | Example |
|---------------|---------|---------|
| field | Single-column filter | subscription_tier = "enterprise" |
| aggregate | GROUP BY with HAVING | COUNT(orders) >= 5 |
| event | Event occurrence check | performed "purchase" at least 3 times |
| segment_ref | Reference another segment | Members of "VIP Segment" |
| and | All conditions must match | active AND enterprise AND spend > 5000 |
| or | Any condition must match | new customer OR referral source |
| not | Negate a condition | NOT (has placed orders) |

Supported operators: eq, neq, gt, gte, lt, lte, in, not_in, is_null, is_not_null, contains, not_contains, between.

Aggregates support: count, sum, avg, min, max, count_distinct, with optional row-level filters and time windows (last_n_days, since, until).

## 2.4 Three Recently Added Features

**Rejection Memory** - Previously rejected FK proposals are loaded as a suppression set during re-inference. Both directions of a rejected pair are suppressed. Prevents the same false positive from being re-proposed after each inference run.

**Golden Query Storage** - Proven segment conditions can be promoted to reusable templates. Requires the source segment to be materialized with member_count > 0. Used as few-shot examples for LLM-based segment suggestion. Full CRUD lifecycle (promote, list, delete).

**Goal-Based Segment Suggestion** - Natural language input ("find customers who spent more than $5000 and placed at least 3 orders") is converted to valid DSL by the LLM. The prompt includes entity schema, field types, semantic types, relationships, available operators, and up to 5 golden query examples for few-shot learning. Returns a validated condition with preview count, or structured error if the generated DSL fails validation.

## 2.5 Performance Characteristics

| Operation | Typical Latency | Notes |
|-----------|----------------|-------|
| CSV Upload + Profile (1500 rows, 15 cols) | 1-2 seconds | 4 parallel workers |
| Relationship Inference (7 tables) | 2-5 seconds | 4 parallel workers |
| Segment Preview (simple field) | 5-20 ms | DuckDB columnar scan |
| Segment Preview (aggregate + filter) | 20-100 ms | CTE compilation |
| Segment Materialize | 5-50 ms | CTAS in DuckDB |
| LLM Segment Suggestion | 3-8 seconds | Claude API call |

## 2.6 Validated Test Results

64 end-to-end tests pass across:
- 7 CSV uploads with automatic entity classification
- 8 relationship proposals (7 correct FKs + 1 false positive correctly identified)
- Rejection memory suppression verified
- 20 segmentation scenarios including field filters, cross-entity EXISTS, aggregates, aggregates with filters, composite AND/OR/NOT, time windows, multi-hop joins
- Golden query lifecycle (promote, list, duplicate-block, delete)
- AI suggestion endpoint (503 when LLM disabled, functional when enabled)

---

# 3. What Is Included in the MVP

## 3.1 Capabilities Present

| Capability | Status | Detail |
|-----------|--------|--------|
| CSV data ingestion | Done | Auto-type detection via DuckDB |
| Column profiling | Done | 17 semantic types, PII detection, PK candidates |
| FK relationship inference | Done | Statistical + name-based with synonym expansion |
| Human review workflow | Done | Approve/reject/bulk-approve with confidence thresholds |
| Rejection memory | Done | Suppresses re-proposed false positives |
| Entity auto-registration | Done | Maps tables to logical entities with fields |
| Rule-based segmentation | Done | 7 condition types, 12 operators, nested logic |
| Cross-entity joins | Done | EXISTS subqueries for related entities |
| Aggregates with filters | Done | count/sum/avg/min/max/count_distinct with row-level filters |
| Time-windowed conditions | Done | last_n_days, since, until |
| Segment preview | Done | Count + sample IDs + compiled SQL + execution time |
| Segment materialization | Done | Persistent tables in DuckDB mat schema |
| Golden query templates | Done | Promote, list, delete reusable conditions |
| AI segment suggestion | Done | Natural language to DSL with few-shot learning |
| Professional web UI | Done | React SPA with 8 pages, visual condition builder |
| Multi-tenant isolation | Partial | Column-level tenant prefix, single-tenant config |
| Audit trail | Schema exists | Table created but not actively populated |

---

# 4. What Is Missing - Phase 2 Roadmap

## 4.1 Critical Gaps for Enterprise Readiness

### P0 - Must Have Before External Sales

| Gap | Why It Matters | Effort Estimate |
|-----|---------------|-----------------|
| **Real-time event ingestion** | Enterprises need live behavioral data, not just CSV uploads. Cart abandonment, page views, purchases must flow in real-time. | Build Kafka/Kinesis consumer or webhook receiver. 6-8 weeks. |
| **Identity resolution** | Merging anonymous IDs, device IDs, email, phone into unified profiles. Without this, segmentation is per-table, not per-person. | Deterministic matching engine with merge rules. 8-12 weeks. |
| **Authentication and RBAC** | No auth exists. Enterprise clients need SSO, role-based access (admin/marketer/analyst), workspace isolation. | JWT + OAuth2 + role middleware. 4-6 weeks. |
| **Dynamic segments** | Current segments are static snapshots. Enterprises need segments that auto-update as user behavior changes. | Incremental segment computation or materialized view refresh. 4-6 weeks. |
| **Segment activation / export** | Computed segments must flow to downstream systems (campaign execution, ad platforms, warehouses). Currently segments are only queryable via API. | Webhook push, CSV export, warehouse sync, API connectors. 6-8 weeks. |
| **Horizontal scalability** | DuckDB is single-node. At 100M+ profiles, need ClickHouse, StarRocks, or distributed DuckDB (MotherDuck). | Engine abstraction layer + migration. 4-8 weeks. |

### P1 - Should Have for Competitive Parity

| Gap | Why It Matters |
|-----|---------------|
| **RFM analysis** | Standard e-commerce/fintech segmentation model. Recency, Frequency, Monetary scoring. |
| **Cohort analysis** | Group users by acquisition date or lifecycle stage. |
| **Predictive segments** | ML-based propensity scores (churn, conversion, LTV). Requires feature store integration. |
| **Segment overlap analysis** | Understand audience intersection to prevent over-messaging. |
| **Journey orchestration** | Multi-step, time-delayed campaign flows triggered by segment entry/exit. |
| **Visual drag-and-drop builder** | Current builder is functional but form-based. Enterprise marketers expect drag-and-drop. |
| **SDK for event collection** | Web, iOS, Android SDKs for direct event ingestion without CSV intermediary. |

### P2 - Nice to Have for Differentiation

| Gap | Why It Matters |
|-----|---------------|
| **Segment versioning and rollback** | Track condition history, diff changes, restore previous versions. |
| **Data quality monitoring** | Freshness alerts, anomaly detection, schema drift warnings. |
| **Custom computed attributes** | User-defined calculations (e.g., "days since last purchase") as reusable fields. |
| **Lookalike audiences** | Find similar users to a seed segment using ML embeddings. |
| **A/B test integration** | Split segments for experiment groups with statistical significance tracking. |
| **GDPR tooling** | Right-to-erasure, consent management, data access request automation. |
| **Multi-language support** | UI localization for non-English enterprise clients. |

---

# 5. Market Comparison

## 5.1 Positioning Map

| Platform | Type | Segmentation | Campaign Execution | Real-Time | Identity Resolution | Open Source |
|----------|------|-------------|-------------------|-----------|--------------------|----|
| **Pi Segmentation (current)** | Rule-based engine | Yes (batch) | No | No | No | Proprietary |
| **Segment (Twilio)** | Data router + CDP | Via Engage add-on | Via Twilio/SendGrid | Yes | Yes (Unify) | No |
| **CleverTap** | Engagement platform | Yes (real-time) | Yes (omnichannel) | Yes | Yes | No |
| **Braze** | Campaign execution | Yes (real-time) | Yes (omnichannel) | Yes | Basic | No |
| **MoEngage** | Engagement platform | Yes (real-time) | Yes (omnichannel) | Yes | Yes | No |
| **Apache Unomi** | Profile/event server | Yes (rule-based) | No | Yes | Basic | Yes (Apache 2.0) |
| **RudderStack** | Data router | Via warehouse | No | Yes | Yes | Yes (AGPL) |

## 5.2 Detailed Comparison: Pi vs CleverTap

| Dimension | Pi Segmentation (MVP) | CleverTap |
|-----------|----------------------|-----------|
| **Segmentation depth** | 7 condition types, nested logic, cross-entity joins, aggregates with filters, time windows | Behavioral, lifecycle, RFM, predictive, cohort, custom events |
| **Data ingestion** | CSV upload (batch) | SDKs (web, iOS, Android), server-side API, real-time |
| **Identity resolution** | None | Cross-device, cross-platform |
| **Campaign execution** | None | Push, email, SMS, WhatsApp, in-app, web |
| **Journey orchestration** | None | Visual journey builder with triggers and delays |
| **AI/ML** | LLM segment suggestion, table classification | Churn prediction, conversion propensity, send-time optimization |
| **Scale** | Tested at 65K rows | Handles billions of events/day |
| **UI** | Professional SPA, functional condition builder | Polished marketer UI with drag-and-drop |
| **Pricing (at 100M MAU)** | Engineering cost only | Estimated INR 7-15 crore/year |
| **Deployment** | Self-hosted, single-node | SaaS (multi-tenant cloud) |

## 5.3 What Pi Does Better Than Alternatives

1. **Schema-agnostic relationship inference** - No other platform auto-discovers FK relationships between uploaded tables using statistical signals. Segment, CleverTap, Braze all require pre-defined schemas.

2. **Semantic type detection** - Automatic classification of columns into 17 semantic types with confidence scores. This intelligence is absent from campaign platforms that expect structured input.

3. **AI-powered segment suggestion** - Natural language to executable DSL. CleverTap's AI is focused on send-time optimization and churn prediction, not segment condition generation.

4. **Zero vendor lock-in** - DuckDB + SQLite, no cloud dependencies, no per-MAU licensing. The segmentation engine can run on any infrastructure.

5. **Transparent SQL compilation** - Users can inspect the exact SQL generated for every segment. No black box.

## 5.4 What Pi Lacks vs Every Competitor

1. No real-time event ingestion (all competitors have this)
2. No campaign execution (all competitors except Segment/RudderStack have this)
3. No identity resolution (all CDPs have this)
4. No SDKs for data collection (all competitors provide these)
5. No dynamic/auto-updating segments (all competitors have this)
6. No scale testing beyond 65K rows (competitors handle billions)

---

# 6. Strategic Assessment: Build vs Buy

## 6.1 The Core Question

Should Paytm build this segmentation engine in-house (continuing the current trajectory) to sell to external enterprise clients, or should we buy/license an existing platform?

## 6.2 Why Buying Does Not Work for This Use Case

| Reason | Detail |
|--------|--------|
| **Cannot resell** | CleverTap, Braze, Segment licenses are non-transferable. You cannot white-label or resell their platform to your enterprise clients. |
| **Cannot embed** | These platforms are SaaS products, not embeddable components. You cannot integrate CleverTap's segmentation engine into your own campaign manager. |
| **Cost at scale** | At Paytm-like scale (100M+ MAU per client), each enterprise client would face INR 7-15 crore/year in licensing. This eliminates the cost advantage you are trying to offer. |
| **No differentiation** | Reselling an existing platform provides no competitive moat. Every competitor can buy the same license. |

## 6.3 Why Building Makes Sense

| Reason | Detail |
|--------|--------|
| **Product offering** | You are building a product to sell, not an internal tool. Building is the only path for a product offering. |
| **Cost advantage** | Enterprise clients currently pay INR 7-15 crore/year for CleverTap at scale. If you can offer comparable segmentation at 30-50% of that cost, there is a clear value proposition. |
| **Infrastructure leverage** | Paytm already has massive data infrastructure, payment transaction data, and merchant relationships. The segmentation engine can leverage existing data pipelines. |
| **Indian market gap** | Indian enterprises are underserved by Braze (too expensive) and find CleverTap/MoEngage limited or expensive at massive scale. A platform purpose-built for Indian enterprise scale has a market gap. |
| **Foundation exists** | The MVP demonstrates the core segmentation logic works. The DSL, compiler, inference engine, and entity registry are functional and tested. |

## 6.4 What Building Requires

The MVP covers approximately 15-20% of what is needed for a production enterprise platform. The remaining work:

| Component | Current State | What's Needed | Effort |
|-----------|-------------|--------------|--------|
| Segmentation engine | Functional (batch) | Real-time incremental updates | 4-6 weeks |
| Data ingestion | CSV only | Kafka consumer, webhook receiver, SDKs | 8-12 weeks |
| Identity resolution | None | Deterministic + probabilistic matching | 8-12 weeks |
| Segment activation | API query only | Webhook push, warehouse sync, ad platform connectors | 6-8 weeks |
| Scale | Single-node DuckDB | ClickHouse or StarRocks cluster | 4-8 weeks |
| Auth and RBAC | None | SSO, roles, workspace isolation | 4-6 weeks |
| Campaign execution | None | Channel integrations (email, push, SMS, WhatsApp) | 12-16 weeks |
| Journey orchestration | None | Visual workflow builder with triggers | 8-12 weeks |
| Marketer UI | Functional SPA | Polished drag-and-drop, no-code builder | 8-12 weeks |
| Monitoring and ops | None | Health checks, alerting, SLAs | 4-6 weeks |

**Total estimated effort to production-grade enterprise platform: 12-18 months with a dedicated team of 5-8 engineers.**

## 6.5 Hybrid Approach: Recommended Path

Rather than building everything from scratch or buying a monolithic platform, the recommended path is:

1. **Keep the Pi Segmentation Engine** as the core segmentation and entity resolution layer. It is the differentiating IP.

2. **Adopt open-source components** for commodity layers:
   - **RudderStack** (AGPL) or custom webhook receiver for event ingestion
   - **ClickHouse** for scalable analytics storage (replacing DuckDB at scale)
   - **Apache Unomi** concepts for real-time profile management

3. **Build the activation and campaign layers** as new services on top of the segmentation engine.

4. **Invest heavily in the marketer UI** - this is where enterprise buyers make their purchase decision. The segmentation engine is invisible to buyers; the UI is the product.

## 6.6 Recommendation

**Build, with discipline.**

The segmentation engine is the right foundation. The rule-based DSL, relationship inference, and entity registry are genuinely differentiated capabilities that no commercial platform offers as an embeddable component. The LLM-based segment suggestion creates a natural bridge from rule-based to goal-based segmentation.

However, the gap between MVP and enterprise-ready is significant. The critical path is: real-time ingestion, identity resolution, segment activation, and a polished marketer UI. These four capabilities gate everything else.

The cost advantage is compelling: enterprises paying INR 7-15 crore/year for CleverTap at 100M+ scale would consider a platform at INR 2-4 crore/year with comparable segmentation and campaign capabilities. This creates a viable market for 50-100 enterprise clients in India alone.

**The buy option does not solve the problem.** You cannot resell CleverTap to your clients. Building is the only path for a product offering. The question is not build-vs-buy but build-how-fast and build-with-what-resources.

---

# 7. Appendix

## 7.1 File Structure

```
Pi Commerce Segmentation/
  app/
    main.py              - FastAPI server, 20 endpoints, SPA serving
    config.py             - Pydantic settings (12 config options)
    models/
      segment_dsl.py      - Condition AST types (discriminated union)
    services/
      ingest.py           - CSV ingestion into DuckDB
      profiler.py         - Parallel column profiling (4 workers)
      relationship_inference.py - Statistical FK inference (4 workers)
      segment_compiler.py - DSL to SQL compilation
      segment_executor.py - SQL execution and materialization
      ai_orchestrator.py  - Claude API integration (optional)
    store/
      database.py         - SQLite + DuckDB connection management
    ui/                   - Streamlit UI (legacy, 5 pages)
  static/
    index.html            - React SPA (professional frontend)
  example_data/
    generate_ecommerce.py - 7-table e-commerce data generator
  evaluate_ecommerce.py   - 64-test end-to-end evaluation
```

## 7.2 Database Schema (10 tables)

datasets, column_profiles, join_proposals, entity_registry, entity_fields, entity_relationships, segments, segment_executions, audit_log, golden_queries

## 7.3 API Endpoints (20 total)

Health (2), Datasets (3), Relationships (2), Review (2), Entities (1), Segments (7), Golden Queries (3), Diagnostics (1)

## 7.4 Pricing Context

| Scale | CleverTap Annual | Braze Annual | Pi Target Price |
|-------|-----------------|--------------|-----------------|
| 100K MAU | INR 5-8 lakh | INR 45-60 lakh | INR 2-3 lakh |
| 1M MAU | INR 15-25 lakh | INR 1-1.8 crore | INR 5-10 lakh |
| 10M MAU | INR 50-80 lakh | INR 3.5-9 crore | INR 20-40 lakh |
| 100M MAU | INR 7-15 crore | INR 15-35 crore | INR 2-4 crore |
