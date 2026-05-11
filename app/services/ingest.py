"""
CSV ingestion into DuckDB raw schema.
"""
import os
from ulid import ULID
from app.store.database import get_duckdb


class IngestService:
    def __init__(self):
        self.con = get_duckdb()

    def ingest_csv(self, file_path: str, dataset_name: str, tenant_id: str) -> dict:
        dataset_id = str(ULID())
        safe_name = dataset_name.replace("-", "_").replace(" ", "_").lower()
        table_name = f"raw.{tenant_id}_{safe_name}"

        self.con.execute("CREATE SCHEMA IF NOT EXISTS raw")
        self.con.execute(f"DROP TABLE IF EXISTS {table_name}")
        self.con.execute(f"""
            CREATE TABLE {table_name} AS
            SELECT '{tenant_id}' AS tenant_id, *
            FROM read_csv_auto('{file_path}', header=true, sample_size=10000)
        """)

        row_count = self.con.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
        columns_raw = self.con.execute(f"DESCRIBE {table_name}").fetchall()
        columns = [
            {"name": c[0], "type": c[1]}
            for c in columns_raw
            if c[0] != "tenant_id"
        ]

        return {
            "dataset_id": dataset_id,
            "table_name": table_name,
            "row_count": row_count,
            "columns": columns,
        }
