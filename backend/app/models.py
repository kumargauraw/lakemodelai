from datetime import datetime, timezone
import uuid
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class WorkspaceSettings(Base):
    __tablename__ = "workspace_settings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default="default")
    organization_name: Mapped[str] = mapped_column(String(200), default="Enterprise Data Architecture")

    # Pluggable BYO-LLM settings
    llm_provider: Mapped[str] = mapped_column(String(50), default="demo")  # demo, openai, anthropic, gemini, azure_foundry, databricks, custom
    llm_model: Mapped[str] = mapped_column(String(120), default="gpt-4.1")
    llm_api_key: Mapped[str] = mapped_column(Text, default="")
    llm_base_url: Mapped[str] = mapped_column(String(400), default="")
    llm_api_version: Mapped[str] = mapped_column(String(60), default="2024-10-21")

    # Databricks Dev settings
    databricks_mode: Mapped[str] = mapped_column(String(30), default="sandbox")  # sandbox | live
    databricks_host: Mapped[str] = mapped_column(String(400), default="")
    databricks_warehouse_id: Mapped[str] = mapped_column(String(120), default="")
    databricks_token: Mapped[str] = mapped_column(Text, default="")
    databricks_default_env: Mapped[str] = mapped_column(String(40), default="dev")

    # Naming Standards JSON + Governance Versioning
    naming_standards_json: Mapped[str] = mapped_column(Text, default="{}")
    standards_version: Mapped[str] = mapped_column(String(40), default="v2.0")
    standards_min_approvals: Mapped[int] = mapped_column(Integer, default=2)
    mcp_connector_token: Mapped[str] = mapped_column(String(120), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class StandardsChangeRequest(Base):
    __tablename__ = "standards_change_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, default="")
    proposed_by: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="PENDING_REVIEW")  # PENDING_REVIEW | APPROVED | REJECTED | CANCELLED
    min_approvals: Mapped[int] = mapped_column(Integer, default=2)
    base_version: Mapped[str] = mapped_column(String(40), default="v2.0")
    target_version: Mapped[str] = mapped_column(String(40), default="")
    proposed_standards_json: Mapped[str] = mapped_column(Text, nullable=False)
    diff_summary_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    approvals: Mapped[list["StandardsApproval"]] = relationship(
        back_populates="change_request", cascade="all, delete-orphan", order_by="StandardsApproval.created_at"
    )


