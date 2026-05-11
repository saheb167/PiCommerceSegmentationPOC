"""
Column-level profiling: statistics, regex pattern detection, semantic type inference.
Uses parallel column profiling via ThreadPoolExecutor for throughput.
"""
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from ulid import ULID
from app.store.database import get_duckdb
from app.config import settings

log = logging.getLogger(__name__)

REGEX_PATTERNS = {
    "email":    r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$',
    "phone":    r'^[\+]?[0-9\s\-\(\)]{7,15}$',
    "uuid":     r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
    "url":      r'^https?://',
    "ip_v4":    r'^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$',
    "iso_date": r'^\d{4}-\d{2}-\d{2}',
}

# Abbreviation expansion for name matching
ABBREVIATIONS = {
    "cust": "customer", "usr": "user", "acct": "account",
    "acc": "account", "txn": "transaction", "trx": "transaction",
    "pmt": "payment", "pay": "payment", "ord": "order",
    "amt": "amount", "qty": "quantity", "num": "number",
    "desc": "description", "addr": "address", "dt": "date",
    "ts": "timestamp", "ref": "reference",
}


class ProfilerService:
    MAX_WORKERS = 4

    def __init__(self):
        self.con = get_duckdb()

    def profile_table(self, table_name: str, tenant_id: str) -> list[dict]:
        columns = self.con.execute(f"DESCRIBE {table_name}").fetchall()
        work = [(col_name, col_type) for col_name, col_type, *_ in columns if col_name != "tenant_id"]

        if not work:
            return []

        start = time.time()
        profiles = [None] * len(work)

        def _do_profile(idx, col_name, col_type):
            """Run in a worker thread with its own DuckDB cursor."""
            cursor = self.con.cursor()
            try:
                return idx, self._profile_column_with_cursor(cursor, table_name, col_name, col_type, tenant_id)
            except Exception as e:
                return idx, {
                    "profile_id": str(ULID()),
                    "column_name": col_name,
                    "data_type": col_type,
                    "error": str(e),
                    "semantic_type": "unknown",
                    "semantic_confidence": 0.0,
                    "is_pk_candidate": False,
                    "pii_tier": "none",
                }
            finally:
                cursor.close()

        workers = min(self.MAX_WORKERS, len(work))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_do_profile, i, cn, ct) for i, (cn, ct) in enumerate(work)]
            for future in as_completed(futures):
                idx, profile = future.result()
                profiles[idx] = profile

        elapsed = int((time.time() - start) * 1000)
        log.info("Profiled %d columns of %s in %d ms (%d workers)", len(work), table_name, elapsed, workers)
        return profiles

    def _profile_column(self, table: str, col: str, dtype: str, tenant_id: str) -> dict:
        """Convenience wrapper using the main connection (single-threaded path)."""
        return self._profile_column_with_cursor(self.con, table, col, dtype, tenant_id)

    def _profile_column_with_cursor(self, cursor, table: str, col: str, dtype: str, tenant_id: str) -> dict:
        """Core profiling logic. Accepts an explicit cursor for thread-safety."""
        qcol = f'"{col}"'
        stats = cursor.execute(f"""
            SELECT
                COUNT(*)                          AS total,
                COUNT({qcol})                     AS non_null,
                COUNT(*) - COUNT({qcol})          AS null_count,
                COUNT(DISTINCT {qcol})            AS distinct_est,
                MIN({qcol}::VARCHAR)              AS min_val,
                MAX({qcol}::VARCHAR)              AS max_val
            FROM {table}
            WHERE tenant_id = ?
        """, [tenant_id]).fetchone()

        total, non_null, null_count, distinct_est, min_val, max_val = stats
        null_rate = null_count / total if total > 0 else 0
        distinct_ratio = distinct_est / non_null if non_null > 0 else 0

        # Top-K values
        top_k = cursor.execute(f"""
            SELECT {qcol}::VARCHAR AS val, COUNT(*) AS freq
            FROM {table} WHERE tenant_id = ? AND {qcol} IS NOT NULL
            GROUP BY {qcol} ORDER BY freq DESC LIMIT {settings.top_k}
        """, [tenant_id]).fetchall()

        # Sample for regex
        samples = cursor.execute(f"""
            SELECT DISTINCT {qcol}::VARCHAR
            FROM {table} WHERE tenant_id = ? AND {qcol} IS NOT NULL
            LIMIT 500
        """, [tenant_id]).fetchall()
        sample_strings = [s[0] for s in samples if s[0] is not None]

        # Regex hit rates
        regex_hits = {}
        for pname, pattern in REGEX_PATTERNS.items():
            if sample_strings:
                hits = sum(1 for s in sample_strings if re.match(pattern, str(s), re.IGNORECASE))
                regex_hits[pname] = round(hits / len(sample_strings), 4)
            else:
                regex_hits[pname] = 0.0

        # Semantic type
        semantic_type, semantic_conf = self._infer_semantic_type(
            col, dtype, regex_hits, distinct_ratio, null_rate
        )
        id_like = any(kw in col.lower() for kw in ("_id", "_key", "_pk", "_uuid", "_code", "_sku"))
        is_pk = distinct_ratio >= 0.99 and null_rate < 0.001 and (id_like or semantic_type == "identifier")
        pii_tier = self._classify_pii(semantic_type, regex_hits)

        return {
            "profile_id": str(ULID()),
            "column_name": col,
            "data_type": dtype,
            "null_count": null_count,
            "null_rate": round(null_rate, 4),
            "distinct_count": distinct_est,
            "distinct_ratio": round(distinct_ratio, 4),
            "min_value": min_val,
            "max_value": max_val,
            "sample_values": sample_strings[:10],
            "top_k_values": [{"value": v, "count": c} for v, c in top_k],
            "regex_hits": regex_hits,
            "semantic_type": semantic_type,
            "semantic_confidence": round(semantic_conf, 2),
            "is_pk_candidate": is_pk,
            "pii_tier": pii_tier,
        }

    def _infer_semantic_type(self, name, dtype, regex_hits, distinct_ratio, null_rate):
        n = name.lower().strip()

        # High-confidence regex (iso_date must come before phone to avoid false positives)
        if regex_hits.get("email", 0) > 0.9:
            return "email", 0.98
        if regex_hits.get("iso_date", 0) > 0.8:
            return "timestamp", 0.93
        if regex_hits.get("phone", 0) > 0.8 and regex_hits.get("iso_date", 0) < 0.3:
            return "phone", 0.95
        if regex_hits.get("uuid", 0) > 0.9:
            return "uuid", 0.97
        if regex_hits.get("url", 0) > 0.8:
            return "url", 0.95
        if regex_hits.get("ip_v4", 0) > 0.8:
            return "ip_address", 0.95

        # Name heuristics
        if n in ("id", "pk") or n.endswith("_id") or n.endswith("_key") or n.endswith("_sku"):
            return "identifier", 0.85
        if any(kw in n for kw in ("email", "e_mail")):
            return "email", 0.90
        if any(kw in n for kw in ("phone", "mobile", "tel")):
            return "phone", 0.85
        if any(kw in n for kw in ("first_name", "last_name", "full_name", "given_name", "family_name")):
            return "person_name", 0.80
        if n == "name" and distinct_ratio > 0.5:
            return "person_name", 0.60
        if any(kw in n for kw in ("price", "amount", "total", "revenue", "cost", "spend", "value")):
            return "monetary", 0.85
        if any(kw in n for kw in ("date", "time", "created", "updated", "_at", "timestamp")):
            return "timestamp", 0.85
        if any(kw in n for kw in ("status", "state", "stage", "lifecycle")):
            return "status_enum", 0.75
        if any(kw in n for kw in ("country", "region", "city", "zip", "postal")):
            return "geo", 0.80
        if any(kw in n for kw in ("count", "qty", "quantity", "num")):
            return "count_metric", 0.80
        if any(kw in n for kw in ("channel", "source", "medium", "method", "type", "category")):
            return "categorical", 0.70
        if any(kw in n for kw in ("description", "note", "comment", "text", "body")):
            return "free_text", 0.65
        if any(kw in n for kw in ("currency", "curr")):
            return "currency_code", 0.80

        # Type fallback
        dtype_l = dtype.lower()
        if any(t in dtype_l for t in ("timestamp", "date")):
            return "timestamp", 0.80
        if any(t in dtype_l for t in ("int", "bigint")):
            return "integer", 0.40
        if any(t in dtype_l for t in ("float", "double", "decimal")):
            return "numeric", 0.40
        if "bool" in dtype_l:
            return "boolean", 0.70
        if any(t in dtype_l for t in ("varchar", "text")):
            return "text", 0.30

        return "unknown", 0.0

    def _classify_pii(self, semantic_type, regex_hits):
        if semantic_type in ("email", "phone", "ip_address"):
            return "pii"
        if semantic_type == "person_name":
            return "pii"
        return "none"
