from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field


class ColumnOut(BaseModel):
    id: str
    ordinal: int
    logical_name: str
    physical_name: str
    data_type: str
    nullable: bool
    is_pk: bool
    is_fk: bool
    is_pii: bool
    default_value: str
    description: str
    source_path: str


class ColumnIn(BaseModel):
    logical_name: str
    physical_name: str
    data_type: str = "STRING"
    nullable: bool = True
    is_pk: bool = False
    is_fk: bool = False
    is_pii: bool = False
    default_value: str = ""
    description: str = ""
    source_path: str = ""
    ordinal: int | None = None


class EntityOut(BaseModel):
    id: str
    project_id: str
    layer: str
    table_kind: str
    logical_name: str
    physical_name: str
    catalog_name: str
    schema_name: str
    description: str
    source_system: str
    source_format: str
    subject_area: str
    scd_type: str
    liquid_clustering: list[str] = Field(default_factory=list)
    tags: dict[str, str] = Field(default_factory=dict)
    pos_x: float
    pos_y: float
    columns: list[ColumnOut] = Field(default_factory=list)


class EntityIn(BaseModel):
    layer: str = "SILVER"
    table_kind: str = "TABLE"
    logical_name: str
    physical_name: str
    catalog_name: str = "dev_silver"
    schema_name: str = "core"
    description: str = ""
    source_system: str = ""
    source_format: str = ""
    subject_area: str = "General"
    scd_type: str = "NONE"
    liquid_clustering: list[str] = Field(default_factory=list)
    tags: dict[str, str] = Field(default_factory=dict)
    pos_x: float = 0.0
    pos_y: float = 0.0
    columns: list[ColumnIn] = Field(default_factory=list)


class EntityUpdate(BaseModel):
    layer: str | None = None
    table_kind: str | None = None
    logical_name: str | None = None
    physical_name: str | None = None
    catalog_name: str | None = None
    schema_name: str | None = None
    description: str | None = None
    source_system: str | None = None
    source_format: str | None = None
    subject_area: str | None = None
    scd_type: str | None = None
    liquid_clustering: list[str] | None = None
    tags: dict[str, str] | None = None
    pos_x: float | None = None
    pos_y: float | None = None
    columns: list[ColumnIn] | None = None
    expected_revision: int | None = None
    actor_name: str | None = None


class RelationshipOut(BaseModel):
    id: str
    project_id: str
    name: str
    parent_entity_id: str
    parent_column: str
    child_entity_id: str
    child_column: str
    cardinality: str
    rely: bool
    description: str


class RelationshipIn(BaseModel):
    name: str = ""
    parent_entity_id: str
    parent_column: str
    child_entity_id: str
    child_column: str
    cardinality: str = "1:N"
    rely: bool = True
    description: str = ""


class ColumnMappingOut(BaseModel):
    id: str
    project_id: str
    mapping_stage: str
    source_entity_id: str
    source_column_name: str
    target_entity_id: str
    target_column_name: str
    transformation_rule: str
    dq_rule: str
    notes: str


class ColumnMappingIn(BaseModel):
    mapping_stage: str = "BRONZE_TO_SILVER"
    source_entity_id: str
    source_column_name: str
    target_entity_id: str
    target_column_name: str
    transformation_rule: str = "Direct 1:1 mapping"
    dq_rule: str = ""
    notes: str = ""


class MetricViewOut(BaseModel):
    id: str
    project_id: str
    logical_name: str
    physical_name: str
    catalog_name: str
    schema_name: str
    source_entity_id: str | None = None
    description: str
    dimensions: list[dict[str, Any]] = Field(default_factory=list)
    measures: list[dict[str, Any]] = Field(default_factory=list)
    joins: list[dict[str, Any]] = Field(default_factory=list)
    filters: list[str] = Field(default_factory=list)
    pos_x: float
    pos_y: float


class MetricViewIn(BaseModel):
    logical_name: str
    physical_name: str
    catalog_name: str = "dev_gold"
    schema_name: str = "analytics"
    source_entity_id: str | None = None
    description: str = ""
    dimensions: list[dict[str, Any]] = Field(default_factory=list)
    measures: list[dict[str, Any]] = Field(default_factory=list)
    joins: list[dict[str, Any]] = Field(default_factory=list)
    filters: list[str] = Field(default_factory=list)
    pos_x: float = 1200.0
    pos_y: float = 100.0


class ProjectSummary(BaseModel):
    id: str
    name: str
    slug: str
    domain: str
    target_platform: str = "databricks"
    description: str
    source_summary: str
    status: str
    version_tag: str
    revision: int = 1
    locked_by: str = ""
    locked_at: datetime | None = None
    is_published: bool
    published_slug: str
    created_by: str
    entity_count: int = 0
    mapping_count: int = 0
    metric_view_count: int = 0
    updated_at: datetime


