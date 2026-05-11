"""
Infer FK relationships across tables using statistical + name signals.
Uses parallel candidate evaluation via ThreadPoolExecutor.
"""
from __future__ import annotations

import itertools
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from ulid import ULID
from app.store.database import get_duckdb
from app.config import settings

log = logging.getLogger(__name__)

ENTITY_MAP = {
    "user": "customer", "usr": "customer", "cust": "customer", "client": "customer",
    "buyer": "customer", "visitor": "customer", "lead": "customer",
    "purchaser": "customer", "payer": "customer", "shopper": "customer",
    "acct": "account", "acc": "account",
    "txn": "transaction", "trx": "transaction",
    "pmt": "payment", "pay": "payment",
    "ord": "order", "parent": "order", "attributed": "order", "invoice": "order",
    "sku": "product", "prod": "product", "item": "product",
    "camp": "campaign",
}

# Synonyms for suffix-based matching (e.g., "campaign_code" → campaign FK)
FK_SUFFIX_MAP = {
    "code": "id", "ref": "id", "number": "id", "num": "id", "key": "id",
    "sku": "sku",
}


class RelationshipInferenceService:
    MAX_WORKERS = 4

    def __init__(self):
        self.con = get_duckdb()

    def infer_relationships(
        self, datasets: list[dict], profiles: dict, tenant_id: str,
        rejected_pairs: set | None = None,
    ) -> list[dict]:
        candidates = self._generate_candidates(datasets, profiles, rejected_pairs=rejected_pairs or set())
        if not candidates:
            return []

        start = time.time()

        def _eval_candidate(pair):
            child, parent = pair
            cursor = self.con.cursor()
            try:
                return self._evaluate_with_cursor(cursor, child, parent, profiles, tenant_id)
            except Exception:
                return None
            finally:
                cursor.close()

        proposals = []
        workers = min(self.MAX_WORKERS, len(candidates))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_eval_candidate, pair) for pair in candidates]
            for future in as_completed(futures):
                result = future.result()
                if result:
                    proposals.append(result)

        proposals.sort(key=lambda p: p["confidence"], reverse=True)
        deduped = self._deduplicate(proposals)

        elapsed = int((time.time() - start) * 1000)
        log.info(
            "Evaluated %d candidates → %d proposals (%d after dedup) in %d ms (%d workers)",
            len(candidates), len(proposals), len(deduped), elapsed, workers,
        )
        return deduped

    def _generate_candidates(self, datasets, profiles, rejected_pairs: set | None = None):
        all_cols = []
        for ds in datasets:
            for col in ds["columns"]:
                prof = profiles.get((ds["dataset_id"], col["name"]))
                all_cols.append((ds["dataset_id"], ds["table_name"], col["name"], col["type"], prof))

        suppressed = 0
        candidates = []
        for a, b in itertools.combinations(all_cols, 2):
            ds_a, tbl_a, col_a, type_a, prof_a = a
            ds_b, tbl_b, col_b, type_b, prof_b = b
            if tbl_a == tbl_b:
                continue
            if not self._types_compatible(type_a, type_b):
                continue
            if not prof_a or not prof_b:
                continue

            a_is_id = prof_a.get("is_pk_candidate") or prof_a.get("semantic_type") == "identifier"
            b_is_id = prof_b.get("is_pk_candidate") or prof_b.get("semantic_type") == "identifier"
            name_sim = self._name_similarity(col_a, col_b)

            if a_is_id or b_is_id or name_sim > settings.name_score_threshold:
                if rejected_pairs and (tbl_a, col_a, tbl_b, col_b) in rejected_pairs:
                    suppressed += 1
                    log.debug("Suppressed rejected candidate: %s.%s → %s.%s", tbl_a, col_a, tbl_b, col_b)
                else:
                    candidates.append((
                        {"dataset_id": ds_a, "table": tbl_a, "column": col_a, "type": type_a},
                        {"dataset_id": ds_b, "table": tbl_b, "column": col_b, "type": type_b},
                    ))
                if rejected_pairs and (tbl_b, col_b, tbl_a, col_a) in rejected_pairs:
                    suppressed += 1
                    log.debug("Suppressed rejected candidate: %s.%s → %s.%s", tbl_b, col_b, tbl_a, col_a)
                else:
                    candidates.append((
                        {"dataset_id": ds_b, "table": tbl_b, "column": col_b, "type": type_b},
                        {"dataset_id": ds_a, "table": tbl_a, "column": col_a, "type": type_a},
                    ))

        if suppressed:
            log.info("Suppressed %d candidates from rejection memory", suppressed)
        return candidates

    def _evaluate(self, child, parent, profiles, tenant_id) -> dict | None:
        """Single-threaded convenience wrapper."""
        return self._evaluate_with_cursor(self.con, child, parent, profiles, tenant_id)

    def _evaluate_with_cursor(self, cursor, child, parent, profiles, tenant_id) -> dict | None:
        """Core evaluation logic. Accepts an explicit cursor for thread-safety."""
        parent_prof = profiles.get((parent["dataset_id"], parent["column"]))
        child_prof = profiles.get((child["dataset_id"], child["column"]))
        if not parent_prof or not child_prof:
            return None

        parent_uniq = parent_prof.get("distinct_ratio", 0)
        if parent_uniq < settings.uniqueness_threshold:
            return None

        inclusion = self._inclusion_ratio_cur(
            cursor, child["table"], child["column"],
            parent["table"], parent["column"], tenant_id,
        )
        if inclusion < settings.inclusion_threshold:
            return None

        matched = self._matched_row_count_cur(
            cursor, child["table"], child["column"],
            parent["table"], parent["column"], tenant_id,
        )
        if matched < settings.min_matched_rows:
            return None

        name_score = self._name_similarity(child["column"], parent["column"])
        semantic_match = (
            child_prof.get("semantic_type") == parent_prof.get("semantic_type")
            and child_prof.get("semantic_type") not in (None, "unknown", "text", "integer", "numeric")
        )

        child_dr = child_prof.get("distinct_ratio", 0)
        if child_dr >= 0.99 and parent_uniq >= 0.99:
            cardinality = "1:1"
        else:
            cardinality = "N:1"

        confidence = self._score(inclusion, parent_uniq, name_score, semantic_match, matched)

        return {
            "proposal_id": str(ULID()),
            "tenant_id": tenant_id,
            "child_dataset_id": child["dataset_id"],
            "child_column": child["column"],
            "child_table": child["table"],
            "parent_dataset_id": parent["dataset_id"],
            "parent_column": parent["column"],
            "parent_table": parent["table"],
            "cardinality": cardinality,
            "inclusion_ratio": round(inclusion, 4),
            "parent_uniqueness": round(parent_uniq, 4),
            "matched_rows": matched,
            "name_score": round(name_score, 4),
            "semantic_match": semantic_match,
            "confidence": round(confidence, 4),
            "evidence": {
                "inclusion_ratio": round(inclusion, 4),
                "parent_uniqueness": round(parent_uniq, 4),
                "name_score": round(name_score, 4),
                "semantic_match": semantic_match,
                "matched_rows": matched,
            },
            "status": "proposed",
        }

    def _inclusion_ratio(self, child_tbl, child_col, parent_tbl, parent_col, tenant_id):
        return self._inclusion_ratio_cur(self.con, child_tbl, child_col, parent_tbl, parent_col, tenant_id)

    def _inclusion_ratio_cur(self, cursor, child_tbl, child_col, parent_tbl, parent_col, tenant_id):
        try:
            result = cursor.execute(f"""
                WITH child_vals AS (
                    SELECT DISTINCT "{child_col}"::VARCHAR AS v
                    FROM {child_tbl} WHERE tenant_id = ? AND "{child_col}" IS NOT NULL
                ),
                parent_vals AS (
                    SELECT DISTINCT "{parent_col}"::VARCHAR AS v
                    FROM {parent_tbl} WHERE tenant_id = ? AND "{parent_col}" IS NOT NULL
                )
                SELECT
                    (SELECT COUNT(*) FROM child_vals c INNER JOIN parent_vals p ON c.v = p.v)::FLOAT
                    / NULLIF((SELECT COUNT(*) FROM child_vals), 0)
            """, [tenant_id, tenant_id]).fetchone()
            return result[0] if result and result[0] else 0.0
        except Exception:
            return 0.0

    def _matched_row_count(self, child_tbl, child_col, parent_tbl, parent_col, tenant_id):
        return self._matched_row_count_cur(self.con, child_tbl, child_col, parent_tbl, parent_col, tenant_id)

    def _matched_row_count_cur(self, cursor, child_tbl, child_col, parent_tbl, parent_col, tenant_id):
        try:
            result = cursor.execute(f"""
                SELECT COUNT(*) FROM {child_tbl} c
                INNER JOIN (
                    SELECT DISTINCT "{parent_col}"::VARCHAR AS v
                    FROM {parent_tbl} WHERE tenant_id = ?
                ) p ON c."{child_col}"::VARCHAR = p.v
                WHERE c.tenant_id = ?
            """, [tenant_id, tenant_id]).fetchone()
            return result[0] if result else 0
        except Exception:
            return 0

    def _name_similarity(self, name_a: str, name_b: str) -> float:
        a = name_a.lower().replace("_", "").replace("-", "")
        b = name_b.lower().replace("_", "").replace("-", "")
        if a == b:
            return 1.0
        if a in b or b in a:
            return 0.8

        tokens_a = set(name_a.lower().replace("-", "_").split("_"))
        tokens_b = set(name_b.lower().replace("-", "_").split("_"))
        intersection = tokens_a & tokens_b
        union = tokens_a | tokens_b
        jaccard = len(intersection) / len(union) if union else 0

        id_synonyms = {"id", "key", "pk", "uid", "uuid", "code", "ref", "num", "number", "sku"}
        norm_a = set(ENTITY_MAP.get(t, t) for t in tokens_a - id_synonyms)
        norm_b = set(ENTITY_MAP.get(t, t) for t in tokens_b - id_synonyms)
        if norm_a and norm_b and norm_a & norm_b:
            return max(jaccard, 0.7)

        # Suffix-based matching: e.g., "campaign_code" ↔ "campaign_id"
        # Normalize suffixes and re-check
        def normalize_suffix(tokens):
            result = set()
            for t in tokens:
                mapped = FK_SUFFIX_MAP.get(t, t)
                result.add(ENTITY_MAP.get(mapped, mapped))
            return result - {"id"}

        nsuf_a = normalize_suffix(tokens_a)
        nsuf_b = normalize_suffix(tokens_b)
        if nsuf_a and nsuf_b and nsuf_a & nsuf_b:
            return max(jaccard, 0.6)

        return jaccard

    def _score(self, inclusion, parent_uniq, name_score, semantic_match, matched_rows):
        w = {"inc": 2.0, "uniq": 1.5, "name": 0.7, "sem": 1.0, "rows": 0.3}
        row_signal = min(matched_rows / 100.0, 1.0)
        raw = (
            w["inc"] * inclusion
            + w["uniq"] * parent_uniq
            + w["name"] * name_score
            + w["sem"] * (1.0 if semantic_match else 0.0)
            + w["rows"] * row_signal
        )
        max_raw = sum(w.values())
        return raw / max_raw

    def _types_compatible(self, type_a: str, type_b: str) -> bool:
        norm = lambda t: t.lower().split("(")[0].strip()
        a, b = norm(type_a), norm(type_b)
        ints = {"integer", "bigint", "int", "smallint", "tinyint", "hugeint", "int64", "int32"}
        strs = {"varchar", "text", "string", "char"}
        if a in ints and b in ints:
            return True
        if a in strs and b in strs:
            return True
        if a == b:
            return True
        if (a in ints and b in strs) or (a in strs and b in ints):
            return True
        return False

    def _deduplicate(self, proposals):
        seen = {}
        for p in proposals:
            key = (p["child_table"], p["child_column"])
            if key not in seen or p["confidence"] > seen[key]["confidence"]:
                seen[key] = p
        return list(seen.values())
