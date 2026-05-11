# Pi Campaign Manager Platform
## Technology Assessment, Architecture Recommendations & Implementation Roadmap

**Version:** 1.0
**Date:** May 2025
**Classification:** Internal - Strategic
**Scope:** Unomi vs RudderStack assessment, target architecture for goal-based segmentation and campaign orchestration

---

# Part 1: Apache Unomi Assessment

## 1.1 What Unomi Is

Apache Unomi is an open-source **Customer Data Platform (CDP)** and real-time profile management engine. Built on Apache Karaf (OSGi container) with Elasticsearch as the persistence layer. It is the reference implementation of the OASIS Context Server specification.

**Core data model:** Profiles, Events, Sessions, Segments, Rules, Actions, Conditions, Scoring.

**Latest version:** 3.0.0 (November 2025), requires Java 17+, Elasticsearch 9.x or OpenSearch 3.x.

**License:** Apache 2.0 — fully permissive. Can embed, resell, modify without restriction.

## 1.2 Setup Requirements

| Component | Requirement |
|-----------|------------|
| Java | 17+ with `JAVA_HOME` set |
| Search engine | Elasticsearch 9.x or OpenSearch 3.x |
| Runtime | Apache Karaf 4.4.8 (bundled) |
| Hardware (dev) | Unomi: 2 CPU, 2-4 GB RAM. Elasticsearch: 4 CPU, 8+ GB RAM, SSD |

### Docker Compose (Quickest Start)

```yaml
version: '3.8'
services:
  elasticsearch:
    image: docker.elastic.co/elasticsearch/elasticsearch:9.1.3
    environment:
      - discovery.type=single-node
      - xpack.security.enabled=false
    ports:
      - 9200:9200

  unomi:
    image: apache/unomi:3.0.0
    environment:
      - UNOMI_ELASTICSEARCH_ADDRESSES=elasticsearch:9200
      - UNOMI_THIRDPARTY_PROVIDER1_IPADDRESSES=0.0.0.0/0,::1,127.0.0.1
    ports:
      - 8181:8181
      - 9443:9443
      - 8102:8102
    depends_on:
      - elasticsearch
```

Default credentials: `karaf` / `karaf`. Verify: `GET http://localhost:8181/cxs/cluster`.

### Day-1 Setup Tasks

1. Create scopes (namespace per client application)
2. Register event JSON schemas (Unomi 3.x rejects undeclared event properties)
3. Define login/merge rules for identity resolution
4. Define initial segment conditions

## 1.3 What Unomi Gives You (That Pi Doesn't Have)

| Capability | Detail |
|-----------|--------|
| Real-time event ingestion | `/context.json` and `/eventcollector` endpoints, immediate rule engine trigger |
| Identity resolution | `MergeProfileOnPropertyAction` + `ProfileAlias` merge anonymous → identified profiles |
| Dynamic segments | Auto-recalculate membership as profiles change |
| Profile store | Mutable Elasticsearch-backed profiles with properties, scores, consent |
| Rule engine | Every event evaluated against all rules, fires actions |
| Lead scoring | ScoringElements with conditions and numeric values per profile |
| GDPR consent | Built-in consent management with history, right-to-erasure |
| JS web tracker | `apache-unomi-tracker` NPM package |
| Multi-tenancy | Workspace isolation via scopes |

## 1.4 What Unomi Does NOT Give You

| Gap | Detail |
|-----|--------|
| No UI | No dashboard, no segment builder, no analytics — pure backend engine |
| No analytics or ML | Stores and segments, doesn't analyze |
| No campaign execution | No email, push, SMS, WhatsApp sending |
| No data export pipeline | No warehouse sync, S3 export, ad platform connectors |
| No CSV/batch ingestion | Event-only model |
| Only 3 pre-built connectors | Salesforce, Twitter, Mailchimp |
| Poor documentation | Sparse, steep learning curve (OSGi, Karaf, OASIS spec) |
| Small community | ~294 GitHub stars, core dev by Jahia |
| Sequential event processing | ~1,000 concurrent requests before errors |

## 1.5 Which Pi Capabilities Migrate to Unomi vs Stay

### Migrate to Unomi

| Capability | Current Pi | Migration Path |
|-----------|-----------|----------------|
| Event ingestion | CSV upload only | Unomi's `/eventcollector` + JS tracker |
| Profile storage | No unified profiles | Unomi mutable profiles in Elasticsearch |
| Identity resolution | None | Unomi's `MergeProfileOnPropertyAction` |
| Dynamic segments | Static snapshots | Unomi auto-recalculates on profile change |
| Consent/GDPR | None | Unomi built-in consent records |
| Multi-tenancy | Column-level workaround | Unomi scopes |

### Keep in Pi (Core IP)

| Capability | Why It Stays |
|-----------|-------------|
| FK relationship inference | No CDP does automatic statistical FK discovery |
| Semantic type detection | 17 types with regex + name heuristics |
| LLM segment suggestion | Natural language → DSL |
| Golden query templates | Reusable conditions for few-shot learning |
| Transparent SQL compilation | Users inspect exact generated queries |
| Column PII detection | Auto-classifies PII tiers |
| Rejection memory | Suppresses false-positive FK proposals |

## 1.6 New Work Required for Unomi Integration

| Component | Effort |
|-----------|--------|
| Pi ↔ Unomi condition translator | 3-4 weeks |
| Event schema registry | 1-2 weeks |
| Login/merge rules | 1 week |
| Batch → event bridge (CSV to Unomi events) | 2-3 weeks |
| UI updates for real-time data | 3-4 weeks |
| Auth layer (Unomi has basic, need SSO/RBAC for Pi) | 4-6 weeks |
| Segment activation/export | 6-8 weeks |
| Monitoring (Pi + Unomi + Elasticsearch) | 2-3 weeks |
| **Total** | **~6-8 weeks basic, ~16-20 weeks production** |

