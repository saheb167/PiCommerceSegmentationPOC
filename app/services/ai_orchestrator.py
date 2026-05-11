"""
Thin LLM wrapper. Only used for table classification and join tie-breaking.
Degrades gracefully when LLM is disabled.
Uses a background thread pool to avoid blocking the main pipeline on API calls.
"""
from __future__ import annotations
import json
import logging
from concurrent.futures import ThreadPoolExecutor, Future
from typing import Optional
from app.config import settings

log = logging.getLogger(__name__)

# Module-level LLM thread pool (1 worker — API is rate-limited, parallelism adds no throughput)
_llm_pool: ThreadPoolExecutor = None


def _get_llm_pool() -> ThreadPoolExecutor:
    global _llm_pool
    if _llm_pool is None:
        _llm_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="llm")
    return _llm_pool


class AIOrchestrator:
    def __init__(self):
        self.client = None
        if settings.llm_enabled and settings.anthropic_api_key:
            try:
                import anthropic
                self.client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
            except ImportError:
                pass

    @property
    def available(self):
        return self.client is not None

    def classify_table_entity(self, table_name: str, columns: list[dict]) -> dict:
        if not self.available:
            return self._fallback_classify(table_name, columns)

        prompt = f"""Classify this database table into an entity type.
Table: {table_name}
Columns: {json.dumps(columns[:20])}

Choose from: Customer, Order, Transaction, Payment, Event, Session, Product, Campaign, Merchant, Account, Unknown.
Respond ONLY with JSON: {{"entity_type": "...", "confidence": 0.0-1.0, "rationale": "..."}}"""

        return self._call(prompt)

    def validate_join(self, child: dict, parent: dict, evidence: dict) -> dict:
        if not self.available:
            return {"verdict": "review", "confidence": 0.5, "rationale": "LLM disabled"}

        prompt = f"""Validate this proposed foreign key relationship. Default to "reject" if uncertain.

Child:  {child['table']}.{child['column']}
Parent: {parent['table']}.{parent['column']}
Inclusion ratio: {evidence.get('inclusion_ratio')}
Parent uniqueness: {evidence.get('parent_uniqueness')}
Name similarity: {evidence.get('name_score')}

Respond ONLY with JSON: {{"verdict": "accept|reject|review", "confidence": 0.0-1.0, "rationale": "..."}}"""
        return self._call(prompt)

    def _fallback_classify(self, table_name: str, columns: list[dict]) -> dict:
        """Rule-based entity classification when LLM is off."""
        name = table_name.lower().split(".")[-1]
        col_names = {c["name"].lower() for c in columns}

        if any(kw in name for kw in ("customer", "user", "client", "contact", "person")):
            return {"entity_type": "Customer", "confidence": 0.85, "rationale": "table name match"}
        if any(kw in name for kw in ("order", "purchase", "sale")):
            return {"entity_type": "Order", "confidence": 0.85, "rationale": "table name match"}
        if any(kw in name for kw in ("event", "activity", "action", "log")):
            return {"entity_type": "Event", "confidence": 0.85, "rationale": "table name match"}
        if any(kw in name for kw in ("payment", "charge", "refund")):
            return {"entity_type": "Payment", "confidence": 0.85, "rationale": "table name match"}
        if any(kw in name for kw in ("transaction", "txn")):
            return {"entity_type": "Transaction", "confidence": 0.80, "rationale": "table name match"}
        if any(kw in name for kw in ("product", "sku", "catalog")):
            return {"entity_type": "Product", "confidence": 0.80, "rationale": "table name match"}
        if any(kw in name for kw in ("line_item", "lineitem", "order_line", "order_item")):
            return {"entity_type": "LineItem", "confidence": 0.80, "rationale": "table name match"}
        if "item" in name and any(kw in col_names for kw in ("sku", "sku_code", "product_sku", "unit_price", "line_total", "quantity")):
            return {"entity_type": "LineItem", "confidence": 0.75, "rationale": "column heuristic"}
        if any(kw in name for kw in ("session",)):
            return {"entity_type": "Session", "confidence": 0.80, "rationale": "table name match"}
        if any(kw in name for kw in ("campaign", "marketing")):
            return {"entity_type": "Campaign", "confidence": 0.80, "rationale": "table name match"}
        if any(kw in name for kw in ("conversion", "attribution")):
            return {"entity_type": "Conversion", "confidence": 0.80, "rationale": "table name match"}
        if any(kw in name for kw in ("merchant", "seller", "vendor")):
            return {"entity_type": "Merchant", "confidence": 0.80, "rationale": "table name match"}

        # Column-based fallback
        if "email" in col_names or ("email_address" in col_names) or ("first_name" in col_names and "last_name" in col_names):
            return {"entity_type": "Customer", "confidence": 0.70, "rationale": "column heuristic"}
        if "event_name" in col_names or "event_type" in col_names:
            return {"entity_type": "Event", "confidence": 0.75, "rationale": "column heuristic"}
        if "conversion_type" in col_names or "attributed_order" in col_names:
            return {"entity_type": "Conversion", "confidence": 0.70, "rationale": "column heuristic"}
        if "order_id" in col_names and "total" in col_names:
            return {"entity_type": "Order", "confidence": 0.65, "rationale": "column heuristic"}

        return {"entity_type": "Unknown", "confidence": 0.0, "rationale": "no match"}

    # ── Async / non-blocking variants ──────────────────────

    def classify_table_entity_async(self, table_name: str, columns: list[dict]) -> Future:
        """Submit classification to background thread pool. Returns a Future."""
        pool = _get_llm_pool()
        return pool.submit(self.classify_table_entity, table_name, columns)

    def validate_join_async(self, child: dict, parent: dict, evidence: dict) -> Future:
        """Submit join validation to background thread pool. Returns a Future."""
        pool = _get_llm_pool()
        return pool.submit(self.validate_join, child, parent, evidence)

    def validate_joins_batch(self, items: list[dict]) -> list[dict]:
        """Validate multiple joins, returning results in order.
        Each item: {"child": {...}, "parent": {...}, "evidence": {...}}
        """
        if not self.available:
            return [{"verdict": "review", "confidence": 0.5, "rationale": "LLM disabled"} for _ in items]

        pool = _get_llm_pool()
        futures = [
            pool.submit(self.validate_join, it["child"], it["parent"], it["evidence"])
            for it in items
        ]
        results = []
        for f in futures:
            try:
                results.append(f.result(timeout=30))
            except Exception as e:
                results.append({"verdict": "review", "confidence": 0.0, "error": str(e)})
        return results

    # ── Goal-based segment suggestion ─────────────────────

    def suggest_segment(
        self, goal: str, entity_context: dict, golden_queries: list | None = None,
    ) -> dict:
        """Generate a segment DSL condition from a natural language goal.
        Requires LLM — no fallback.
        """
        if not self.available:
            return {"error": "LLM is disabled. Segment suggestion requires an active LLM connection."}

        # Build entity context string
        entities_desc = []
        for ent_name, ent_info in entity_context.items():
            fields_list = []
            for fname, finfo in ent_info.get("fields", {}).items():
                fields_list.append(f"  - {fname} ({finfo.get('data_type', '?')}, semantic: {finfo.get('semantic_type', 'unknown')})")
            rels_list = []
            for rel in ent_info.get("relationships", []):
                rels_list.append(f"  -> {rel['to_entity']} ({rel['cardinality']})")
            entities_desc.append(
                f"Entity: {ent_name}\n"
                f"  Table: {ent_info.get('table', '?')}\n"
                f"  ID column: {ent_info.get('id_col', '?')}\n"
                f"  Fields:\n" + "\n".join(fields_list) + "\n"
                f"  Relationships:\n" + ("\n".join(rels_list) if rels_list else "    (none)")
            )
        entities_block = "\n\n".join(entities_desc)

        # Build golden query examples for few-shot learning
        golden_block = ""
        if golden_queries:
            examples = []
            for gq in golden_queries[:5]:
                examples.append(
                    f"  Name: {gq.get('name', '')}\n"
                    f"  Description: {gq.get('description', '')}\n"
                    f"  Base entity: {gq.get('base_entity', '')}\n"
                    f"  Condition: {json.dumps(gq.get('condition_ast', {}))}"
                )
            golden_block = "\n\nHere are previously approved golden queries as examples:\n" + "\n---\n".join(examples)

        prompt = f"""You are a segment builder for a customer segmentation platform.

Given the user's goal, generate a valid segment condition as a JSON AST.

Condition types:
- field: {{"type": "field", "entity": str, "field": str, "operator": str, "value": any, "value_end": any}}
- aggregate: {{"type": "aggregate", "entity": str, "function": "count"|"sum"|"avg"|"min"|"max"|"count_distinct", "field": str|null, "operator": str, "value": number, "time_window": {{"field": str, "last_n_days": int}}|null}}
- event: {{"type": "event", "event_name": str, "performed": bool, "min_count": int, "time_window": ...}}
- and: {{"type": "and", "conditions": [...]}}
- or: {{"type": "or", "conditions": [...]}}
- not: {{"type": "not", "condition": ...}}

Available operators: eq, neq, gt, gte, lt, lte, in, not_in, is_null, is_not_null, contains, not_contains, between

Available entities and their fields:
{entities_block}
{golden_block}

User goal: "{goal}"

Respond ONLY with JSON:
{{"base_entity": "...", "condition": {{...}}, "explanation": "..."}}

The base_entity must be one of the available entities. The condition must use only fields that exist in the schema above. Use the correct entity name for each field reference."""

        return self._call(prompt, max_tokens=1024)

    # ── Core LLM call ────────────────────────────────────

    def _call(self, prompt: str, max_tokens: int = 300) -> dict:
        try:
            resp = self.client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=max_tokens,
                messages=[{"role": "user", "content": prompt}],
            )
            text = resp.content[0].text.strip()
            if text.startswith("```"):
                text = text.split("```")[1]
                if text.startswith("json"):
                    text = text[4:]
            return json.loads(text)
        except Exception as e:
            log.warning("LLM call failed: %s", e)
            return {"error": str(e), "verdict": "review", "confidence": 0.0}
