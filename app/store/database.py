"""
SQLite metadata store + DuckDB analytics engine.
Zero external dependencies.
"""
import sqlite3
import json
import os
import threading
import duckdb
from app.config import settings


# ─── SQLite (metadata) ───

_sqlite_local = threading.local()


def get_sqlite() -> sqlite3.Connection:
    if not hasattr(_sqlite_local, "conn") or _sqlite_local.conn is None:
        os.makedirs(os.path.dirname(settings.sqlite_path), exist_ok=True)
        conn = sqlite3.connect(settings.sqlite_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        _sqlite_local.conn = conn
    return _sqlite_local.conn


def init_metadata_db():
    conn = get_sqlite()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS datasets (
        dataset_id      TEXT PRIMARY KEY,
        tenant_id       TEXT NOT NULL,
        name            TEXT NOT NULL,
        file_path       TEXT NOT NULL,
        table_name      TEXT NOT NULL,
        row_count       INTEGER,
        column_count    INTEGER,
        status          TEXT DEFAULT 'uploaded',
        created_at      TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS column_profiles (
        profile_id      TEXT PRIMARY KEY,
        dataset_id      TEXT NOT NULL REFERENCES datasets(dataset_id),
        tenant_id       TEXT NOT NULL,
        column_name     TEXT NOT NULL,
        data_type       TEXT,
        null_count      INTEGER,
        null_rate       REAL,
        distinct_count  INTEGER,
        distinct_ratio  REAL,
        min_value       TEXT,
        max_value       TEXT,
        sample_values   TEXT,
        top_k_values    TEXT,
        regex_hits      TEXT,
        semantic_type   TEXT,
        semantic_confidence REAL,
        is_pk_candidate INTEGER DEFAULT 0,
        pii_tier        TEXT DEFAULT 'none',
        profiled_at     TEXT DEFAULT (datetime('now')),
        UNIQUE(dataset_id, column_name)
    );

    CREATE TABLE IF NOT EXISTS join_proposals (
        proposal_id         TEXT PRIMARY KEY,
        tenant_id           TEXT NOT NULL,
        child_dataset_id    TEXT NOT NULL,
        child_column        TEXT NOT NULL,
        child_table         TEXT NOT NULL,
        parent_dataset_id   TEXT NOT NULL,
        parent_column       TEXT NOT NULL,
        parent_table        TEXT NOT NULL,
        cardinality         TEXT,
        inclusion_ratio     REAL,
        parent_uniqueness   REAL,
        matched_rows        INTEGER,
        name_score          REAL,
        semantic_match      INTEGER,
        confidence          REAL,
        evidence            TEXT,
        llm_verdict         TEXT,
        status              TEXT DEFAULT 'proposed',
        reviewed_by         TEXT,
        review_reason       TEXT,
        created_at          TEXT DEFAULT (datetime('now')),
        reviewed_at         TEXT
    );

    CREATE TABLE IF NOT EXISTS entity_registry (
        entity_id       TEXT PRIMARY KEY,
        tenant_id       TEXT NOT NULL,
        entity_name     TEXT NOT NULL,
        physical_table  TEXT NOT NULL,
        id_column       TEXT NOT NULL,
        timestamp_column TEXT,
        source_dataset_id TEXT,
        created_at      TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS entity_fields (
        field_id        TEXT PRIMARY KEY,
        entity_id       TEXT NOT NULL REFERENCES entity_registry(entity_id),
        logical_name    TEXT NOT NULL,
        physical_column TEXT NOT NULL,
        data_type       TEXT NOT NULL,
        semantic_type   TEXT,
        pii_tier        TEXT DEFAULT 'none'
    );

    CREATE TABLE IF NOT EXISTS entity_relationships (
        rel_id          TEXT PRIMARY KEY,
        tenant_id       TEXT NOT NULL,
        from_entity_id  TEXT NOT NULL,
        to_entity_id    TEXT NOT NULL,
        name            TEXT NOT NULL,
        cardinality     TEXT NOT NULL,
        join_clause     TEXT NOT NULL,
        proposal_id     TEXT,
        confidence      REAL,
        status          TEXT DEFAULT 'active',
        created_at      TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS segments (
        segment_id      TEXT PRIMARY KEY,
        tenant_id       TEXT NOT NULL,
        name            TEXT NOT NULL,
        description     TEXT DEFAULT '',
        base_entity     TEXT NOT NULL,
        condition_ast   TEXT NOT NULL,
        version         INTEGER DEFAULT 1,
        status          TEXT DEFAULT 'draft',
        member_count    INTEGER,
        created_at      TEXT DEFAULT (datetime('now')),
        updated_at      TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS segment_executions (
        execution_id    TEXT PRIMARY KEY,
        segment_id      TEXT REFERENCES segments(segment_id),
        tenant_id       TEXT NOT NULL,
        compiled_sql    TEXT,
        row_count       INTEGER,
        execution_ms    INTEGER,
        status          TEXT,
        error_message   TEXT,
        executed_at     TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS audit_log (
        audit_id        TEXT PRIMARY KEY,
        tenant_id       TEXT NOT NULL,
        actor           TEXT NOT NULL,
        action          TEXT NOT NULL,
        object_type     TEXT,
        object_id       TEXT,
        details         TEXT,
        occurred_at     TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS golden_queries (
        golden_id         TEXT PRIMARY KEY,
        tenant_id         TEXT NOT NULL,
        name              TEXT NOT NULL,
        description       TEXT DEFAULT '',
        base_entity       TEXT NOT NULL,
        condition_ast     TEXT NOT NULL,
        member_count      INTEGER,
        source_segment_id TEXT REFERENCES segments(segment_id),
        created_at        TEXT DEFAULT (datetime('now'))
    );
    """)
    conn.commit()


# ─── DuckDB (analytics) ───

_duckdb_lock = threading.Lock()
_duckdb_con = None


def get_duckdb() -> duckdb.DuckDBPyConnection:
    global _duckdb_con
    if _duckdb_con is None:
        os.makedirs(os.path.dirname(settings.duckdb_path), exist_ok=True)
        _duckdb_con = duckdb.connect(settings.duckdb_path)
        _duckdb_con.execute("CREATE SCHEMA IF NOT EXISTS raw")
        _duckdb_con.execute("CREATE SCHEMA IF NOT EXISTS mat")
    return _duckdb_con