## 1.7 Key Risks

1. **Operational complexity** — FastAPI + DuckDB + SQLite + Karaf + Elasticsearch
2. **OSGi/Karaf learning curve** — Custom plugins require Java + OSGi expertise
3. **Small community** — Limited support for edge cases
4. **Two segmentation engines** — Pi SQL-based and Unomi condition-based coexist
5. **Elasticsearch sizing** — Expensive at 100M+ profiles

---

# Part 2: RudderStack Assessment

## 2.1 What RudderStack Is

RudderStack is a **warehouse-native event pipeline and data router** written in Go. It collects events from 14+ SDKs, routes to 150-180+ destinations, and uses your data warehouse as the system of record. It is NOT a profile store, segmentation engine, or CDP in the traditional sense — it is data plumbing.

**Architecture:** Control Plane (config UI, hosted by RudderStack) + Data Plane (Go event processor, can self-host).

**Latest version:** v1.74.1 (April 2026), Go ~91% of codebase.

**License:** Elastic License 2.0 — source-available, NOT open source. **Cannot offer as SaaS, cannot embed in product sold to third parties.**

## 2.2 Setup Requirements

| Component | Requirement |
|-----------|------------|
| Language | Go (server) |
| Database | PostgreSQL 15+ (jobs database) |
| Transformer | Node.js (rudder-transformer) |
| Hardware | c4.xlarge minimum (4 vCPU, 7.5 GB RAM) |
| Control Plane | Workspace token from RudderStack cloud (required, cannot be self-hosted) |

### Docker Start

```bash
# Download rudder-docker.yml, set WORKSPACE_TOKEN
docker compose -f rudder-docker.yml up
```

### Critical Gotcha

Even self-hosted deployments **require a workspace token from RudderStack's hosted control plane**. Control Plane Lite is deprecated. Cannot run fully air-gapped.

## 2.3 What RudderStack Gives You

| Capability | Detail |
|-----------|--------|
| Real-time event collection | 14+ SDKs (JS, iOS, Android, React Native, Flutter, Node, Python, Go, Java, Ruby, Rust, PHP) |
| Segment-compatible API | Drop-in replacement: `identify`/`track`/`page`/`screen`/`group`/`alias` |
| 150-180+ destinations | Analytics, marketing, CRM, ads, warehouses, Kafka, webhooks |
| Warehouse loading | Auto-schema into Snowflake, BigQuery, Redshift, Databricks, PostgreSQL |
| In-flight transformations | JavaScript/Python to clean, filter, enrich events |
| Webhook destination | Forward events to any HTTP endpoint |

## 2.4 What RudderStack Does NOT Give You

| Gap | Detail |
|-----|--------|
| No profile store | Events pass through; no mutable profile object |
| No segmentation engine | No rule engine, no condition evaluation, no segment membership |
| No identity resolution (self-hosted) | Profiles product is **paid cloud only** |
| No audiences (self-hosted) | Audience builder is **paid cloud only** |
| No Reverse ETL (self-hosted) | Warehouse → destination sync is **paid cloud only** |
| No rule engine | No event → action triggering |
| No GDPR consent management | No built-in consent records |
| No campaign execution | No email, push, SMS |
| No analytics or ML | Pure data routing |

## 2.5 License: Critical for Paytm's Use Case

| What You CAN Do | What You CANNOT Do |
|-----------------|-------------------|
| Self-host for internal use | Offer as managed/hosted service to third parties |
| Modify source code | Embed in a product you sell as SaaS |
| Run in production | Build a competing product on top of it |

**This directly blocks Paytm's plan to sell to external enterprise clients.** You cannot embed RudderStack in a multi-tenant product under ELv2.

## 2.6 Open Source vs Paid Feature Split

| Feature | Self-Hosted (Free) | Paid Cloud |
|---------|-------------------|------------|
| Event Stream | Yes | Yes |
| Warehouse destinations | Yes | Yes |
| Identity stitching (Profiles) | **No** | Pro+ |
| Reverse ETL | **No** | Pro+ |
| Audiences / Cohorts | **No** | Yes |
| Data Governance | **No** | Yes |
| SSO/SAML | **No** | Enterprise |

Self-hosted is **an event router only**. All CDP features require paid plans.

## 2.7 Which Pi Capabilities Migrate vs Stay

### Migrate to RudderStack

| Capability | Migration Path |
|-----------|----------------|
| Event ingestion | RudderStack SDKs for real-time collection |
| Destination routing | Route to 150+ destinations |
| Warehouse loading | Auto-load into Snowflake/BigQuery/Redshift |

### Keep in Pi (Everything Else)

RudderStack replaces almost nothing in Pi's core:
- FK inference, semantic detection, LLM suggestion, golden queries, entity registry, segment DSL, compiler, executor, materialization, PII detection, rejection memory — all stay in Pi.
- Identity resolution: must build yourself (self-hosted has none).
- Profile store: must build yourself.
- Segmentation: RudderStack has none.

## 2.8 Key Risks

1. **License blocks your use case** — ELv2 prohibits embedding in a product sold to third parties
2. **Self-hosted is gutted** — Only event routing without identity, audiences, or reverse ETL
3. **Control plane dependency** — Cannot run fully air-gapped
4. **No profile store** — Must build or adopt separately
5. **Warehouse cost at scale** — Snowflake/BigQuery query costs at 100M+ MAU

---

# Part 3: Head-to-Head Comparison

