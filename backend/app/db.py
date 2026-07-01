from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import settings


def _engine_kwargs() -> dict:
    url = settings.database_url
    if url.startswith("postgresql"):
        return {
            "pool_size": settings.db_pool_size,
            "max_overflow": settings.db_max_overflow,
            "pool_pre_ping": True,
        }
    if url.startswith("sqlite"):
        return {"connect_args": {"timeout": 30}}
    return {}


engine = create_async_engine(settings.database_url, echo=False, **_engine_kwargs())
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        yield session


async def init_db() -> None:
    from app import models  # noqa: F401

    if settings.database_url.startswith("sqlite") and not settings.allow_sqlite_fallback:
        raise RuntimeError(
            "当前配置禁止 SQLite，请设置 DATABASE_URL 为 PostgreSQL（postgresql+asyncpg://...）"
        )

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        if conn.dialect.name == "sqlite":
            await _sqlite_migrate(conn)
        elif conn.dialect.name == "postgresql":
            await _postgres_migrate(conn)


async def _sqlite_migrate(conn) -> None:
    """为已有 SQLite 库补齐新列（无 Alembic 时的轻量迁移）。"""
    import sqlalchemy as sa

    async def _cols(table: str) -> set[str]:
        r = await conn.execute(sa.text(f"PRAGMA table_info({table})"))
        return {row[1] for row in r.fetchall()}

    user_cols = await _cols("users")
    if "is_active" not in user_cols:
        await conn.execute(sa.text("ALTER TABLE users ADD COLUMN is_active INTEGER DEFAULT 1"))
    if "updated_at" not in user_cols:
        await conn.execute(sa.text("ALTER TABLE users ADD COLUMN updated_at DATETIME"))
    # 空字符串邮箱会导致 UNIQUE 冲突，统一为 NULL
    await conn.execute(sa.text("UPDATE users SET email = NULL WHERE email = '' OR trim(email) = ''"))
    imp_cols = await _cols("import_logs")
    if "revoked_at" not in imp_cols:
        await conn.execute(sa.text("ALTER TABLE import_logs ADD COLUMN revoked_at DATETIME"))
    if "revoked_by" not in imp_cols:
        await conn.execute(sa.text("ALTER TABLE import_logs ADD COLUMN revoked_by VARCHAR(36)"))
    for table in ("brms_samples", "zblims_extractions", "dcslims_sequencing_runs", "import_logs"):
        cols = await _cols(table)
        if "submitted_at" not in cols:
            await conn.execute(sa.text(f"ALTER TABLE {table} ADD COLUMN submitted_at DATETIME"))
    await conn.execute(
        sa.text(
            "UPDATE brms_samples SET submitted_at = entered_at WHERE submitted_at IS NULL"
        )
    )
    await conn.execute(
        sa.text(
            "UPDATE zblims_extractions SET submitted_at = entered_at WHERE submitted_at IS NULL"
        )
    )
    await conn.execute(
        sa.text(
            "UPDATE dcslims_sequencing_runs SET submitted_at = entered_at WHERE submitted_at IS NULL"
        )
    )
    for table in ("zblims_extractions", "dcslims_sequencing_runs"):
        cols = await _cols(table)
        if "updated_at" not in cols:
            await conn.execute(sa.text(f"ALTER TABLE {table} ADD COLUMN updated_at DATETIME"))
        await conn.execute(
            sa.text(f"UPDATE {table} SET updated_at = entered_at WHERE updated_at IS NULL")
        )
    await _migrate_zblims_remove_derivative_unique(conn)


