from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.db import Base


def _json_type():
    return JSON().with_variant(JSONB(), "postgresql")


class UserProjectGrant(Base):
    """用户对归属项目的操作权限。"""

    __tablename__ = "user_project_grants"
    __table_args__ = (UniqueConstraint("user_id", "project_id", name="uq_user_project"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    can_view: Mapped[bool] = mapped_column(Boolean, default=True)
    can_import: Mapped[bool] = mapped_column(Boolean, default=False)
    can_edit: Mapped[bool] = mapped_column(Boolean, default=False)
    can_delete: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped["User"] = relationship(back_populates="project_grants")
    project: Mapped["Project"] = relationship(back_populates="user_grants")


class Project(Base):
    """实验/送样项目，每次导入批次归属一个项目。"""

    __tablename__ = "projects"
    __table_args__ = (UniqueConstraint("name", name="uq_project_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    color: Mapped[str] = mapped_column(String(16), default="#1a5fb4")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    samples: Mapped[list["BrmsSample"]] = relationship(back_populates="project")
    extractions: Mapped[list["ZblimsExtraction"]] = relationship(back_populates="project")
    sequencing_runs: Mapped[list["DcslimsSequencingRun"]] = relationship(back_populates="project")
    lab_experiments: Mapped[list["LabExperimentRecord"]] = relationship(back_populates="project")
    import_logs: Mapped[list["ImportLog"]] = relationship(back_populates="project")
    user_grants: Mapped[list["UserProjectGrant"]] = relationship(back_populates="project")


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    email: Mapped[str | None] = mapped_column(String(100), unique=True)
    full_name: Mapped[str] = mapped_column(String(100), nullable=False)
    role: Mapped[str] = mapped_column(String(20), default="user", index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    project_grants: Mapped[list["UserProjectGrant"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(64), index=True)
    target_type: Mapped[str | None] = mapped_column(String(32))
    target_id: Mapped[str | None] = mapped_column(String(64))
    detail: Mapped[dict[str, Any] | None] = mapped_column(_json_type())
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class RecordChangeLog(Base):
    """单条业务记录的创建/修改/删除日志（按样本名称聚合展示）。"""

    __tablename__ = "record_change_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    module: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    record_id: Mapped[str] = mapped_column(String(36), index=True)
    sample_name: Mapped[str | None] = mapped_column(String(100), index=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(32), index=True)
    summary: Mapped[str] = mapped_column(String(255))
    detail: Mapped[dict[str, Any] | None] = mapped_column(_json_type())
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    user: Mapped["User | None"] = relationship(foreign_keys=[user_id])


class BrmsSample(Base):
    """BRMS：样本主数据，sample_name 全局唯一。"""

    __tablename__ = "brms_samples"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    sample_name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    sample_kind: Mapped[str] = mapped_column(String(16), default="raw")  # raw | nucleic
    sample_code: Mapped[str | None] = mapped_column(String(64), index=True)
    host_species: Mapped[str | None] = mapped_column(String(100))
    tissue_type: Mapped[str | None] = mapped_column(String(100))
    collection_date: Mapped[str | None] = mapped_column(String(64))
    volume: Mapped[str | None] = mapped_column(String(64))
    container_type: Mapped[str | None] = mapped_column(String(64))
    container_spec: Mapped[str | None] = mapped_column(String(64))
    preservative: Mapped[str | None] = mapped_column(String(128))
    seq_type_planned: Mapped[str | None] = mapped_column(String(64))
    storage_condition: Mapped[str | None] = mapped_column(String(64))
    concentration: Mapped[float | None] = mapped_column(Float)
    a280_a260: Mapped[float | None] = mapped_column(Float)
    a260_a230: Mapped[float | None] = mapped_column(Float)
    rin: Mapped[float | None] = mapped_column(Float)
    region: Mapped[str | None] = mapped_column(String(128))
    habitat: Mapped[str | None] = mapped_column(String(128))
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="registered", index=True)
    source_file: Mapped[str | None] = mapped_column(String(255))
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), index=True
    )
    import_log_id: Mapped[str | None] = mapped_column(
        ForeignKey("import_logs.id", ondelete="SET NULL"), index=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    entered_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    raw: Mapped[dict[str, Any] | None] = mapped_column(_json_type())
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    exclude_from_stats: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    is_mixed_pool: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    project: Mapped["Project | None"] = relationship(back_populates="samples")
    extractions: Mapped[list["ZblimsExtraction"]] = relationship(back_populates="brms_sample")
    sequencing_runs: Mapped[list["DcslimsSequencingRun"]] = relationship(
        back_populates="brms_sample"
    )
    mixed_pool_members: Mapped[list["MixedSampleMember"]] = relationship(
        back_populates="pool_sample",
        foreign_keys="MixedSampleMember.pool_brms_id",
        cascade="all, delete-orphan",
    )
    mixed_as_member: Mapped[list["MixedSampleMember"]] = relationship(
        back_populates="member_sample",
        foreign_keys="MixedSampleMember.member_brms_id",
    )
    lab_experiments: Mapped[list["LabExperimentRecord"]] = relationship(back_populates="brms_sample")


class ZblimsExtraction(Base):
    """ZBLIMS：核酸提取质检，同一样本可有多条。"""

    __tablename__ = "zblims_extractions"
    # 混样提取：同一衍生物编号可对应多条记录（不同客户样本名称）；行级主键为 id

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brms_sample_id: Mapped[str | None] = mapped_column(
        ForeignKey("brms_samples.id", ondelete="SET NULL"), index=True
    )
    customer_sample_name: Mapped[str] = mapped_column(String(100), index=True)
    sample_code: Mapped[str | None] = mapped_column(String(64))
    derivative_code: Mapped[str] = mapped_column(String(64), nullable=False)
    batch_no: Mapped[str | None] = mapped_column(String(64))
    concentration: Mapped[float | None] = mapped_column(Float)
    volume: Mapped[float | None] = mapped_column(Float)
    total_ug: Mapped[float | None] = mapped_column(Float)
    rin: Mapped[float | None] = mapped_column(Float)
    ratio_28s_18s: Mapped[float | None] = mapped_column(Float)
    elution_buffer: Mapped[str | None] = mapped_column(String(64))
    result_note: Mapped[str | None] = mapped_column(String(64))
    link_status: Mapped[str] = mapped_column(String(20), default="linked")  # linked | pending
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), index=True
    )
    import_log_id: Mapped[str | None] = mapped_column(
        ForeignKey("import_logs.id", ondelete="SET NULL"), index=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    entered_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    raw: Mapped[dict[str, Any] | None] = mapped_column(_json_type())
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    project: Mapped["Project | None"] = relationship(back_populates="extractions")
    brms_sample: Mapped["BrmsSample | None"] = relationship(back_populates="extractions")


class DcslimsSequencingRun(Base):
    """DCSLIMS：测序交付，同一样品名称可有多条（加测）。"""

    __tablename__ = "dcslims_sequencing_runs"
    __table_args__ = (UniqueConstraint("run_uid", name="uq_dcslims_run_uid"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    run_uid: Mapped[str] = mapped_column(String(128), nullable=False)
    brms_sample_id: Mapped[str | None] = mapped_column(
        ForeignKey("brms_samples.id", ondelete="SET NULL"), index=True
    )
    sample_name: Mapped[str] = mapped_column(String(100), index=True)
    run_index: Mapped[int | None] = mapped_column(Integer)
    is_retest: Mapped[bool] = mapped_column(Boolean, default=False)
    retest_sample_id: Mapped[str | None] = mapped_column(String(64), index=True)
    retest_status: Mapped[str | None] = mapped_column(String(64))
    production_sample_id: Mapped[str | None] = mapped_column(String(64), index=True)
    data_file_name: Mapped[str | None] = mapped_column(String(255))
    library_code: Mapped[str | None] = mapped_column(String(64))
    barcode: Mapped[str | None] = mapped_column(String(32))
    task_order_no: Mapped[str | None] = mapped_column(String(64))
    delivery_status: Mapped[str | None] = mapped_column(String(32))
    project_code: Mapped[str | None] = mapped_column(String(64))
    project_name: Mapped[str | None] = mapped_column(String(255))
    platform: Mapped[str | None] = mapped_column(String(64))
    seq_type: Mapped[str | None] = mapped_column(String(64))
    q30_percent: Mapped[float | None] = mapped_column(Float)
    raw_data_gb: Mapped[float | None] = mapped_column(Float)
    link_status: Mapped[str] = mapped_column(String(20), default="linked")
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), index=True
    )
    import_log_id: Mapped[str | None] = mapped_column(
        ForeignKey("import_logs.id", ondelete="SET NULL"), index=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    entered_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    raw: Mapped[dict[str, Any] | None] = mapped_column(_json_type())
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    project: Mapped["Project | None"] = relationship(back_populates="sequencing_runs")
    brms_sample: Mapped["BrmsSample | None"] = relationship(back_populates="sequencing_runs")


class ImportLog(Base):
    __tablename__ = "import_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    module: Mapped[str] = mapped_column(String(20), nullable=False)  # BRMS | ZBLIMS | DCSLIMS
    import_type: Mapped[str | None] = mapped_column(String(30))
    file_name: Mapped[str | None] = mapped_column(String(255))
    uploaded_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    success_rows: Mapped[int] = mapped_column(Integer, default=0)
    failed_rows: Mapped[int] = mapped_column(Integer, default=0)
    error_details: Mapped[dict[str, Any] | None] = mapped_column(_json_type())
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), index=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoked_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    project: Mapped["Project | None"] = relationship(back_populates="import_logs")
    uploader: Mapped["User | None"] = relationship(foreign_keys=[uploaded_by])


class SpeciesClassMapping(Base):
    """物种 → 纲（分类）对照表，供首页按纲统计。"""

    __tablename__ = "species_class_mappings"
    __table_args__ = (UniqueConstraint("host_species", name="uq_species_class_host"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    host_species: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    taxonomic_class: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )


class MixedSampleMember(Base):
    """混样池 BRMS 记录 ↔ 组成样本 BRMS 记录。"""

    __tablename__ = "mixed_sample_members"
    __table_args__ = (
        UniqueConstraint("pool_brms_id", "member_brms_id", name="uq_mixed_pool_member"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    pool_brms_id: Mapped[str] = mapped_column(
        ForeignKey("brms_samples.id", ondelete="CASCADE"), index=True
    )
    member_brms_id: Mapped[str] = mapped_column(
        ForeignKey("brms_samples.id", ondelete="CASCADE"), index=True
    )
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    pool_sample: Mapped["BrmsSample"] = relationship(
        back_populates="mixed_pool_members", foreign_keys=[pool_brms_id]
    )
    member_sample: Mapped["BrmsSample"] = relationship(
        back_populates="mixed_as_member", foreign_keys=[member_brms_id]
    )


class LabExperimentRecord(Base):
    """实验管理：病原样本实验流程记录。"""

    __tablename__ = "lab_experiment_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    brms_sample_id: Mapped[str | None] = mapped_column(
        ForeignKey("brms_samples.id", ondelete="SET NULL"), index=True
    )
    experiment_type: Mapped[str | None] = mapped_column(String(64), index=True)
    lab_code: Mapped[str | None] = mapped_column(String(64), index=True)
    storage_location: Mapped[str | None] = mapped_column(String(128))
    lab_sample_name: Mapped[str | None] = mapped_column(String(100), index=True)
    customer_sample_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    topic: Mapped[str | None] = mapped_column(String(255))
    pool_type: Mapped[str | None] = mapped_column(String(32))
    sample_source: Mapped[str | None] = mapped_column(String(64))
    sample_type: Mapped[str | None] = mapped_column(String(64))
    library_date: Mapped[str | None] = mapped_column(String(64))
    sequencing_mode: Mapped[str | None] = mapped_column(String(64))
    task_order: Mapped[str | None] = mapped_column(String(64))
    target_data_gb: Mapped[str | None] = mapped_column(String(64))
    notes: Mapped[str | None] = mapped_column(Text)
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), index=True
    )
    import_log_id: Mapped[str | None] = mapped_column(
        ForeignKey("import_logs.id", ondelete="SET NULL"), index=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    entered_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    raw: Mapped[dict[str, Any] | None] = mapped_column(_json_type())
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    project: Mapped["Project | None"] = relationship(back_populates="lab_experiments")
    brms_sample: Mapped["BrmsSample | None"] = relationship(back_populates="lab_experiments")