| Dimension | Apache Unomi | RudderStack | Winner for Pi |
|-----------|-------------|-------------|---------------|
| **Core role** | Profile + segment engine | Event router | Different roles |
| **Profile store** | Yes (Elasticsearch) | No | **Unomi** |
| **Identity resolution** | Built-in (free) | Paid only | **Unomi** |
| **Dynamic segments** | Built-in (free) | Paid only | **Unomi** |
| **Rule engine** | Yes (event → action) | No | **Unomi** |
| **GDPR consent** | Built-in | No | **Unomi** |
| **Event SDKs** | JS tracker only | 14+ SDKs | **RudderStack** |
| **Destination routing** | 3 integrations | 150-180+ | **RudderStack** |
| **Warehouse loading** | None | Native, auto-schema | **RudderStack** |
| **Transformations** | Groovy actions | JS/Python in-flight | **RudderStack** |
| **License** | Apache 2.0 (can embed/resell) | ELv2 (cannot resell as SaaS) | **Unomi** |
| **Can embed in product** | Yes | No | **Unomi** |
| **Self-hosted completeness** | Full feature set | Event routing only | **Unomi** |
| **Community** | 294 stars, very small | 4.4k stars, small | **RudderStack** |
| **Documentation** | Poor | Better but gaps | **RudderStack** |
| **Learning curve** | Steep (OSGi, Karaf) | Moderate (REST/SDK) | **RudderStack** |
| **Ops complexity** | Java/Karaf + Elasticsearch | Go + PostgreSQL + Node | Similar |

---

# Part 4: Overall Architecture Recommendation

## 4.1 Strategic Decision

**Use Apache Unomi as the core CDP layer. Do NOT adopt RudderStack for the product offering.**

Rationale:
- Unomi's Apache 2.0 license allows embedding in a product sold to enterprise clients. RudderStack's ELv2 does not.
- Unomi provides profiles, identity resolution, dynamic segments, rules, and consent out of the box. RudderStack self-hosted provides only event routing.
- RudderStack's key advantage (SDKs and destination routing) can be replicated with a custom lightweight event receiver + webhook push, or clients can run RudderStack independently alongside your platform.

## 4.2 Target Architecture

The platform is built as four layers, each with clear ownership:

```
┌─────────────────────────────────────────────────────────────────┐
│                     CLIENT APPLICATIONS                         │
│  Web (JS SDK)  │  iOS  │  Android  │  Server (Node/Python)     │
└──────┬──────────────────────────────────────────────────────────┘
       │ Events (identify / track / page / custom)
       ▼
┌─────────────────────────────────────────────────────────────────┐
│               LAYER 1: EVENT INGESTION                          │
│                                                                 │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────────────┐    │
│  │ Unomi Context│  │ Unomi Event  │  │ Pi Batch Loader    │    │
│  │ Servlet      │  │ Collector    │  │ (CSV → Unomi       │    │
│  │ /context.json│  │ /eventcollect│  │  event bridge)     │    │
│  └──────┬───────┘  └──────┬───────┘  └──────┬─────────────┘    │
│         └──────────────────┴─────────────────┘                  │
│                            │                                    │
└────────────────────────────┼────────────────────────────────────┘
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│               LAYER 2: PROFILE & IDENTITY                       │
│                    (Apache Unomi 3.0)                            │
│                                                                 │
│  ┌────────────┐  ┌────────────┐  ┌────────────┐  ┌──────────┐ │
│  │ Profile    │  │ Identity   │  │ Rule       │  │ Consent  │ │
│  │ Store      │  │ Resolution │  │ Engine     │  │ Manager  │ │
│  │ (ES 9.x)  │  │ (Merge on  │  │ (event →   │  │ (GDPR)   │ │
│  │            │  │  email/    │  │  action    │  │          │ │
│  │            │  │  phone/    │  │  triggers) │  │          │ │
│  │            │  │  device)   │  │            │  │          │ │
│  └────────────┘  └────────────┘  └────────────┘  └──────────┘ │
│  ┌────────────┐  ┌────────────┐                                │
│  │ Dynamic    │  │ Lead       │                                │
│  │ Segments   │  │ Scoring    │                                │
│  │ (auto-     │  │            │                                │
│  │  update)   │  │            │                                │
│  └────────────┘  └────────────┘                                │
└────────────────────────────┬────────────────────────────────────┘
                             │ Profile data, segment membership
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│               LAYER 3: INTELLIGENCE                             │
│                    (Pi Segmentation Engine)                      │
│                                                                 │
│  ┌────────────┐  ┌────────────┐  ┌────────────┐  ┌──────────┐ │
│  │ Column     │  │ FK         │  │ Entity     │  │ Rejection│ │
│  │ Profiler   │  │ Inference  │  │ Registry   │  │ Memory   │ │
│  │ (17 types, │  │ (statistical│ │ (logical   │  │          │ │
│  │  PII, PK)  │  │  + name)   │  │  entities) │  │          │ │
│  └────────────┘  └────────────┘  └────────────┘  └──────────┘ │
│  ┌────────────┐  ┌────────────┐  ┌────────────┐  ┌──────────┐ │
│  │ Segment    │  │ Segment    │  │ LLM        │  │ Golden   │ │
│  │ DSL &      │  │ Executor   │  │ Orchestrat │  │ Query    │ │
│  │ Compiler   │  │ (preview,  │  │ (suggest,  │  │ Templates│ │
│  │ (7 types,  │  │  material, │  │  classify, │  │          │ │
│  │  12 ops)   │  │  members)  │  │  validate) │  │          │ │
│  └────────────┘  └────────────┘  └────────────┘  └──────────┘ │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │ NEW: Goal-Based Segmentation Engine                        │ │
│  │ (LLM goal → strategy → multi-segment plan → optimization) │ │
│  └────────────────────────────────────────────────────────────┘ │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │ NEW: Campaign Recommender                                  │ │
│  │ (segment + goal → channel/timing/content recommendations)  │ │
│  └────────────────────────────────────────────────────────────┘ │
│                                                                 │
│  Analytics Store: DuckDB (dev) → ClickHouse (production)        │
└────────────────────────────┬────────────────────────────────────┘
                             │ Segment definitions, audience lists
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│               LAYER 4: ACTIVATION                               │
│                    (Built In-House)                              │
│                                                                 │
│  ┌────────────┐  ┌────────────┐  ┌────────────┐  ┌──────────┐ │
│  │ Campaign   │  │ Journey    │  │ Channel    │  │ A/B Test │ │
│  │ Orchestrat │  │ Builder    │  │ Connectors │  │ Engine   │ │
│  │ (schedule, │  │ (multi-    │  │ (email,    │  │ (split,  │ │
│  │  trigger,  │  │  step,     │  │  push,     │  │  measure,│ │
│  │  throttle) │  │  delays,   │  │  SMS,      │  │  signif) │ │
│  │            │  │  branches) │  │  WhatsApp, │  │          │ │
│  │            │  │            │  │  in-app)   │  │          │ │
│  └────────────┘  └────────────┘  └────────────┘  └──────────┘ │
│  ┌────────────┐  ┌────────────┐                                │
│  │ Segment    │  │ Feedback   │                                │
│  │ Export     │  │ Loop       │                                │
│  │ (webhook,  │  │ (delivery, │                                │
│  │  CSV, API, │  │  open,     │                                │
│  │  warehouse)│  │  click →   │                                │
│  │            │  │  re-score) │                                │
│  └────────────┘  └────────────┘                                │
└─────────────────────────────────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│               CROSS-CUTTING: PLATFORM SERVICES                  │
│                                                                 │
│  Auth/RBAC (SSO, JWT, roles) │ Multi-Tenant Isolation           │
│  Audit Trail │ Rate Limiting │ API Gateway                      │
│  Monitoring (Grafana/Prometheus) │ Error Tracking (Sentry)      │
│  Marketer UI (React SPA) │ API Documentation                   │
└─────────────────────────────────────────────────────────────────┘
```

