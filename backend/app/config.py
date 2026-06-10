from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://lims:lims@127.0.0.1:5432/lims"
    lims_data_dir: str = "/data/LIMS"
    auto_seed: bool = True
    jwt_secret: str = "lims-dev-secret-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_hours: int = 72
    allow_self_registration: bool = True
    import_preview_rows: int = 10
    sequencing_skip_statuses: list[str] = []
    import_dup_mode: str = "name_only"
    import_commit_chunk_size: int = 200
    import_staging_dir: str = "/tmp/lims_import_staging"
    db_pool_size: int = 5
    db_max_overflow: int = 10
    uvicorn_workers: int = 2
    allow_sqlite_fallback: bool = False


settings = Settings()
