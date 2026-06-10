from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite+aiosqlite:////data/LIMS/backend/lims.db"
    lims_data_dir: str = "/data/LIMS"
    auto_seed: bool = True
    jwt_secret: str = "lims-dev-secret-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_hours: int = 72
    allow_self_registration: bool = True
    import_preview_rows: int = 10
    sequencing_skip_statuses: list[str] = []  # 空=导入全部状态（含终止、加测）


settings = Settings()