## 4.3 Technology Stack

| Layer | Technology | Rationale |
|-------|-----------|-----------|
| Event Ingestion | Apache Unomi 3.0 | Real-time, identity resolution, Apache 2.0 license |
| Profile Store | Elasticsearch 9.x (via Unomi) | Scales to 100M+ profiles, full-text search |
| Intelligence | Pi Engine (Python/FastAPI) | Core IP — inference, DSL, LLM, golden queries |
| Analytics Store | DuckDB (dev) → ClickHouse (prod) | Columnar analytics at scale |
| Metadata Store | SQLite (dev) → PostgreSQL (prod) | Relational metadata, ACID |
| Campaign Orchestrator | Python (Celery + Redis) or Go | Async job scheduling, state machines |
| Journey Engine | Python/Go state machine | Multi-step flows with delays and branches |
| Channel Connectors | Python async (aiohttp) | Email (SES/Mailgun), Push (FCM/APNs), SMS (MSG91/Twilio), WhatsApp (Business API) |
| Message Queue | Redis Streams or Kafka | Event-driven activation, campaign triggers |
| Frontend | React 18 + Tailwind CSS | Extend existing SPA |
| Auth | Keycloak or custom JWT + OAuth2 | SSO, RBAC, workspace isolation |
| Monitoring | Prometheus + Grafana | Metrics, alerting, SLAs |
| LLM | Claude API (Anthropic) | Segment suggestion, goal decomposition, campaign recommendations |

## 4.4 Data Flow

```
1. Client app sends event (page_view, purchase, cart_add)
        ↓
2. Unomi receives event, validates against JSON schema
        ↓
3. Unomi rule engine evaluates event:
   - Merge profiles if identity match (email/phone/device_id)
   - Update profile properties (last_seen, purchase_count, etc.)
   - Recalculate segment membership
   - Update lead scores
   - Fire actions (webhook to Pi for batch analytics)
        ↓
4. Pi receives enriched profile/event data:
   - Loads into analytics store (ClickHouse/DuckDB)
   - Runs batch profiling and inference on new data
   - Updates entity registry with new relationships
        ↓
5. Marketer defines segment in Pi UI:
   - Uses visual condition builder (or natural language via LLM)
   - Pi compiles DSL → SQL, previews count
   - Pi also translates to Unomi segment condition for real-time membership
        ↓
6. Campaign activation:
   - Campaign orchestrator queries segment members
   - Applies channel routing, throttling, frequency capping
   - Sends via channel connectors (email, push, SMS, WhatsApp)
        ↓
7. Feedback loop:
   - Delivery, open, click events flow back through Unomi
   - Profile scores and segments update
   - Campaign recommender learns from outcomes
```

---

# Part 5: Goal-Based Segmentation — What Needs to Be Built

## 5.1 Current State (MVP)

The MVP has a basic goal-based suggestion:
- User provides natural language goal ("find customers who spent > $5000")
- LLM generates a single segment condition
- System previews count and sample IDs

This is **rule-based with LLM assistance** — the LLM translates language to rules. True goal-based segmentation is fundamentally different.

## 5.2 What Goal-Based Segmentation Means

Goal-based segmentation inverts the model:

| Rule-Based (Current) | Goal-Based (Target) |
|----------------------|---------------------|
| Marketer defines WHO to target | Marketer defines WHAT outcome they want |
| "Customers with spend > 5000 AND 3+ orders" | "Increase Q2 revenue by 15%" |
| Static audience → campaign | System discovers optimal audiences |
| One segment per campaign | Multiple segments with different strategies |
| Manual iteration | Continuous optimization |