class StandardsApproval(Base):
    __tablename__ = "standards_approvals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    change_request_id: Mapped[str] = mapped_column(
        ForeignKey("standards_change_requests.id", ondelete="CASCADE"), index=True
    )
    reviewer_name: Mapped[str] = mapped_column(String(120), nullable=False)
    reviewer_role: Mapped[str] = mapped_column(String(120), default="Data Architect")
    decision: Mapped[str] = mapped_column(String(20), nullable=False)  # APPROVED | REJECTED
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    change_request: Mapped["StandardsChangeRequest"] = relationship(back_populates="approvals")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    domain: Mapped[str] = mapped_column(String(120), default="Enterprise")
    target_platform: Mapped[str] = mapped_column(String(40), default="databricks")  # databricks | snowflake | bigquery | iceberg | postgres
    description: Mapped[str] = mapped_column(Text, default="")
    source_summary: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(40), default="DRAFT")  # DRAFT | IN_REVIEW | APPROVED
    version_tag: Mapped[str] = mapped_column(String(40), default="v1.0.0")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    locked_by: Mapped[str] = mapped_column(String(120), default="")
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_published: Mapped[bool] = mapped_column(Boolean, default=False)
    published_slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), default="Priya Nair")
    created_by_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    entities: Mapped[list["Entity"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    relationships: Mapped[list["Relationship"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    mappings: Mapped[list["ColumnMapping"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    metric_views: Mapped[list["MetricView"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    deployments: Mapped[list["DeploymentLog"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    reviews: Mapped[list["ModelReview"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="ModelReview.created_at.desc()"
    )
    snapshots: Mapped[list["ModelVersionSnapshot"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="ModelVersionSnapshot.created_at.desc()"
    )


class ModelVersionSnapshot(Base):
    """Immutable point-in-time snapshot of a model for Erwin-style Complete Compare, Diff & Rollback."""

    __tablename__ = "model_version_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_tag: Mapped[str] = mapped_column(String(40), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    label: Mapped[str] = mapped_column(String(200), default="")
    status_at_snapshot: Mapped[str] = mapped_column(String(40), default="APPROVED")
    created_by: Mapped[str] = mapped_column(String(120), default="System")
    entity_count: Mapped[int] = mapped_column(Integer, default=0)
    relationship_count: Mapped[int] = mapped_column(Integer, default=0)
    mapping_count: Mapped[int] = mapped_column(Integer, default=0)
    metric_view_count: Mapped[int] = mapped_column(Integer, default=0)
    snapshot_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    project: Mapped["Project"] = relationship(back_populates="snapshots")


class ModelReview(Base):
    __tablename__ = "model_reviews"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    action: Mapped[str] = mapped_column(String(30), nullable=False)  # SUBMITTED | APPROVED | CHANGES_REQUESTED | REOPENED
    actor_name: Mapped[str] = mapped_column(String(120), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(120), default="Data Architect")
    comment: Mapped[str] = mapped_column(Text, default="")
    compliance_score: Mapped[int] = mapped_column(Integer, default=100)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    project: Mapped["Project"] = relationship(back_populates="reviews")


class Entity(Base):
    __tablename__ = "entities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    layer: Mapped[str] = mapped_column(String(30), nullable=False)  # SOURCE | BRONZE_RAW | BRONZE_HYDRATE | SILVER | GOLD
    table_kind: Mapped[str] = mapped_column(String(30), default="TABLE")  # TABLE | DIM | FACT | BRIDGE | VIEW
    logical_name: Mapped[str] = mapped_column(String(200), nullable=False)
    physical_name: Mapped[str] = mapped_column(String(200), nullable=False)
    catalog_name: Mapped[str] = mapped_column(String(120), default="dev_silver")
    schema_name: Mapped[str] = mapped_column(String(120), default="core")
    description: Mapped[str] = mapped_column(Text, default="")
    source_system: Mapped[str] = mapped_column(String(120), default="")
    source_format: Mapped[str] = mapped_column(String(60), default="")  # JSON | XML | PARQUET | STREAMING | RDBMS
    subject_area: Mapped[str] = mapped_column(String(120), default="General")
    scd_type: Mapped[str] = mapped_column(String(20), default="NONE")  # NONE | SCD1 | SCD2
    liquid_clustering_json: Mapped[str] = mapped_column(Text, default="[]")
    tags_json: Mapped[str] = mapped_column(Text, default="{}")
    pos_x: Mapped[float] = mapped_column(Float, default=0.0)
    pos_y: Mapped[float] = mapped_column(Float, default=0.0)

    project: Mapped["Project"] = relationship(back_populates="entities")
    columns: Mapped[list["ColumnDef"]] = relationship(
        back_populates="entity", cascade="all, delete-orphan", order_by="ColumnDef.ordinal"
    )


class ColumnDef(Base):
    __tablename__ = "columns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), index=True)
    ordinal: Mapped[int] = mapped_column(Integer, default=0)
    logical_name: Mapped[str] = mapped_column(String(200), nullable=False)
    physical_name: Mapped[str] = mapped_column(String(200), nullable=False)
    data_type: Mapped[str] = mapped_column(String(160), nullable=False, default="STRING")
    nullable: Mapped[bool] = mapped_column(Boolean, default=True)
    is_pk: Mapped[bool] = mapped_column(Boolean, default=False)
    is_fk: Mapped[bool] = mapped_column(Boolean, default=False)
    is_pii: Mapped[bool] = mapped_column(Boolean, default=False)
    default_value: Mapped[str] = mapped_column(String(160), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    source_path: Mapped[str] = mapped_column(String(300), default="")  # JSONPath / XPath / Parquet path

    entity: Mapped["Entity"] = relationship(back_populates="columns")


class Relationship(Base):
    __tablename__ = "relationships"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    parent_entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    parent_column: Mapped[str] = mapped_column(String(160), nullable=False)
    child_entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    child_column: Mapped[str] = mapped_column(String(160), nullable=False)
    cardinality: Mapped[str] = mapped_column(String(20), default="1:N")  # 1:1 | 1:N | N:M
    rely: Mapped[bool] = mapped_column(Boolean, default=True)
    description: Mapped[str] = mapped_column(Text, default="")

    project: Mapped["Project"] = relationship(back_populates="relationships")


class ColumnMapping(Base):
    __tablename__ = "column_mappings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    mapping_stage: Mapped[str] = mapped_column(String(40), default="BRONZE_TO_SILVER")  # RAW_TO_HYDRATE | BRONZE_TO_SILVER | SILVER_TO_GOLD
    source_entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    source_column_name: Mapped[str] = mapped_column(String(200), nullable=False)
    target_entity_id: Mapped[str] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    target_column_name: Mapped[str] = mapped_column(String(200), nullable=False)
    transformation_rule: Mapped[str] = mapped_column(Text, default="Direct 1:1 mapping")
    dq_rule: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(Text, default="")

    project: Mapped["Project"] = relationship(back_populates="mappings")


class MetricView(Base):
    __tablename__ = "metric_views"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    logical_name: Mapped[str] = mapped_column(String(200), nullable=False)
    physical_name: Mapped[str] = mapped_column(String(200), nullable=False)
    catalog_name: Mapped[str] = mapped_column(String(120), default="dev_gold")
    schema_name: Mapped[str] = mapped_column(String(120), default="analytics")
    source_entity_id: Mapped[str | None] = mapped_column(ForeignKey("entities.id", ondelete="SET NULL"), nullable=True)
    description: Mapped[str] = mapped_column(Text, default="")
    dimensions_json: Mapped[str] = mapped_column(Text, default="[]")
    measures_json: Mapped[str] = mapped_column(Text, default="[]")
    joins_json: Mapped[str] = mapped_column(Text, default="[]")
    filters_json: Mapped[str] = mapped_column(Text, default="[]")
    pos_x: Mapped[float] = mapped_column(Float, default=1200.0)
    pos_y: Mapped[float] = mapped_column(Float, default=100.0)

    project: Mapped["Project"] = relationship(back_populates="metric_views")


class DeploymentLog(Base):
    __tablename__ = "deployment_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    target_env: Mapped[str] = mapped_column(String(40), default="dev")
    mode: Mapped[str] = mapped_column(String(30), default="sandbox")
    status: Mapped[str] = mapped_column(String(30), default="SUCCESS")
    statements_count: Mapped[int] = mapped_column(Integer, default=0)
    ddl_script: Mapped[str] = mapped_column(Text, default="")
    log_json: Mapped[str] = mapped_column(Text, default="[]")
    executed_by: Mapped[str] = mapped_column(String(120), default="Lead Data Architect")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    project: Mapped["Project"] = relationship(back_populates="deployments")


class UserAccount(Base):
    """Open-source self-service registered user account (Email and/or Phone OTP)."""

    __tablename__ = "user_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str | None] = mapped_column(String(240), unique=True, nullable=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(40), unique=True, nullable=True, index=True)
    organization: Mapped[str] = mapped_column(String(200), default="")
    role: Mapped[str] = mapped_column(String(80), default="Data Architect")
    is_verified: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    sessions: Mapped[list["UserSession"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class OtpChallenge(Base):
    """Short-lived, hashed 6-digit OTP challenge for Email or Phone registration/login."""

    __tablename__ = "otp_challenges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    contact: Mapped[str] = mapped_column(String(240), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(20), nullable=False)  # email | phone
    purpose: Mapped[str] = mapped_column(String(20), nullable=False)  # register | login
    code_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    full_name: Mapped[str] = mapped_column(String(160), default="")
    organization: Mapped[str] = mapped_column(String(200), default="")
    role: Mapped[str] = mapped_column(String(80), default="Data Architect")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class UserSession(Base):
    """Persistent HttpOnly session token for signed-in OTP users."""

    __tablename__ = "user_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("user_accounts.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    user_agent: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    user: Mapped["UserAccount"] = relationship(back_populates="sessions")
