export type MedallionLayer =
  | "SOURCE"
  | "BRONZE_RAW"
  | "BRONZE"
  | "BRONZE_HYDRATE"
  | "SILVER"
  | "GOLD";

export interface ColumnDef {
  id: string;
  ordinal: number;
  logical_name: string;
  physical_name: string;
  data_type: string;
  nullable: boolean;
  is_pk: boolean;
  is_fk: boolean;
  is_pii: boolean;
  default_value: string;
  description: string;
  source_path: string;
}

export interface Entity {
  id: string;
  project_id: string;
  layer: MedallionLayer;
  table_kind: string; // TABLE | DIM | FACT | BRIDGE | VIEW
  logical_name: string;
  physical_name: string;
  catalog_name: string;
  schema_name: string;
  description: string;
  source_system: string;
  source_format: string;
  subject_area: string;
  scd_type: string;
  liquid_clustering: string[];
  tags: Record<string, string>;
  pos_x: number;
  pos_y: number;
  columns: ColumnDef[];
}

export interface Relationship {
  id: string;
  project_id: string;
  name: string;
  parent_entity_id: string;
  parent_column: string;
  child_entity_id: string;
  child_column: string;
  cardinality: string;
  rely: boolean;
  description: string;
}

export interface ColumnMapping {
  id: string;
  project_id: string;
  mapping_stage: "RAW_TO_HYDRATE" | "BRONZE_TO_SILVER" | "SILVER_TO_GOLD" | string;
  source_entity_id: string;
  source_column_name: string;
  target_entity_id: string;
  target_column_name: string;
  transformation_rule: string;
  dq_rule: string;
  notes: string;
}

export interface MetricView {
  id: string;
  project_id: string;
  logical_name: string;
  physical_name: string;
  catalog_name: string;
  schema_name: string;
  source_entity_id: string | null;
  description: string;
  dimensions: { name: string; expr: string; comment?: string }[];
  measures: { name: string; expr: string; comment?: string }[];
  joins: { name: string; source: string; on: string }[];
  filters: string[];
  pos_x: number;
  pos_y: number;
}

export interface ProjectSummary {
  id: string;
  name: string;
  slug: string;
  domain: string;
  target_platform?: string;
  description: string;
  source_summary: string;
  status: string;
  version_tag: string;
  revision?: number;
  locked_by?: string;
  locked_at?: string | null;
  is_published: boolean;
  published_slug: string;
  created_by: string;
  entity_count: number;
  mapping_count: number;
  metric_view_count: number;
  updated_at: string;
}

export interface ProjectDetail extends ProjectSummary {
  entities: Entity[];
  relationships: Relationship[];
  mappings: ColumnMapping[];
  metric_views: MetricView[];
}

export interface WorkspaceSettings {
  organization_name: string;
  llm_provider: string;
  llm_model: string;
  llm_api_key_set: boolean;
  llm_base_url: string;
  llm_api_version: string;
  databricks_mode: string;
  databricks_host: string;
  databricks_warehouse_id: string;
  databricks_token_set: boolean;
  databricks_default_env: string;
  standards_version: string;
  standards_min_approvals: number;
  naming_standards: Record<string, any>;
}

export interface StandardsDiffItem {
  section: string;
  action: "ADDED" | "MODIFIED" | "REMOVED";
  key: string;
  before: string;
  after: string;
}

export interface StandardsApproval {
  id: string;
  reviewer_name: string;
  reviewer_role: string;
  decision: "APPROVED" | "REJECTED";
  comment: string;
  created_at: string;
}

export interface StandardsChangeRequest {
  id: string;
  title: string;
  rationale: string;
  proposed_by: string;
  status: "PENDING_REVIEW" | "APPROVED" | "REJECTED" | "CANCELLED";
  min_approvals: number;
  approved_count: number;
  rejected_count: number;
  base_version: string;
  target_version: string;
  diff_summary: StandardsDiffItem[];
  proposed_standards: Record<string, any>;
  approvals: StandardsApproval[];
  created_at: string;
  resolved_at: string | null;
}

export interface LintReport {
  project_id: string;
  overall_score: number;
  total_issues: number;
  entities: {
    entity_id: string;
    physical_name: string;
    layer: string;
    policy: string;
    score: number;
    issues: {
      scope: string;
      target: string;
      severity: string;
      message: string;
      suggestion: string;
    }[];
  }[];
}

export interface AuthMe {
  authenticated: boolean;
  mode: string;
  user_id?: string | null;
  email: string;
  phone?: string;
  organization?: string;
  display_name: string;
  username: string;
  role: string;
  is_admin?: boolean;
  has_obo_token: boolean;
  allow_persona_switcher: boolean;
  auth_gate_enabled?: boolean;
  registered_users_count?: number;
  otp_delivery?: {
    email_smtp: boolean;
    sms_configured: boolean;
    dev_preview_enabled: boolean;
  };
  env: string;
}

export interface OtpRequestResponse {
  challenge_id: string;
  channel: "email" | "phone";
  contact: string;
  purpose: "register" | "login";
  expires_in_seconds: number;
  delivered: boolean;
  delivery_mode: string;
  message: string;
  dev_otp_preview?: string | null;
}

export interface PresencePeer {
  client_id: string;
  user_name: string;
  role: string;
  source: string;
  active_entity_id?: string | null;
  last_seen: string;
}

export interface ModelSnapshot {
  id: string;
  project_id: string;
  version_tag: string;
  revision: number;
  label: string;
  status_at_snapshot: string;
  created_by: string;
  entity_count: number;
  relationship_count: number;
  mapping_count: number;
  metric_view_count: number;
  created_at: string;
}

export interface CompleteCompareResult {
  base_label: string;
  target_label: string;
  dialect: string;
  target_env: string;
  summary: {
    added_tables: number;
    removed_tables: number;
    modified_tables: number;
    added_columns: number;
    removed_columns: number;
    modified_columns: number;
    relationship_changes: number;
    metric_view_changes: number;
    breaking_changes: number;
    total_changes: number;
  };
  changes: {
    category: string;
    action: "ADDED" | "MODIFIED" | "REMOVED";
    breaking: boolean;
    layer: string;
    table: string;
    summary: string;
    property_changes?: { property: string; before: string; after: string }[];
    column_changes?: { action: string; breaking: boolean; column: string; before: string; after: string }[];
  }[];
  migration_sql: string;
}

export interface PlatformConversionItem {
  table: string;
  column: string;
  current_type?: string;
  suggested_type?: string;
  from?: string;
  to?: string;
  layer?: string;
  message?: string;
  reason?: string;
}