## 5.3 Goal-Based Segmentation Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    GOAL INPUT                                │
│  "Increase monthly active users by 20%"                     │
│  "Reduce churn rate from 8% to 5%"                          │
│  "Drive 50,000 first purchases this quarter"                │
└──────────────────────┬──────────────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────────────┐
│              GOAL DECOMPOSITION ENGINE (LLM)                 │
│                                                              │
│  1. Parse goal into measurable KPI                           │
│     - Metric: monthly_active_users                           │
│     - Current: 1,000,000                                     │
│     - Target: 1,200,000                                      │
│     - Delta: +200,000                                        │
│                                                              │
│  2. Identify contributing segments                           │
│     - Dormant users who were active 30-90 days ago           │
│     - Users who signed up but never transacted               │
│     - Users active on web but not mobile                     │
│     - Churned users from last quarter                        │
│                                                              │
│  3. Estimate segment potential                               │
│     - Dormant (30-90d): 180,000 users, 35% reactivation est │
│     - Signup-no-txn: 95,000 users, 20% conversion est       │
│     - Web-only: 220,000 users, 15% mobile adoption est      │
│     - Churned (last Q): 80,000 users, 10% win-back est      │
│                                                              │
│  4. Generate Pi DSL conditions for each segment              │
└──────────────────────┬──────────────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────────────┐
│              STRATEGY GENERATOR (LLM + Rules)                │
│                                                              │
│  For each segment, recommend:                                │
│  - Channel mix (email vs push vs SMS vs WhatsApp)            │
│  - Timing (send-time, frequency, cadence)                    │
│  - Content strategy (offer type, messaging angle)            │
│  - Budget allocation (proportional to potential)             │
│                                                              │
│  Uses:                                                       │
│  - Golden query library (proven conditions)                  │
│  - Historical campaign outcomes (feedback loop)              │
│  - Entity relationships (cross-entity signals)               │
│  - Profile scoring (Unomi lead scores)                       │
└──────────────────────┬──────────────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────────────┐
│              CAMPAIGN PLAN OUTPUT                            │
│                                                              │
│  Campaign 1: "Reactivate Dormant Users"                      │
│    Segment: Dormant 30-90d (180,000 users)                   │
│    Channel: Push notification → Email follow-up              │
│    Timing: Day 1 push, Day 3 email if no open                │
│    Content: "We miss you" + personalized offer               │
│    Budget: 40% of total                                      │
│                                                              │
│  Campaign 2: "Convert Signups"                               │
│    Segment: Signup-no-txn (95,000 users)                     │
│    Channel: Email drip (3-part series)                        │
│    Timing: Days 1, 4, 7 after signup                         │
│    Content: Product education + first-purchase incentive     │
│    Budget: 25% of total                                      │
│                                                              │
│  ... (more campaigns)                                        │
│                                                              │
│  Marketer reviews, adjusts, approves → Activate              │
└─────────────────────────────────────────────────────────────┘
```

## 5.4 Components to Build

### 5.4.1 Goal Parser

**Purpose:** Convert natural language business goal into structured KPI target.

**Input:** "Increase monthly active users by 20%"

**Output:**
```json
{
  "metric": "monthly_active_users",
  "metric_definition": {
    "entity": "Customer",
    "condition": {
      "type": "aggregate",
      "entity": "Event",
      "function": "count",
      "time_window": {"last_n_days": 30},
      "operator": "gte",
      "value": 1
    }
  },
  "current_value": 1000000,
  "target_value": 1200000,
  "delta": 200000,
  "timeframe": "quarter"
}
```

**Implementation:** LLM with entity context + historical metric values. Pi's existing entity registry and segment compiler provide the schema context. The LLM generates the metric definition as a Pi DSL condition, which is compiled and executed to get the current value.

**Location:** New service `app/services/goal_engine.py`

### 5.4.2 Segment Discovery Engine

**Purpose:** Given a KPI gap (delta), discover candidate segments that could contribute to closing it.

**Approach:**
1. **Heuristic candidates** — Use entity relationships and field semantics to generate candidate segment conditions:
   - Recency-based: "users active N-M days ago"
   - Lifecycle-based: "signed up but never [event]"
   - Behavioral: "high [metric] but low [metric]"
   - Cross-entity: "purchased [product category] but not [product category]"

2. **LLM-generated candidates** — Provide entity schema, golden queries, and goal context to LLM. Ask for 5-10 candidate segments with rationale.

3. **Overlap deduplication** — Compute pairwise segment overlap (intersection counts). Remove segments with >80% overlap. Rank by potential impact.

4. **Potential estimation** — For each candidate segment, estimate contribution:
   - Segment size (member count from preview)
   - Historical conversion rate for similar segments (from golden query outcomes)
   - Channel reachability (what contact info exists for these profiles)

**Location:** New service `app/services/segment_discovery.py`

### 5.4.3 Strategy Recommender

**Purpose:** For each candidate segment, recommend campaign strategy.

**Input:** Segment definition + goal + entity context + historical outcomes

**Output:**
```json
{
  "segment_id": "...",
  "recommended_channels": ["push", "email"],
  "timing": {
    "send_time": "10:00 AM local",
    "frequency": "2x per week",
    "duration_days": 14
  },
  "content_strategy": "personalized_offer",
  "estimated_impact": {
    "reach": 180000,
    "expected_conversion": 0.35,
    "expected_contribution": 63000
  },
  "confidence": 0.72,
  "reasoning": "..."
}
```

**Implementation:** LLM with few-shot examples from historical campaigns (stored as golden campaigns, analogous to golden queries). Falls back to rule-based heuristics when LLM is disabled.

**Location:** New service `app/services/campaign_recommender.py`

### 5.4.4 Feedback Loop

**Purpose:** Learn from campaign outcomes to improve future recommendations.

**Components:**
1. **Outcome tracker** — Record campaign send → delivery → open → click → conversion events per segment
2. **Effectiveness scorer** — Compute conversion rate, cost-per-conversion, incremental lift per segment
3. **Golden campaign store** — Promote successful campaign strategies (segment + channel + timing + content) to reusable templates (analogous to golden queries)
4. **LLM context enrichment** — Include top golden campaigns in strategy recommendation prompts

**Location:** New service `app/services/feedback_loop.py`, new SQLite table `campaign_outcomes`

---

# Part 6: Campaign Orchestrator — What Needs to Be Built

## 6.1 Campaign Orchestrator

**Purpose:** Execute campaigns: schedule sends, manage state, throttle, retry.

### Core Components

```
┌──────────────────────────────────────────────────┐
│              Campaign Orchestrator                │
│                                                  │
│  ┌──────────────┐  ┌──────────────────────────┐  │
│  │ Scheduler    │  │ State Machine            │  │
│  │ (cron,       │  │                          │  │
│  │  trigger,    │  │  DRAFT → SCHEDULED →     │  │
│  │  recurring)  │  │  RUNNING → COMPLETED     │  │
│  │              │  │     ↓         ↓          │  │
│  │              │  │  PAUSED    FAILED         │  │
│  └──────────────┘  └──────────────────────────┘  │
│                                                  │
│  ┌──────────────┐  ┌──────────────────────────┐  │
│  │ Throttler    │  │ Frequency Capper         │  │
│  │ (rate limit, │  │ (max 3 msgs/user/week,   │  │
│  │  batch size, │  │  channel cooldowns,      │  │
│  │  concurrency)│  │  global quiet hours)     │  │
│  └──────────────┘  └──────────────────────────┘  │
│                                                  │
│  ┌──────────────┐  ┌──────────────────────────┐  │
│  │ Retry Engine │  │ Dead Letter Queue        │  │
│  │ (exp backoff,│  │ (failed sends,           │  │
│  │  max retries)│  │  investigation)          │  │
│  └──────────────┘  └──────────────────────────┘  │
└──────────────────────────────────────────────────┘
```

**Technology:** Celery + Redis (Python) or custom Go service with Redis Streams.

**Database tables:**
```sql
campaigns (campaign_id, name, segment_id, channel, status, schedule, throttle_config, created_at)
campaign_sends (send_id, campaign_id, profile_id, channel, status, sent_at, delivered_at, opened_at, clicked_at)
campaign_templates (template_id, channel, subject, body, variables)
frequency_caps (profile_id, channel, last_sent_at, count_this_week)
```

## 6.2 Journey Builder

**Purpose:** Multi-step, branching campaign flows triggered by segment entry/exit or events.

### Journey DSL

```json
{
  "journey_id": "onboarding_flow",
  "trigger": {
    "type": "segment_entry",
    "segment_id": "new_signups"
  },
  "steps": [
    {
      "id": "welcome_email",
      "type": "send",
      "channel": "email",
      "template_id": "welcome_v2",
      "delay": "0h"
    },
    {
      "id": "check_activation",
      "type": "condition",
      "wait": "72h",
      "condition": {
        "type": "event",
        "event_name": "first_purchase",
        "performed": true
      },
      "if_true": "thank_you_push",
      "if_false": "nudge_email"
    },
    {
      "id": "thank_you_push",
      "type": "send",
      "channel": "push",
      "template_id": "thank_you"
    },
    {
      "id": "nudge_email",
      "type": "send",
      "channel": "email",
      "template_id": "activation_nudge",
      "next": "check_activation_2"
    }
  ]
}
```

### Journey Engine

```
                    ┌──────────┐
    Trigger ──────► │  Step 1  │
    (segment        │  Send    │
     entry)         │  Email   │
                    └────┬─────┘
                         │ wait 72h
                    ┌────▼─────┐
                    │  Step 2  │
                    │ Condition│──── True ──► Step 3 (Thank You)
                    │ (purch?) │
                    └────┬─────┘
                         │ False
                    ┌────▼─────┐
                    │  Step 4  │
                    │  Nudge   │
                    │  Email   │
                    └──────────┘
