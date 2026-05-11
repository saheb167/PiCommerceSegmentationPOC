"""
FastAPI application entry point.
"""
import logging
import os
import json
import shutil
import threading
import time
from contextlib import asynccontextmanager
import pathlib
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
from ulid import ULID

from app.config import settings
from app.store.database import init_metadata_db, get_sqlite, get_duckdb
from app.services.ingest import IngestService
from app.services.profiler import ProfilerService
from app.services.relationship_inference import RelationshipInferenceService
from app.services.ai_orchestrator import AIOrchestrator
from app.services.segment_compiler import SegmentCompiler
from app.services.segment_executor import SegmentExecutor

log = logging.getLogger(__name__)

# ── Entity Registry Cache ────────────────────────────────
# Simple version-counter cache: bump _entity_version on any
# mutation (upload, approve, reject) to invalidate.

_entity_cache_lock = threading.Lock()
_entity_cache = {"version": -1, "lookup": None, "built_at": 0.0}
_entity_version = 0


def _invalidate_entity_cache():
    """Bump version counter so next _build_entity_lookup() rebuilds."""
    global _entity_version
    _entity_version += 1
    log.info("Entity cache invalidated → version %d", _entity_version)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_metadata_db()
    get_duckdb()
    os.makedirs(settings.upload_dir, exist_ok=True)
    yield


app = FastAPI(title="Pi Segmentation Engine", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)


# ──────────────────────────────────────────────────────────
# SPA + Health
# ──────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
def serve_spa():
    html_path = pathlib.Path(__file__).parent.parent / "static" / "index.html"
    return HTMLResponse(content=html_path.read_text(), status_code=200)


@app.get("/health")
def health():
    return {"status": "ok", "tenant": settings.tenant_id}


# ──────────────────────────────────────────────────────────
# Datasets: upload + list + profile
# ──────────────────────────────────────────────────────────

