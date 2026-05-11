"""
Execute compiled segment SQL against DuckDB.
"""
import time
from app.store.database import get_duckdb
from app.services.segment_compiler import CompiledSegment


class SegmentExecutor:
    def __init__(self):
        self.con = get_duckdb()

    def preview(self, compiled: CompiledSegment, limit: int = 50) -> dict:
        start = time.time()
        try:
            count_sql = f"SELECT COUNT(*) FROM ({compiled.sql}) _seg"
            count = self.con.execute(count_sql).fetchone()[0]

            sample_sql = f"{compiled.sql} LIMIT {limit}"
            sample = self.con.execute(sample_sql).fetchall()

            elapsed_ms = int((time.time() - start) * 1000)
            return {
                "count": count,
                "sample_ids": [str(r[0]) for r in sample],
                "execution_ms": elapsed_ms,
                "sql": compiled.sql,
                "status": "success",
            }
        except Exception as e:
            elapsed_ms = int((time.time() - start) * 1000)
            return {
                "count": 0,
                "sample_ids": [],
                "execution_ms": elapsed_ms,
                "sql": compiled.sql,
                "status": "error",
                "error": str(e),
            }

    def materialize(self, segment_id: str, compiled: CompiledSegment) -> dict:
        safe_id = segment_id.replace("-", "_")
        mat_table = f"mat.segment_{safe_id}"
        start = time.time()

        try:
            self.con.execute("CREATE SCHEMA IF NOT EXISTS mat")
            self.con.execute(f"DROP TABLE IF EXISTS {mat_table}")
            self.con.execute(f"CREATE TABLE {mat_table} AS {compiled.sql}")
            count = self.con.execute(f"SELECT COUNT(*) FROM {mat_table}").fetchone()[0]
            elapsed_ms = int((time.time() - start) * 1000)

            return {
                "segment_id": segment_id,
                "mat_table": mat_table,
                "count": count,
                "execution_ms": elapsed_ms,
                "status": "success",
            }
        except Exception as e:
            elapsed_ms = int((time.time() - start) * 1000)
            return {
                "segment_id": segment_id,
                "count": 0,
                "execution_ms": elapsed_ms,
                "status": "error",
                "error": str(e),
            }

    def get_members(self, segment_id: str, limit: int = 100, offset: int = 0) -> list:
        safe_id = segment_id.replace("-", "_")
        mat_table = f"mat.segment_{safe_id}"
        try:
            rows = self.con.execute(
                f"SELECT entity_id FROM {mat_table} LIMIT ? OFFSET ?",
                [limit, offset],
            ).fetchall()
            return [str(r[0]) for r in rows]
        except Exception:
            return []