```

**Technology:** State machine per profile-journey pair, persisted in Redis or PostgreSQL. Celery beat for delay scheduling.

**Database tables:**
```sql
journeys (journey_id, name, trigger_config, steps_json, status, created_at)
journey_enrollments (enrollment_id, journey_id, profile_id, current_step_id, status, enrolled_at, completed_at)
```

## 6.3 Channel Connectors

| Channel | Provider Options | Integration Pattern |
|---------|-----------------|---------------------|
| Email | Amazon SES, Mailgun, SendGrid, custom SMTP | REST API, batch send, template rendering |
| Push (Android) | Firebase Cloud Messaging (FCM) | REST API, device token management |
| Push (iOS) | Apple Push Notification Service (APNs) | HTTP/2 API, certificate management |
| SMS | MSG91, Twilio, Kaleyra | REST API, DLT template compliance (India) |
| WhatsApp | WhatsApp Business API (via BSP) | REST API, template approval, session messaging |
| In-App | Custom WebSocket / SSE | Real-time message delivery to active sessions |

**Connector interface:**
```python
class ChannelConnector(ABC):
    @abstractmethod
    async def send(self, profile_id: str, template: dict, context: dict) -> SendResult: ...

    @abstractmethod
    async def send_batch(self, recipients: list[dict], template: dict) -> list[SendResult]: ...

    @abstractmethod
    async def check_delivery(self, send_id: str) -> DeliveryStatus: ...