class ProjectDetail(ProjectSummary):
    entities: list[EntityOut] = Field(default_factory=list)
    relationships: list[RelationshipOut] = Field(default_factory=list)
    mappings: list[ColumnMappingOut] = Field(default_factory=list)
    metric_views: list[MetricViewOut] = Field(default_factory=list)


class ProjectCreate(BaseModel):
    name: str
    domain: str = "Enterprise"
    target_platform: str = "databricks"
    description: str = ""
    source_summary: str = ""
    created_by: str = "Priya Nair"


class RetargetPlatformIn(BaseModel):
    target_platform: str
    mode: str = "in_place"  # in_place | clone
    new_model_name: str = ""
    dry_run: bool = False
    actor_name: str = ""


class ModelSubmitReviewIn(BaseModel):
    submitted_by: str
    comment: str = ""


class ModelReviewDecisionIn(BaseModel):
    reviewer_name: str
    reviewer_role: str = "Data Architect"
    decision: str  # APPROVED | CHANGES_REQUESTED
    comment: str = ""


class ModelReopenIn(BaseModel):
    actor_name: str
    comment: str = ""


class ModelLockIn(BaseModel):
    actor_name: str = ""
    force: bool = False


class PresenceHeartbeatIn(BaseModel):
    client_id: str
    user_name: str = ""
    role: str = "Data Architect"
    source: str = "studio"
    active_entity_id: str | None = None


class SnapshotCreateIn(BaseModel):
    label: str = ""
    created_by: str = ""


class DriftCheckRequest(BaseModel):
    catalog_name: str = "dev_silver"
    schema_name: str = "commerce"
    layer: str = "SILVER"
    mode_override: str | None = None


class LayoutPatch(BaseModel):
    positions: dict[str, dict[str, float]]  # node_id -> {"x": float, "y": float}


class WorkspaceSettingsOut(BaseModel):
    organization_name: str
    llm_provider: str
    llm_model: str
    llm_api_key_set: bool
    llm_base_url: str
    llm_api_version: str
    databricks_mode: str
    databricks_host: str
    databricks_warehouse_id: str
    databricks_token_set: bool
    databricks_default_env: str
    standards_version: str = "v2.0"
    standards_min_approvals: int = 2
    naming_standards: dict[str, Any]


class StandardsChangeRequestIn(BaseModel):
    title: str
    rationale: str = ""
    proposed_by: str
    proposed_standards: dict[str, Any]


class StandardsReviewIn(BaseModel):
    reviewer_name: str
    reviewer_role: str = "Data Architect"
    decision: str  # APPROVED | REJECTED
    comment: str = ""


class GovernancePolicyUpdate(BaseModel):
    min_approvals: int = Field(ge=2, le=10)


class WorkspaceSettingsUpdate(BaseModel):
    organization_name: str | None = None
    llm_provider: str | None = None
    llm_model: str | None = None
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_api_version: str | None = None
    databricks_mode: str | None = None
    databricks_host: str | None = None
    databricks_warehouse_id: str | None = None
    databricks_token: str | None = None
    databricks_default_env: str | None = None
    naming_standards: dict[str, Any] | None = None


class AiMedallionRequest(BaseModel):
    project_id: str
    scenario_description: str
    source_system: str = "EVENT_HUB_OMS"
    source_format: str = "JSON"  # JSON | XML | SQL | CSV | EXCEL_SPEC | PARQUET | TEXT
    sample_payload: str = ""
    target_domain: str = "commerce"
    include_bronze_raw: bool = True
    include_bronze_hydrate: bool = True
    include_silver: bool = True
    include_gold: bool = True
    include_metric_views: bool = True
    replace_existing: bool = False


class PromoteLayersRequest(BaseModel):
    project_id: str
    source_layer: str = "BRONZE"  # BRONZE | SILVER
    source_entity_ids: list[str] = Field(default_factory=list)  # Empty = all tables in source_layer
    include_silver: bool = True
    include_gold: bool = False
    include_metric_views: bool = False
    scenario_description: str = ""
    target_domain: str = ""


class AiChatRequest(BaseModel):
    project_id: str
    prompt: str


class CoArchitectApplyRequest(BaseModel):
    project_id: str
    operations: list[dict[str, Any]] = Field(default_factory=list)


class DeployRequest(BaseModel):
    project_id: str
    layers: list[str] = Field(default_factory=lambda: ["BRONZE_RAW", "BRONZE", "BRONZE_HYDRATE", "SILVER", "GOLD"])
    include_metric_views: bool = True
    target_env: str = "dev"
    mode_override: str | None = None  # sandbox | live


class ReverseEngineerRequest(BaseModel):
    project_id: str
    catalog_name: str = "dev_silver"
    schema_name: str = "commerce"
    layer: str = "SILVER"
    mode_override: str | None = None
