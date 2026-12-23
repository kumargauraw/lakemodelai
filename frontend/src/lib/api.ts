import {
  AuthMe,
  CompleteCompareResult,
  LintReport,
  ModelSnapshot,
  OtpRequestResponse,
  PresencePeer,
  ProjectDetail,
  ProjectSummary,
  StandardsChangeRequest,
  WorkspaceSettings,
} from "./types";

export const API_BASE = process.env.NEXT_PUBLIC_API_URL || "";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    credentials: "include",
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    let msg = `API error ${res.status}`;
    try {
      const err = await res.json();
      msg = err.detail || msg;
    } catch {}
    throw new Error(msg);
  }
  return res.json();
}

export const api = {
  getMe: () => req<AuthMe>("/api/auth/me"),
  registerRequestOtp: (body: { full_name: string; contact: string; organization?: string; role?: string }) =>
    req<OtpRequestResponse>("/api/auth/register/request-otp", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  loginRequestOtp: (body: { contact: string }) =>
    req<OtpRequestResponse>("/api/auth/login/request-otp", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  verifyOtp: (body: { challenge_id: string; contact: string; code: string }) =>
    req<{ authenticated: boolean; mode: string; user: any }>("/api/auth/verify-otp", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  logout: () => req<{ logged_out: boolean }>("/api/auth/logout", { method: "POST" }),
  listProjects: () => req<ProjectSummary[]>("/api/projects"),
  getProject: (id: string) => req<ProjectDetail>(`/api/projects/${id}`),
  getPresence: (projectId: string) =>
    req<{
      project_id: string;
      revision: number;
      locked_by: string;
      locked_at: string | null;
      peers: PresencePeer[];
      recent_events: any[];
    }>(`/api/projects/${projectId}/presence`),
  heartbeatPresence: (
    projectId: string,
    body: { client_id: string; user_name?: string; role?: string; source?: string; active_entity_id?: string | null }
  ) => req<any>(`/api/projects/${projectId}/presence`, { method: "POST", body: JSON.stringify(body) }),
  leavePresence: (projectId: string, clientId: string) =>
    req(`/api/projects/${projectId}/presence/${clientId}`, { method: "DELETE" }),
  lockModel: (projectId: string, body?: { actor_name?: string; force?: boolean }) =>
    req<{ locked: boolean; locked_by: string; locked_at: string; revision: number }>(
      `/api/projects/${projectId}/lock`,
      { method: "POST", body: JSON.stringify(body || {}) }
    ),
  unlockModel: (projectId: string, actorName = "", force = false) =>
    req<{ locked: boolean; locked_by: string; revision: number }>(
      `/api/projects/${projectId}/lock?actor_name=${encodeURIComponent(actorName)}&force=${force}`,
      { method: "DELETE" }
    ),
  listSnapshots: (projectId: string) => req<ModelSnapshot[]>(`/api/projects/${projectId}/snapshots`),
  createSnapshot: (projectId: string, body: { label?: string; created_by?: string }) =>
    req<ModelSnapshot>(`/api/projects/${projectId}/snapshots`, { method: "POST", body: JSON.stringify(body) }),
  compareVersions: (
    projectId: string,
    params?: { base_snapshot_id?: string; target_snapshot_id?: string; dialect?: string; target_env?: string }
  ) => {
    const q = new URLSearchParams();
    if (params?.base_snapshot_id) q.set("base_snapshot_id", params.base_snapshot_id);
    if (params?.target_snapshot_id) q.set("target_snapshot_id", params.target_snapshot_id);
    if (params?.dialect) q.set("dialect", params.dialect);
    if (params?.target_env) q.set("target_env", params.target_env);
    return req<CompleteCompareResult>(`/api/projects/${projectId}/compare?${q.toString()}`);
  },
  restoreSnapshot: (projectId: string, snapshotId: string) =>
    req<{ restored_from: ModelSnapshot; summary: Record<string, number>; project: ProjectDetail }>(
      `/api/projects/${projectId}/snapshots/${snapshotId}/restore`,
      { method: "POST" }
    ),
  eventsUrl: (projectId: string) => `${API_BASE}/api/projects/${projectId}/events`,
  listPlatforms: () => req<{ platforms: any[] }>("/api/projects/platforms"),
  auditPlatformDatatypes: (projectId: string, platform?: string) =>
    req<any>(
      `/api/projects/${projectId}/platform-audit${platform ? `?platform=${encodeURIComponent(platform)}` : ""}`
    ),
  retargetPlatform: (
    projectId: string,
    body: {
      target_platform: string;
      mode?: "in_place" | "clone";
      new_model_name?: string;
      dry_run?: boolean;
      actor_name?: string;
    }
  ) =>
    req<any>(`/api/projects/${projectId}/retarget-platform`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  createProject: (body: {
    name: string;
    domain: string;
    target_platform?: string;
    description: string;
    source_summary?: string;
  }) => req<ProjectDetail>("/api/projects", { method: "POST", body: JSON.stringify(body) }),
  deleteProject: (id: string) => req(`/api/projects/${id}`, { method: "DELETE" }),
  togglePublish: (id: string, isPublished: boolean, status?: string) =>
    req(`/api/projects/${id}/publish?is_published=${isPublished}${status ? `&status=${status}` : ""}`, {
      method: "PATCH",
    }),
  getModelReviews: (projectId: string) => req<any>(`/api/projects/${projectId}/reviews`),
  submitModelForReview: (projectId: string, body: { submitted_by: string; comment: string }) =>
    req<any>(`/api/projects/${projectId}/submit-review`, { method: "POST", body: JSON.stringify(body) }),
  reviewModel: (
    projectId: string,
    body: {
      reviewer_name: string;
      reviewer_role: string;
      decision: "APPROVED" | "CHANGES_REQUESTED";
      comment: string;
    }
  ) => req<any>(`/api/projects/${projectId}/review`, { method: "POST", body: JSON.stringify(body) }),
  reopenModelAsDraft: (projectId: string, body: { actor_name: string; comment: string }) =>
    req<any>(`/api/projects/${projectId}/reopen-draft`, { method: "POST", body: JSON.stringify(body) }),
  saveLayout: (id: string, positions: Record<string, { x: number; y: number }>) =>
    req(`/api/projects/${id}/layout`, { method: "PATCH", body: JSON.stringify({ positions }) }),
  createEntity: (projectId: string, body: any) =>
    req<any>(`/api/projects/${projectId}/entities`, { method: "POST", body: JSON.stringify(body) }),
  updateEntity: (projectId: string, entityId: string, body: any) =>
    req(`/api/projects/${projectId}/entities/${entityId}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteEntity: (projectId: string, entityId: string) =>
    req(`/api/projects/${projectId}/entities/${entityId}`, { method: "DELETE" }),
  createRelationship: (projectId: string, body: any) =>
    req<any>(`/api/projects/${projectId}/relationships`, { method: "POST", body: JSON.stringify(body) }),
  deleteRelationship: (projectId: string, relId: string) =>
    req(`/api/projects/${projectId}/relationships/${relId}`, { method: "DELETE" }),

  getGoldenSamples: () =>
    req<{
      eventhub_orders_json: string;
      eventhub_shipment_xml: string;
      sql_table_script: string;
      sample_csv_data: string;
      sample_spec_csv: string;
    }>("/api/ai/samples"),
  generateMedallion: (body: any, signal?: AbortSignal) =>
    req<{
      engine_used: string;
      warning?: string | null;
      summary: Record<string, number>;
      project: ProjectDetail;
    }>("/api/ai/generate-medallion", {
      method: "POST",
      body: JSON.stringify(body),
      signal,
    }),
  generateFromFile: (fd: FormData, signal?: AbortSignal) =>
    req<{
      engine_used: string;
      warning?: string | null;
      summary: Record<string, number>;
      project: ProjectDetail;
    }>("/api/ai/generate-from-file", {
      method: "POST",
      body: fd,
      signal,
    }),
  promoteLayers: (
    body: {
      project_id: string;
      source_layer: "BRONZE" | "SILVER";
      source_entity_ids?: string[];
      include_silver: boolean;
      include_gold: boolean;
      include_metric_views: boolean;
      scenario_description?: string;
      target_domain?: string;
    },
    signal?: AbortSignal
  ) =>
    req<{
      engine_used: string;
      warning?: string | null;
      promoted_from: string[];
      summary: Record<string, number>;
      project: ProjectDetail;
    }>("/api/ai/promote-layers", {
      method: "POST",
      body: JSON.stringify(body),
      signal,
    }),
  generateFromParquet: (fd: FormData, signal?: AbortSignal) =>
    req<{
      engine_used: string;
      warning?: string | null;
      summary: Record<string, number>;
      project: ProjectDetail;
    }>("/api/ai/generate-from-parquet", {
      method: "POST",
      body: fd,
      signal,
    }),
  lintProject: (projectId: string) => req<LintReport>(`/api/ai/lint/${projectId}`),
  autoStandardize: (projectId: string) =>
    req<{ changes_applied: number; changes: any[]; project: ProjectDetail }>(
      `/api/ai/auto-standardize/${projectId}`,
      { method: "POST" }
    ),
  coArchitectChat: (projectId: string, prompt: string) =>
    req<{ reply: string; engine_used: string }>("/api/ai/co-architect", {
      method: "POST",
      body: JSON.stringify({ project_id: projectId, prompt }),
    }),
  coArchitectPlan: (projectId: string, prompt: string) =>
    req<{
      assistant_message: string;
      operations: any[];
      preview: { action: string; summary: string }[];
      engine_used: string;
      warning?: string | null;
    }>("/api/ai/co-architect/plan", {
      method: "POST",
      body: JSON.stringify({ project_id: projectId, prompt }),
    }),
  coArchitectApply: (projectId: string, operations: any[]) =>
    req<{ applied_count: number; applied_log: string[]; project: ProjectDetail }>(
      "/api/ai/co-architect/apply",
      {
        method: "POST",
        body: JSON.stringify({ project_id: projectId, operations }),
      }
    ),
  enrichEntity: (projectId: string, entityId: string) =>
    req<{ engine_used: string; updated_columns: number; entity: any }>(
      `/api/ai/enrich-entity/${projectId}/${entityId}`,
      { method: "POST" }
    ),
  testLlmConnection: (body?: {
    llm_provider?: string;
    llm_model?: string;
    llm_api_key?: string;
    llm_base_url?: string;
    llm_api_version?: string;
  }) =>
    req<{ ok: boolean; provider: string; model: string; latency_ms: number; message: string }>(
      "/api/settings/test-llm",
      { method: "POST", body: JSON.stringify(body || {}) }
    ),

  importErwinXml: (fd: FormData) =>
    req<any>("/api/imports/erwin-xml", { method: "POST", body: fd }),
  importSampleErwin: (projectId: string, targetLayer = "SILVER", schemaName = "billing_erwin") =>
    req<any>(
      `/api/imports/erwin-sample?project_id=${projectId}&target_layer=${targetLayer}&schema_name=${schemaName}`,
      { method: "POST" }
    ),
  reverseEngineerDatabricks: (body: {
    project_id: string;
    catalog_name: string;
    schema_name: string;
    layer: string;
    mode_override?: string;
  }) => req<any>("/api/imports/databricks-reverse-engineer", { method: "POST", body: JSON.stringify(body) }),

  previewDdl: (projectId: string, targetEnv = "dev", includeMetricViews = true, dialect = "databricks") =>
    req<any>(
      `/api/databricks/ddl/${projectId}?target_env=${targetEnv}&include_metric_views=${includeMetricViews}&dialect=${dialect}`
    ),
  checkDrift: (
    projectId: string,
    body: { catalog_name: string; schema_name: string; layer: string; mode_override?: string }
  ) =>
    req<{ mode: string; catalog_schema: string; layer: string; diff: CompleteCompareResult }>(
      `/api/databricks/drift/${projectId}`,
      { method: "POST", body: JSON.stringify(body) }
    ),
  previewCodeExport: (projectId: string, format: string, targetEnv = "dev") =>
    req<{ project_id: string; format: string; filename: string; mime_type: string; content: string }>(
      `/api/exports/code/${projectId}?format=${encodeURIComponent(format)}&target_env=${encodeURIComponent(targetEnv)}`
    ),
  downloadCodeExportUrl: (projectId: string, format: string, targetEnv = "dev") =>
    `${API_BASE}/api/exports/download/${projectId}/${encodeURIComponent(format)}?target_env=${encodeURIComponent(targetEnv)}`,
  deployToDatabricks: (body: {
    project_id: string;
    layers: string[];
    include_metric_views: boolean;
    target_env: string;
    mode_override?: string;
  }) => req<any>("/api/databricks/deploy", { method: "POST", body: JSON.stringify(body) }),
  listDeployments: (projectId: string) => req<any[]>(`/api/databricks/deployments/${projectId}`),

  getPortal: (slug: string) => req<ProjectDetail>(`/api/exports/portal/${slug}`),
  getSettings: () => req<WorkspaceSettings>("/api/settings"),
  updateSettings: (body: any) =>
    req<WorkspaceSettings>("/api/settings", { method: "PUT", body: JSON.stringify(body) }),
  resetNamingStandards: () =>
    req<WorkspaceSettings>("/api/settings/naming-standards/reset", { method: "POST" }),
  getMcpConfig: () => req<any>("/api/mcp/config"),
  rotateMcpToken: () => req<any>("/api/mcp/rotate-token", { method: "POST" }),

  getActiveStandards: () =>
    req<{
      version: string;
      min_approvals: number;
      pending_change_requests: number;
      standards: Record<string, any>;
    }>("/api/standards/active"),
  listChangeRequests: () => req<StandardsChangeRequest[]>("/api/standards/change-requests"),
  submitChangeRequest: (body: {
    title: string;
    rationale: string;
    proposed_by: string;
    proposed_standards: Record<string, any>;
  }) =>
    req<StandardsChangeRequest>("/api/standards/change-requests", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  reviewChangeRequest: (
    crId: string,
    body: { reviewer_name: string; reviewer_role: string; decision: "APPROVED" | "REJECTED"; comment: string }
  ) =>
    req<{ activated: boolean; active_version: string; change_request: StandardsChangeRequest }>(
      `/api/standards/change-requests/${crId}/review`,
      { method: "POST", body: JSON.stringify(body) }
    ),
  cancelChangeRequest: (crId: string) =>
    req<StandardsChangeRequest>(`/api/standards/change-requests/${crId}/cancel`, {
      method: "POST",
    }),
  updateGovernancePolicy: (minApprovals: number) =>
    req<{ min_approvals: number; message: string }>("/api/standards/governance-policy", {
      method: "PUT",
      body: JSON.stringify({ min_approvals: minApprovals }),
    }),
  importGlossaryCsv: (fd: FormData) =>
    req<{ count: number; abbreviations: Record<string, string> }>("/api/standards/import-glossary-csv", {
      method: "POST",
      body: fd,
    }),

  excelS2tUrl: (projectId: string) => `${API_BASE}/api/exports/s2t-excel/${projectId}`,
  wordArchUrl: (projectId: string) => `${API_BASE}/api/exports/architecture-word/${projectId}`,
  cicdZipUrl: (projectId: string) => `${API_BASE}/api/databricks/cicd-pack/${projectId}`,
};