```

## 6.4 A/B Test Engine

**Purpose:** Split segments, assign variants, measure statistical significance.

```python
# Experiment definition
{
  "experiment_id": "welcome_email_subject",
  "segment_id": "new_signups",
  "variants": [
    {"id": "control", "weight": 0.5, "template_id": "welcome_a"},
    {"id": "treatment", "weight": 0.5, "template_id": "welcome_b"}
  ],
  "metric": "open_rate",
  "min_sample_size": 1000,
  "confidence_level": 0.95
}
```

**Statistical engine:** Chi-squared test for proportions, Bayesian updating for early stopping.

---

# Part 7: What Needs to Be Done — Complete Implementation Roadmap

## Phase 1: Foundation (Weeks 1-8)

### P1.1: Unomi Integration

| Task | Detail | Effort |
|------|--------|--------|
| Deploy Unomi 3.0 + Elasticsearch 9.x | Docker Compose for dev, Kubernetes for staging/prod | 1 week |
| Define e-commerce event schemas | purchase, cart_add, cart_remove, page_view, search, signup, login | 1 week |
| Configure identity resolution rules | Merge on email, phone, device_id. Define merge priority. | 1 week |
| Build Pi ↔ Unomi translator | Convert Pi DSL conditions ↔ Unomi condition JSON | 3-4 weeks |
| Build batch-to-event bridge | Load existing CSV data into Unomi as historical events | 2 weeks |

**Deliverable:** Unomi running, accepting real-time events, merging profiles, syncing with Pi.

### P1.2: Analytics Store Migration

| Task | Detail | Effort |
|------|--------|--------|
| ClickHouse deployment | Single-node dev, replicated cluster for prod | 1 week |
| Migrate Pi compiler from DuckDB SQL to ClickHouse SQL | Adjust SQL dialect (CTAS, type casting, date functions) | 2-3 weeks |
| Event sink from Unomi → ClickHouse | Unomi action that pushes events to ClickHouse (via Kafka or direct HTTP) | 2 weeks |
| Update Pi executor for ClickHouse | Connection pool, async queries, materialized views | 1-2 weeks |

**Deliverable:** Pi's segment compiler generates ClickHouse-compatible SQL. Events flow from Unomi → ClickHouse.

### P1.3: Auth & Multi-Tenancy

| Task | Detail | Effort |
|------|--------|--------|
| Deploy Keycloak (or build JWT + OAuth2) | SSO, workspace isolation, role definitions | 2-3 weeks |
| Define RBAC roles | Admin, Marketer, Analyst, Viewer | 1 week |
| Add auth middleware to Pi API | JWT validation, tenant extraction, permission checks | 1-2 weeks |
| Workspace isolation | Tenant-scoped queries, data partitioning | 1-2 weeks |

**Deliverable:** Multi-tenant platform with SSO and role-based access.

---

## Phase 2: Goal-Based Segmentation (Weeks 9-16)

### P2.1: Goal Engine

| Task | Detail | Effort |
|------|--------|--------|
| Goal Parser service | LLM parses business goal → structured KPI + metric definition | 2-3 weeks |
| Metric computation | Compile metric definition as Pi DSL, execute to get current value | 1 week |
| Historical metric tracking | Store metric snapshots over time for trend analysis | 1 week |

### P2.2: Segment Discovery

| Task | Detail | Effort |
|------|--------|--------|
| Heuristic candidate generator | Template-based segment suggestions (recency, lifecycle, behavioral) | 2-3 weeks |
| LLM candidate generator | Entity-aware prompt → 5-10 candidate segments with rationale | 1-2 weeks |
| Overlap analysis | Pairwise intersection counts, deduplication | 1-2 weeks |
| Potential estimation | Size × reachability × historical conversion rate | 1-2 weeks |

### P2.3: Strategy Recommender

| Task | Detail | Effort |
|------|--------|--------|
| Channel recommendation engine | Segment attributes → optimal channel mix | 2-3 weeks |
| Timing optimizer | Historical send-time analysis → per-segment optimal timing | 1-2 weeks |
| Golden campaign store | Schema, CRUD, few-shot integration with LLM | 1 week |

**Deliverable:** Marketer inputs business goal → system proposes multi-segment campaign plan.

---

## Phase 3: Campaign Orchestrator (Weeks 17-28)

### P3.1: Core Orchestrator

| Task | Detail | Effort |
|------|--------|--------|
| Campaign state machine | Draft → Scheduled → Running → Completed, with Pause/Resume | 2-3 weeks |
| Scheduler (Celery + Redis) | Cron, one-time, trigger-based scheduling | 2 weeks |
| Throttler + frequency capper | Rate limiting, per-user caps, global quiet hours | 2 weeks |
| Segment export engine | Query segment members, paginate, stream to channel connectors | 2 weeks |

### P3.2: Channel Connectors

| Task | Detail | Effort |
|------|--------|--------|
| Email connector (SES/Mailgun) | Template rendering, batch send, delivery tracking | 2-3 weeks |
| Push connector (FCM + APNs) | Device token management, payload construction | 2-3 weeks |
| SMS connector (MSG91/Twilio) | DLT compliance (India), template management | 1-2 weeks |
| WhatsApp connector (Business API) | Template approval flow, session vs template messaging | 2-3 weeks |
| Webhook connector (generic) | Forward to any HTTP endpoint | 1 week |

### P3.3: Journey Builder

| Task | Detail | Effort |
|------|--------|--------|
| Journey DSL and state machine | Step types: send, wait, condition, split | 3-4 weeks |
| Journey engine (per-profile state) | Enrollment, step progression, timeout handling | 2-3 weeks |
| Journey UI (visual builder) | Drag-and-drop flow editor in React | 3-4 weeks |

**Deliverable:** Full campaign execution — schedule, send, track across email/push/SMS/WhatsApp. Journey flows with branching and delays.

---

## Phase 4: Feedback & Optimization (Weeks 29-36)

### P4.1: Campaign Analytics

| Task | Detail | Effort |
|------|--------|--------|
| Delivery tracking pipeline | Webhook receivers for delivery/open/click from channel providers | 2-3 weeks |
| Campaign dashboard | Send count, delivery rate, open rate, click rate, conversion rate per campaign | 2-3 weeks |
| Attribution model | Last-touch and multi-touch attribution for conversions | 2-3 weeks |

### P4.2: Feedback Loop

| Task | Detail | Effort |
|------|--------|--------|
| Outcome storage | Campaign → segment → outcome metrics in ClickHouse | 1-2 weeks |
| Effectiveness scoring | Incremental lift calculation (treatment vs control) | 2 weeks |
| Golden campaign promotion | Promote winning strategies to templates | 1 week |
| LLM learning | Include golden campaigns in recommendation prompts | 1 week |

### P4.3: A/B Testing

| Task | Detail | Effort |
|------|--------|--------|
| Experiment framework | Define variants, assign users, track metrics | 2-3 weeks |
| Statistical engine | Chi-squared, Bayesian stopping, confidence intervals | 1-2 weeks |
| Auto-winner selection | Automatic promotion of winning variant | 1 week |

**Deliverable:** Closed-loop system — campaigns run, outcomes measured, future recommendations improve.

---

## Phase 5: Scale & Polish (Weeks 37-48)

### P5.1: Scale

| Task | Detail | Effort |
|------|--------|--------|
| ClickHouse cluster (replicated) | 3-node minimum, sharded by tenant | 2-3 weeks |
| Elasticsearch cluster for Unomi | 3-node minimum, dedicated data/master nodes | 2 weeks |
| Kafka for event pipeline | Replace direct HTTP with Kafka for durability at scale | 3-4 weeks |
| Load testing at 100M profiles | End-to-end: ingest → segment → campaign → deliver | 2-3 weeks |

### P5.2: Marketer UI

| Task | Detail | Effort |
|------|--------|--------|
| Visual segment builder (drag-and-drop) | Replace form-based builder with drag-drop | 4-6 weeks |
| Campaign creation wizard | Step-by-step: goal → segments → channels → schedule → review | 3-4 weeks |
| Journey visual editor | Node-based flow editor with drag-drop | 4-6 weeks |
| Dashboard and reporting | Real-time campaign metrics, segment trends, goal tracking | 3-4 weeks |

### P5.3: Enterprise Features

| Task | Detail | Effort |
|------|--------|--------|
| Segment versioning + rollback | Condition history, diff, restore | 2 weeks |
| Data quality monitoring | Freshness alerts, anomaly detection, schema drift | 2-3 weeks |
| RFM analysis | Built-in Recency/Frequency/Monetary scoring | 2 weeks |
| Cohort analysis | Acquisition cohort tracking and visualization | 2 weeks |
| GDPR tooling | Right-to-erasure automation, consent preference center | 2-3 weeks |
| Audit trail | Full activity logging (who did what when) | 1-2 weeks |

**Deliverable:** Production-ready enterprise platform at 100M+ scale with polished marketer UI.

---

# Part 8: Summary

## What Exists Today (MVP)

| Component | Status |
|-----------|--------|
| CSV ingestion + auto-profiling | Done (17 semantic types, PII, PK detection) |
| FK relationship inference | Done (statistical + name-based, rejection memory) |
| Entity registry | Done (auto-registration with fields and relationships) |
| Segment DSL (7 types, 12 operators) | Done (nested AND/OR/NOT, cross-entity joins) |
| Segment compiler (DSL → SQL) | Done (CTE generation, transparent SQL) |
| Segment executor (preview, materialize, members) | Done |
| LLM segment suggestion | Done (natural language → DSL with few-shot) |
| Golden query templates | Done (promote, reuse, few-shot learning) |
| Professional React SPA (8 pages) | Done |
| 64 end-to-end tests passing | Done |

## What Needs to Be Built

| Component | Phase | Priority |
|-----------|-------|----------|
| Unomi integration (profiles, identity, events) | 1 | P0 |
| ClickHouse migration (analytics at scale) | 1 | P0 |
| Auth + RBAC + multi-tenancy | 1 | P0 |
| Goal parser (business goal → KPI) | 2 | P0 |
| Segment discovery engine | 2 | P0 |
| Strategy recommender | 2 | P1 |
| Campaign orchestrator (scheduler, throttler) | 3 | P0 |
| Channel connectors (email, push, SMS, WhatsApp) | 3 | P0 |
| Journey builder (multi-step flows) | 3 | P1 |
| Feedback loop (outcomes → learning) | 4 | P1 |
| A/B test engine | 4 | P1 |
| Campaign analytics dashboard | 4 | P1 |
| Scale to 100M+ profiles | 5 | P0 |
| Drag-and-drop UI | 5 | P1 |
| Enterprise features (GDPR, RFM, cohorts, versioning) | 5 | P2 |

## Team and Timeline

| Phase | Duration | Team |
|-------|----------|------|
| Phase 1: Foundation | 8 weeks | 3-4 engineers |
| Phase 2: Goal-Based Segmentation | 8 weeks | 2-3 engineers |
| Phase 3: Campaign Orchestrator | 12 weeks | 4-5 engineers |
| Phase 4: Feedback & Optimization | 8 weeks | 2-3 engineers |
| Phase 5: Scale & Polish | 12 weeks | 5-8 engineers |
| **Total** | **~48 weeks (12 months)** | **5-8 engineers** |

## Architecture Decisions Summary

| Decision | Choice | Rationale |
|----------|--------|-----------|
| CDP layer | Apache Unomi (not RudderStack) | Apache 2.0 license, can embed in product; full CDP features in self-hosted |
| Analytics engine | ClickHouse (not DuckDB at scale) | Columnar, replicated, proven at 100M+ scale |
| Event pipeline | Unomi event collector → Kafka → ClickHouse | Real-time + durable, decoupled |
| Identity resolution | Unomi's MergeProfileOnPropertyAction | Built-in, deterministic, free |
| Campaign execution | Build in-house (Celery + Redis) | Core product differentiation, full control |
| Journey engine | Build in-house (state machine) | No suitable open-source that's embeddable |
| LLM provider | Claude API (Anthropic) | Goal decomposition, segment discovery, strategy recommendation |
| Auth | Keycloak or custom JWT | SSO, RBAC, multi-tenant isolation |
| Frontend | Extend existing React SPA | Investment already made, add campaign/journey pages |
| Monitoring | Prometheus + Grafana | Industry standard, self-hosted |
