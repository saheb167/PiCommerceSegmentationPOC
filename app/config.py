import os
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    duckdb_path: str = "./data/warehouse.duckdb"
    sqlite_path: str = "./data/metadata.db"
    upload_dir: str = "./uploads"
    tenant_id: str = "default"
    llm_provider: str = "anthropic"
    anthropic_api_key: str = ""
    llm_enabled: bool = False

    # Profiling
    sample_size: int = 10000
    top_k: int = 20

    # Relationship inference
    inclusion_threshold: float = 0.90
    uniqueness_threshold: float = 0.95
    name_score_threshold: float = 0.3
    min_matched_rows: int = 10

    class Config:
        env_file = ".env"


settings = Settings()