@app.post("/api/datasets/upload")
async def upload_csv(file: UploadFile = File(...)):
    dataset_name = os.path.splitext(file.filename)[0]
    file_path = os.path.join(settings.upload_dir, file.filename)
    with open(file_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    # Ingest
    ingest = IngestService()
    result = ingest.ingest_csv(file_path, dataset_name, settings.tenant_id)

    # Profile
    profiler = ProfilerService()
    profiles = profiler.profile_table(result["table_name"], settings.tenant_id)

    # AI classify entity type
    ai = AIOrchestrator()
    entity_class = ai.classify_table_entity(result["table_name"], result["columns"])

    # Save metadata
    db = get_sqlite()
    db.execute(
        """INSERT INTO datasets (dataset_id, tenant_id, name, file_path, table_name, row_count, column_count, status)
           VALUES (?, ?, ?, ?, ?, ?, ?, 'profiled')""",
        (result["dataset_id"], settings.tenant_id, dataset_name, file_path,
         result["table_name"], result["row_count"], len(result["columns"])),
    )
    for p in profiles:
        db.execute(
            """INSERT OR REPLACE INTO column_profiles
               (profile_id, dataset_id, tenant_id, column_name, data_type,
                null_count, null_rate, distinct_count, distinct_ratio,
                min_value, max_value, sample_values, top_k_values, regex_hits,
                semantic_type, semantic_confidence, is_pk_candidate, pii_tier)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (p["profile_id"], result["dataset_id"], settings.tenant_id,
             p["column_name"], p["data_type"], p.get("null_count", 0),
             p.get("null_rate", 0), p.get("distinct_count", 0), p.get("distinct_ratio", 0),
             p.get("min_value"), p.get("max_value"),
             json.dumps(p.get("sample_values", [])), json.dumps(p.get("top_k_values", [])),
             json.dumps(p.get("regex_hits", {})),
             p.get("semantic_type", "unknown"), p.get("semantic_confidence", 0),
             1 if p.get("is_pk_candidate") else 0, p.get("pii_tier", "none")),
        )

    # Auto-register entity
    pk_col = None
    ts_col = None
    for p in profiles:
        if p.get("is_pk_candidate"):
            pk_col = p["column_name"]
        if p.get("semantic_type") == "timestamp" and not ts_col:
            ts_col = p["column_name"]

    entity_type = entity_class.get("entity_type", "Unknown")
    if entity_type != "Unknown" and pk_col:
        ent_id = str(ULID())
        db.execute(
            """INSERT OR REPLACE INTO entity_registry
               (entity_id, tenant_id, entity_name, physical_table, id_column, timestamp_column, source_dataset_id)
               VALUES (?,?,?,?,?,?,?)""",
            (ent_id, settings.tenant_id, entity_type, result["table_name"],
             pk_col, ts_col, result["dataset_id"]),
        )
        for p in profiles:
            db.execute(
                """INSERT OR REPLACE INTO entity_fields
                   (field_id, entity_id, logical_name, physical_column, data_type, semantic_type, pii_tier)
                   VALUES (?,?,?,?,?,?,?)""",
                (str(ULID()), ent_id, p["column_name"], p["column_name"],
                 p["data_type"], p.get("semantic_type", "unknown"), p.get("pii_tier", "none")),
            )

    db.commit()
    _invalidate_entity_cache()

    return {
        "dataset_id": result["dataset_id"],
        "name": dataset_name,
        "table_name": result["table_name"],
        "row_count": result["row_count"],
        "columns": result["columns"],
        "profiles": profiles,
        "entity_classification": entity_class,
    }


@app.get("/api/datasets")
def list_datasets():
    db = get_sqlite()
    rows = db.execute(
        "SELECT * FROM datasets WHERE tenant_id = ? ORDER BY created_at DESC",
        (settings.tenant_id,),
    ).fetchall()
    return {"items": [dict(r) for r in rows]}


@app.get("/api/datasets/{dataset_id}/profiles")
def get_profiles(dataset_id: str):
    db = get_sqlite()
    rows = db.execute(
        "SELECT * FROM column_profiles WHERE dataset_id = ?", (dataset_id,)
    ).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        for k in ("sample_values", "top_k_values", "regex_hits"):
            if d.get(k) and isinstance(d[k], str):
                d[k] = json.loads(d[k])
        result.append(d)
    return {"items": result}


# ──────────────────────────────────────────────────────────
# Relationship Inference
# ──────────────────────────────────────────────────────────

@app.post("/api/relationships/infer")
def infer_relationships():
    db = get_sqlite()
    ds_rows = db.execute(
        "SELECT * FROM datasets WHERE tenant_id = ? AND status = 'profiled'",
        (settings.tenant_id,),
    ).fetchall()

    datasets = []
    profiles = {}
    for ds in ds_rows:
        ds = dict(ds)
        prof_rows = db.execute(
            "SELECT * FROM column_profiles WHERE dataset_id = ?", (ds["dataset_id"],)
        ).fetchall()
        columns = [{"name": dict(p)["column_name"], "type": dict(p)["data_type"]} for p in prof_rows]
        datasets.append({
            "dataset_id": ds["dataset_id"],
            "table_name": ds["table_name"],
            "columns": columns,
        })
        for p in prof_rows:
            pd = dict(p)
            profiles[(ds["dataset_id"], pd["column_name"])] = pd

    # Load previously rejected proposals for suppression
    rejected_rows = db.execute(
        "SELECT child_table, child_column, parent_table, parent_column FROM join_proposals WHERE tenant_id = ? AND status = 'rejected'",
        (settings.tenant_id,),
    ).fetchall()
    rejected_pairs = set()
    for rr in rejected_rows:
        rr = dict(rr)
        rejected_pairs.add((rr["child_table"], rr["child_column"], rr["parent_table"], rr["parent_column"]))
        rejected_pairs.add((rr["parent_table"], rr["parent_column"], rr["child_table"], rr["child_column"]))
    if rejected_pairs:
        log.info("Loaded %d rejection pairs (%d rows) for suppression", len(rejected_pairs), len(rejected_rows))

    engine = RelationshipInferenceService()
    proposals = engine.infer_relationships(datasets, profiles, settings.tenant_id, rejected_pairs=rejected_pairs)

    # Save proposals
    for p in proposals:
        db.execute(
            """INSERT OR REPLACE INTO join_proposals
               (proposal_id, tenant_id, child_dataset_id, child_column, child_table,
                parent_dataset_id, parent_column, parent_table, cardinality,
                inclusion_ratio, parent_uniqueness, matched_rows,
                name_score, semantic_match, confidence, evidence, status)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (p["proposal_id"], p["tenant_id"], p["child_dataset_id"], p["child_column"],
             p["child_table"], p["parent_dataset_id"], p["parent_column"], p["parent_table"],
             p["cardinality"], p["inclusion_ratio"], p["parent_uniqueness"],
             p["matched_rows"], p["name_score"], 1 if p["semantic_match"] else 0,
             p["confidence"], json.dumps(p["evidence"]), p["status"]),
        )
    db.commit()

    return {"proposals": proposals, "count": len(proposals)}


@app.get("/api/relationships")
def list_relationships(status: Optional[str] = None):
    db = get_sqlite()
    sql = "SELECT * FROM join_proposals WHERE tenant_id = ?"
    params = [settings.tenant_id]
    if status:
        sql += " AND status = ?"
        params.append(status)
    sql += " ORDER BY confidence DESC"
    rows = db.execute(sql, params).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        if d.get("evidence") and isinstance(d["evidence"], str):
            d["evidence"] = json.loads(d["evidence"])
        result.append(d)
    return {"items": result}


# ──────────────────────────────────────────────────────────
# Review
# ──────────────────────────────────────────────────────────

class ReviewDecision(BaseModel):
    action: str  # approved | rejected
    reason: str = ""


@app.post("/api/review/proposals/{proposal_id}/decide")
def decide_proposal(proposal_id: str, body: ReviewDecision):
    db = get_sqlite()
    db.execute(
        "UPDATE join_proposals SET status = ?, review_reason = ?, reviewed_at = datetime('now') WHERE proposal_id = ?",
        (body.action, body.reason, proposal_id),
    )

    if body.action == "approved":
        row = db.execute("SELECT * FROM join_proposals WHERE proposal_id = ?", (proposal_id,)).fetchone()
        if row:
            p = dict(row)
            # Create entity relationship
            join_clause = f'{p["child_table"]}."{p["child_column"]}" = {p["parent_table"]}."{p["parent_column"]}"'
            # Find entity IDs
            child_ent = db.execute(
                "SELECT entity_id, entity_name FROM entity_registry WHERE source_dataset_id = ?",
                (p["child_dataset_id"],),
            ).fetchone()
            parent_ent = db.execute(
                "SELECT entity_id, entity_name FROM entity_registry WHERE source_dataset_id = ?",
                (p["parent_dataset_id"],),
            ).fetchone()

            if child_ent and parent_ent:
                child_ent = dict(child_ent)
                parent_ent = dict(parent_ent)
                rel_name = f'{child_ent["entity_name"]}_{p["child_column"]}_to_{parent_ent["entity_name"]}'
                db.execute(
                    """INSERT OR REPLACE INTO entity_relationships
                       (rel_id, tenant_id, from_entity_id, to_entity_id, name, cardinality, join_clause, proposal_id, confidence, status)
                       VALUES (?,?,?,?,?,?,?,?,?,'active')""",
                    (str(ULID()), settings.tenant_id, child_ent["entity_id"],
                     parent_ent["entity_id"], rel_name, p["cardinality"],
                     join_clause, proposal_id, p["confidence"]),
                )

    db.commit()
    if body.action in ("approved", "rejected"):
        _invalidate_entity_cache()
    return {"status": "ok", "action": body.action}


@app.post("/api/review/bulk-approve")
def bulk_approve(min_confidence: float = 0.85):
    db = get_sqlite()
    rows = db.execute(
        "SELECT proposal_id FROM join_proposals WHERE tenant_id = ? AND status = 'proposed' AND confidence >= ?",
        (settings.tenant_id, min_confidence),
    ).fetchall()
    count = 0
    for r in rows:
        decide_proposal(dict(r)["proposal_id"], ReviewDecision(action="approved", reason="bulk approve"))
        count += 1
    return {"approved_count": count}


# ──────────────────────────────────────────────────────────
# Entity Registry
# ──────────────────────────────────────────────────────────

@app.get("/api/registry/entities")
def list_entities():
    db = get_sqlite()
    entities = db.execute(
        "SELECT * FROM entity_registry WHERE tenant_id = ?", (settings.tenant_id,)
    ).fetchall()
    result = []
    for ent in entities:
        ent = dict(ent)
        fields = db.execute(
            "SELECT * FROM entity_fields WHERE entity_id = ?", (ent["entity_id"],)
        ).fetchall()
        rels = db.execute(
            "SELECT * FROM entity_relationships WHERE tenant_id = ? AND from_entity_id = ? AND status = 'active'",
            (settings.tenant_id, ent["entity_id"]),
        ).fetchall()
        ent["fields"] = [dict(f) for f in fields]
        ent["relationships"] = [dict(r) for r in rels]
        result.append(ent)
    return {"entities": result}


# ──────────────────────────────────────────────────────────
# Segments
# ──────────────────────────────────────────────────────────

class CreateSegmentRequest(BaseModel):
    name: str
    description: str = ""
    base_entity: str = "Customer"
    condition: dict


class PreviewRequest(BaseModel):
    base_entity: str = "Customer"
    condition: dict


class SuggestSegmentRequest(BaseModel):
    goal: str


class PromoteGoldenQueryRequest(BaseModel):
    segment_id: str
    name: str = ""
    description: str = ""


def _build_entity_lookup() -> dict:
    """Return cached entity lookup, rebuilding only when version changes."""
    global _entity_cache
    with _entity_cache_lock:
        if _entity_cache["version"] == _entity_version and _entity_cache["lookup"] is not None:
            return _entity_cache["lookup"]

    # Cache miss — rebuild (outside lock to avoid blocking other readers)
    start = time.time()
    db = get_sqlite()
    entities = db.execute(
        "SELECT * FROM entity_registry WHERE tenant_id = ?", (settings.tenant_id,)
    ).fetchall()

    lookup = {}
    for ent in entities:
        ent = dict(ent)
        fields = db.execute(
            "SELECT * FROM entity_fields WHERE entity_id = ?", (ent["entity_id"],)
        ).fetchall()
        rels = db.execute(
            "SELECT * FROM entity_relationships WHERE tenant_id = ? AND from_entity_id = ? AND status = 'active'",
            (settings.tenant_id, ent["entity_id"]),
        ).fetchall()

        # Find to_entity name from registry
        relationships = []
        for r in rels:
            r = dict(r)
            to_ent = db.execute(
                "SELECT entity_name FROM entity_registry WHERE entity_id = ?",
                (r["to_entity_id"],),
            ).fetchone()
            relationships.append({
                "to_entity": dict(to_ent)["entity_name"] if to_ent else r["to_entity_id"],
                "join_clause": r["join_clause"],
                "cardinality": r["cardinality"],
            })

        lookup[ent["entity_name"]] = {
            "name": ent["entity_name"],
            "table": ent["physical_table"],
            "id_col": ent["id_column"],
            "fields": {dict(f)["logical_name"]: dict(f) for f in fields},
            "relationships": relationships,
        }

    elapsed = int((time.time() - start) * 1000)
    with _entity_cache_lock:
        _entity_cache = {"version": _entity_version, "lookup": lookup, "built_at": time.time()}
    log.info("Entity lookup rebuilt: %d entities in %d ms (version %d)", len(lookup), elapsed, _entity_version)
    return lookup


@app.post("/api/segments")
def create_segment(body: CreateSegmentRequest):
    seg_id = str(ULID())
    db = get_sqlite()
    db.execute(
        """INSERT INTO segments (segment_id, tenant_id, name, description, base_entity, condition_ast, status)
           VALUES (?,?,?,?,?,?,'draft')""",
        (seg_id, settings.tenant_id, body.name, body.description,
         body.base_entity, json.dumps(body.condition)),
    )
    db.commit()
    return {"segment_id": seg_id, "name": body.name, "status": "draft"}


@app.get("/api/segments")
def list_segments():
    db = get_sqlite()
    rows = db.execute(
        "SELECT * FROM segments WHERE tenant_id = ? ORDER BY created_at DESC",
        (settings.tenant_id,),
    ).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        if d.get("condition_ast") and isinstance(d["condition_ast"], str):
            d["condition_ast"] = json.loads(d["condition_ast"])
        result.append(d)
    return {"items": result}


@app.post("/api/segments/preview")
def preview_segment(body: PreviewRequest):
    from app.models.segment_dsl import ConditionAdapter
    lookup = _build_entity_lookup()
    condition = ConditionAdapter.validate_python(body.condition)
    compiler = SegmentCompiler(lookup)
    compiled = compiler.compile(settings.tenant_id, body.base_entity, condition)
    executor = SegmentExecutor()
    return executor.preview(compiled)


@app.post("/api/segments/suggest")
def suggest_segment(body: SuggestSegmentRequest):
    from app.models.segment_dsl import ConditionAdapter

    ai = AIOrchestrator()
    if not ai.available:
        raise HTTPException(503, "Segment suggestion requires LLM to be enabled. Set LLM_ENABLED=true and ANTHROPIC_API_KEY.")

    lookup = _build_entity_lookup()
    if not lookup:
        raise HTTPException(400, "No entities registered. Upload and profile datasets first.")

    # Load golden queries for few-shot examples
    db = get_sqlite()
    golden_rows = db.execute(
        "SELECT name, description, base_entity, condition_ast FROM golden_queries WHERE tenant_id = ? ORDER BY created_at DESC LIMIT 5",
        (settings.tenant_id,),
    ).fetchall()
    golden_queries = []
    for gr in golden_rows:
        gd = dict(gr)
        if gd.get("condition_ast") and isinstance(gd["condition_ast"], str):
            gd["condition_ast"] = json.loads(gd["condition_ast"])
        golden_queries.append(gd)

    # Call LLM
    result = ai.suggest_segment(body.goal, lookup, golden_queries=golden_queries)

    if "error" in result and "condition" not in result:
        raise HTTPException(422, result.get("error", "LLM failed to generate a valid segment"))

    # Validate the generated DSL
    base_entity = result.get("base_entity", "Customer")
    condition_dict = result.get("condition", {})
    explanation = result.get("explanation", "")

    try:
        condition = ConditionAdapter.validate_python(condition_dict)
    except Exception as e:
        return {
            "status": "validation_error",
            "error": str(e),
            "raw_condition": condition_dict,
            "explanation": explanation,
            "base_entity": base_entity,
        }

    # Preview the suggested segment
    try:
        compiler = SegmentCompiler(lookup)
        compiled = compiler.compile(settings.tenant_id, base_entity, condition)
        executor = SegmentExecutor()
        preview = executor.preview(compiled)
    except Exception as e:
        return {
            "status": "compilation_error",
            "error": str(e),
            "condition": condition_dict,
            "explanation": explanation,
            "base_entity": base_entity,
        }

    return {
        "status": "success",
        "condition": condition_dict,
        "explanation": explanation,
        "base_entity": base_entity,
        "preview": {
            "count": preview.get("count", 0),
            "sample_ids": preview.get("sample_ids", []),
            "sql": preview.get("sql", ""),
        },
    }


@app.post("/api/segments/{segment_id}/materialize")
def materialize_segment(segment_id: str):
    from app.models.segment_dsl import ConditionAdapter
    db = get_sqlite()
    seg = db.execute("SELECT * FROM segments WHERE segment_id = ?", (segment_id,)).fetchone()
    if not seg:
        raise HTTPException(404, "Segment not found")
    seg = dict(seg)

    lookup = _build_entity_lookup()
    ast = json.loads(seg["condition_ast"]) if isinstance(seg["condition_ast"], str) else seg["condition_ast"]
    condition = ConditionAdapter.validate_python(ast)

    compiler = SegmentCompiler(lookup)
    compiled = compiler.compile(settings.tenant_id, seg["base_entity"], condition)

    executor = SegmentExecutor()
    result = executor.materialize(segment_id, compiled)

    db.execute(
        "UPDATE segments SET status = 'active', member_count = ?, updated_at = datetime('now') WHERE segment_id = ?",
        (result["count"], segment_id),
    )
    db.execute(
        """INSERT INTO segment_executions (execution_id, segment_id, tenant_id, compiled_sql, row_count, execution_ms, status)
           VALUES (?,?,?,?,?,?,?)""",
        (str(ULID()), segment_id, settings.tenant_id,
         compiled.sql, result["count"], result["execution_ms"], result["status"]),
    )
    db.commit()

    # Check golden query eligibility
    already_golden = db.execute(
        "SELECT golden_id FROM golden_queries WHERE source_segment_id = ? AND tenant_id = ?",
        (segment_id, settings.tenant_id),
    ).fetchone()
    result["eligible_for_golden"] = result.get("count", 0) > 0 and not already_golden
    return result


@app.get("/api/segments/{segment_id}/sql")
def get_segment_sql(segment_id: str):
    from app.models.segment_dsl import ConditionAdapter
    db = get_sqlite()
    seg = db.execute("SELECT * FROM segments WHERE segment_id = ?", (segment_id,)).fetchone()
    if not seg:
        raise HTTPException(404, "Segment not found")
    seg = dict(seg)
    lookup = _build_entity_lookup()
    ast = json.loads(seg["condition_ast"]) if isinstance(seg["condition_ast"], str) else seg["condition_ast"]
    condition = ConditionAdapter.validate_python(ast)
    compiler = SegmentCompiler(lookup)
    compiled = compiler.compile(settings.tenant_id, seg["base_entity"], condition)
    return {"sql": compiled.sql, "condition_hash": compiled.condition_hash}


@app.get("/api/segments/{segment_id}/members")
def get_members(segment_id: str, limit: int = 100, offset: int = 0):
    executor = SegmentExecutor()
    members = executor.get_members(segment_id, limit, offset)
    return {"members": members, "count": len(members)}


# ──────────────────────────────────────────────────────────
# Golden Queries
# ──────────────────────────────────────────────────────────

@app.post("/api/golden-queries")
def promote_to_golden(body: PromoteGoldenQueryRequest):
    db = get_sqlite()
    seg = db.execute(
        "SELECT * FROM segments WHERE segment_id = ? AND tenant_id = ?",
        (body.segment_id, settings.tenant_id),
    ).fetchone()
    if not seg:
        raise HTTPException(404, "Segment not found")
    seg = dict(seg)

    if seg["status"] != "active":
        raise HTTPException(400, "Only materialized (active) segments can be promoted to golden queries")
    if seg.get("member_count", 0) == 0:
        raise HTTPException(400, "Segment has 0 members; cannot promote empty segment")

    existing = db.execute(
        "SELECT golden_id FROM golden_queries WHERE source_segment_id = ? AND tenant_id = ?",
        (body.segment_id, settings.tenant_id),
    ).fetchone()
    if existing:
        raise HTTPException(409, f"Segment already promoted as golden query {dict(existing)['golden_id']}")

    golden_id = str(ULID())
    name = body.name or f"Golden: {seg['name']}"
    db.execute(
        """INSERT INTO golden_queries
           (golden_id, tenant_id, name, description, base_entity, condition_ast, member_count, source_segment_id)
           VALUES (?,?,?,?,?,?,?,?)""",
        (golden_id, settings.tenant_id, name, body.description,
         seg["base_entity"], seg["condition_ast"], seg.get("member_count", 0),
         body.segment_id),
    )
    db.commit()
    return {"golden_id": golden_id, "name": name, "base_entity": seg["base_entity"]}


@app.get("/api/golden-queries")
def list_golden_queries():
    db = get_sqlite()
    rows = db.execute(
        "SELECT * FROM golden_queries WHERE tenant_id = ? ORDER BY created_at DESC",
        (settings.tenant_id,),
    ).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        if d.get("condition_ast") and isinstance(d["condition_ast"], str):
            d["condition_ast"] = json.loads(d["condition_ast"])
        result.append(d)
    return {"items": result}


@app.delete("/api/golden-queries/{golden_id}")
def delete_golden_query(golden_id: str):
    db = get_sqlite()
    row = db.execute(
        "SELECT golden_id FROM golden_queries WHERE golden_id = ? AND tenant_id = ?",
        (golden_id, settings.tenant_id),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Golden query not found")
    db.execute("DELETE FROM golden_queries WHERE golden_id = ?", (golden_id,))
    db.commit()
    return {"status": "ok", "deleted": golden_id}


# ──────────────────────────────────────────────────────────
# Diagnostics
# ──────────────────────────────────────────────────────────

@app.get("/api/diagnostics")
def diagnostics():
    """Return pipeline config and cache state for observability."""
    return {
        "entity_cache": {
            "version": _entity_version,
            "cached_version": _entity_cache["version"],
            "is_warm": _entity_cache["lookup"] is not None,
            "built_at": _entity_cache["built_at"],
            "entity_count": len(_entity_cache["lookup"]) if _entity_cache["lookup"] else 0,
        },
        "parallelism": {
            "profiler_workers": ProfilerService.MAX_WORKERS,
            "inference_workers": RelationshipInferenceService.MAX_WORKERS,
            "llm_workers": 1,
        },
        "settings": {
            "llm_enabled": settings.llm_enabled,
            "inclusion_threshold": settings.inclusion_threshold,
            "uniqueness_threshold": settings.uniqueness_threshold,
            "name_score_threshold": settings.name_score_threshold,
        },
    }