async def _postgres_migrate(conn) -> None:
    """PostgreSQL 轻量补列（无 Alembic）。"""
    import sqlalchemy as sa

    async def _has_column(table: str, col: str) -> bool:
        r = await conn.execute(
            sa.text(
                "SELECT 1 FROM information_schema.columns "
                "WHERE table_name = :t AND column_name = :c"
            ),
            {"t": table, "c": col},
        )
        return r.first() is not None

    if not await _has_column("brms_samples", "exclude_from_stats"):
        await conn.execute(
            sa.text(
                "ALTER TABLE brms_samples ADD COLUMN exclude_from_stats BOOLEAN "
                "NOT NULL DEFAULT FALSE"
            )
        )
        await conn.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS ix_brms_samples_exclude_from_stats "
                "ON brms_samples (exclude_from_stats)"
            )
        )
    if not await _has_column("brms_samples", "is_mixed_pool"):
        await conn.execute(
            sa.text(
                "ALTER TABLE brms_samples ADD COLUMN is_mixed_pool BOOLEAN "
                "NOT NULL DEFAULT FALSE"
            )
        )
        await conn.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS ix_brms_samples_is_mixed_pool "
                "ON brms_samples (is_mixed_pool)"
            )
        )


async def _migrate_zblims_remove_derivative_unique(conn) -> None:
    """SQLite 表级 UNIQUE(derivative_code) 无法 DROP INDEX 删除，需重建表以支持混样。"""
    import sqlalchemy as sa

    r = await conn.execute(
        sa.text(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='zblims_extractions'"
        )
    )
    row = r.fetchone()
    if not row or not row[0]:
        return
    ddl: str = row[0]
    if "uq_zblims_derivative_code" not in ddl and "UNIQUE (derivative_code)" not in ddl:
        return

    await conn.execute(sa.text("PRAGMA foreign_keys=OFF"))
    await conn.execute(
        sa.text(
            """
            CREATE TABLE zblims_extractions_new (
                id VARCHAR(36) NOT NULL,
                brms_sample_id VARCHAR(36),
                customer_sample_name VARCHAR(100) NOT NULL,
                sample_code VARCHAR(64),
                derivative_code VARCHAR(64) NOT NULL,
                batch_no VARCHAR(64),
                concentration FLOAT,
                volume FLOAT,
                total_ug FLOAT,
                rin FLOAT,
                ratio_28s_18s FLOAT,
                elution_buffer VARCHAR(64),
                result_note VARCHAR(64),
                link_status VARCHAR(20) NOT NULL,
                project_id VARCHAR(36),
                import_log_id VARCHAR(36),
                entered_at DATETIME NOT NULL,
                raw JSON,
                created_at DATETIME NOT NULL,
                submitted_at DATETIME,
                updated_at DATETIME,
                PRIMARY KEY (id),
                FOREIGN KEY(brms_sample_id) REFERENCES brms_samples (id) ON DELETE SET NULL,
                FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE SET NULL,
                FOREIGN KEY(import_log_id) REFERENCES import_logs (id) ON DELETE SET NULL
            )
            """
        )
    )
    await conn.execute(
        sa.text("INSERT INTO zblims_extractions_new SELECT * FROM zblims_extractions")
    )
    await conn.execute(sa.text("DROP TABLE zblims_extractions"))
    await conn.execute(sa.text("ALTER TABLE zblims_extractions_new RENAME TO zblims_extractions"))
    for idx in (
        "CREATE INDEX IF NOT EXISTS ix_zblims_extractions_brms_sample_id ON zblims_extractions (brms_sample_id)",
        "CREATE INDEX IF NOT EXISTS ix_zblims_extractions_customer_sample_name ON zblims_extractions (customer_sample_name)",
        "CREATE INDEX IF NOT EXISTS ix_zblims_extractions_entered_at ON zblims_extractions (entered_at)",
        "CREATE INDEX IF NOT EXISTS ix_zblims_extractions_import_log_id ON zblims_extractions (import_log_id)",
        "CREATE INDEX IF NOT EXISTS ix_zblims_extractions_project_id ON zblims_extractions (project_id)",
        "CREATE INDEX IF NOT EXISTS ix_zblims_extractions_submitted_at ON zblims_extractions (submitted_at)",
    ):
        await conn.execute(sa.text(idx))
    await conn.execute(sa.text("PRAGMA foreign_keys=ON"))
