"use client";

import React, { useEffect, useState } from "react";
import {
  X,
  Rocket,
  Download,
  RefreshCw,
  CheckCircle2,
  Terminal,
  Loader2,
  Database,
  Lock,
  Code2,
  Copy,
  Check,
} from "lucide-react";
import { api } from "@/lib/api";

interface DatabricksModalProps {
  projectId: string;
  projectStatus: string;
  targetPlatform?: string;
  onClose: () => void;
  onOpenApproval: () => void;
  onReverseEngineered: () => Promise<void>;
}

const DIALECT_OPTIONS = [
  { id: "databricks", label: "Databricks Unity Catalog (Delta Lake)" },
  { id: "snowflake", label: "Snowflake (Clustering + Tags + Views)" },
  { id: "bigquery", label: "Google BigQuery (Options + Labels)" },
  { id: "iceberg", label: "Apache Iceberg (Spark / Trino v2)" },
  { id: "postgres", label: "PostgreSQL (Relational DDL)" },
];

const STACK_FORMATS = [
  { id: "dbml", label: "DBML (.dbml)", desc: "Standard Database Markup Language for Git & diagram interop" },
  { id: "odcs", label: "ODCS v3 Data Contract (.yaml)", desc: "Linux Foundation Open Data Contract Standard with PII & DQ rules" },
  { id: "dbt", label: "dbt schema.yml (v1.9 Contracts)", desc: "Enforced model contracts, not_null/unique/FK relationship tests" },
  { id: "mermaid", label: "Mermaid ERD (.mmd)", desc: "Paste-ready GitHub, Notion & Confluence entity relationship diagram" },
  { id: "lakeflow_dlt", label: "Lakeflow DLT Pipeline (.sql)", desc: "Starter Databricks Declarative Pipelines SQL with DQ expectations" },
];

export function DatabricksModal({
  projectId,
  projectStatus,
  targetPlatform = "databricks",
  onClose,
  onOpenApproval,
  onReverseEngineered,
}: DatabricksModalProps) {
  const isApproved = projectStatus === "APPROVED";
  const [tab, setTab] = useState<"deploy" | "stack" | "reverse">("deploy");
  const [targetEnv, setTargetEnv] = useState("dev");
  const [dialect, setDialect] = useState((targetPlatform || "databricks").toLowerCase());
  const [mode, setMode] = useState<"sandbox" | "live">("sandbox");
  const [ddlData, setDdlData] = useState<any | null>(null);
  const [deployResult, setDeployResult] = useState<any | null>(null);
  const [loading, setLoading] = useState(false);
  const [copied, setCopied] = useState(false);

  // Modern stack export state
  const [stackFmt, setStackFmt] = useState("dbml");
  const [stackArtifact, setStackArtifact] = useState<{ filename: string; content: string } | null>(null);

  // Reverse engineer state
  const [reCatalog, setReCatalog] = useState("dev_silver");
  const [reSchema, setReSchema] = useState("fulfillment");
  const [reLayer, setReLayer] = useState("SILVER");
  const [reResult, setReResult] = useState<any | null>(null);

  useEffect(() => {
    api.previewDdl(projectId, targetEnv, true, dialect).then(setDdlData).catch(() => {});
  }, [projectId, targetEnv, dialect]);

  useEffect(() => {
    if (tab === "stack") {
      api.previewCodeExport(projectId, stackFmt, targetEnv).then(setStackArtifact).catch(() => {});
    }
  }, [tab, projectId, stackFmt, targetEnv]);

  const handleCopy = (txt: string) => {
    navigator.clipboard?.writeText(txt);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  const handleDeploy = async () => {
    setLoading(true);
    setDeployResult(null);
    try {
      const res = await api.deployToDatabricks({
        project_id: projectId,
        layers: ["BRONZE_RAW", "BRONZE", "BRONZE_HYDRATE", "SILVER", "GOLD"],
        include_metric_views: true,
        target_env: targetEnv,
        mode_override: mode,
      });
      setDeployResult(res);
    } finally {
      setLoading(false);
    }
  };

  const handleReverseEngineer = async () => {
    setLoading(true);
    setReResult(null);
    try {
      const res = await api.reverseEngineerDatabricks({
        project_id: projectId,
        catalog_name: reCatalog,
        schema_name: reSchema,
        layer: reLayer,
        mode_override: mode,
      });
      setReResult(res);
      await onReverseEngineered();
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="w-full max-w-5xl rounded-2xl border border-slate-700 bg-[#0d1424] shadow-2xl overflow-hidden flex flex-col max-h-[92vh]">
        <div className="flex items-center justify-between border-b border-slate-800 px-6 py-4 bg-slate-900">
          <div className="flex items-center gap-2.5">
            <div className="rounded-lg bg-orange-500/20 border border-orange-400/40 p-2 text-orange-300">
              <Database className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white">
                Multi-Platform DDL, Modern Stack Code Exports &amp; Live Deploy
              </h2>
              <p className="text-xs text-slate-400">
                Forward-engineer Databricks, Snowflake, BigQuery, Iceberg &amp; PostgreSQL DDL, export DBML / ODCS / dbt / Lakeflow DLT, or reverse-engineer Unity Catalog.
              </p>
            </div>
          </div>
          <button onClick={onClose} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white">
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Sub-tabs */}
        <div className="flex flex-wrap items-center justify-between border-b border-slate-800 px-6 bg-slate-950/50">
          <div className="flex gap-1">
            <button
              onClick={() => setTab("deploy")}
              className={`px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                tab === "deploy"
                  ? "border-orange-400 text-orange-300"
                  : "border-transparent text-slate-400 hover:text-slate-200"
              }`}
            >
              Multi-Platform DDL &amp; Deploy
            </button>
            <button
              onClick={() => setTab("stack")}
              className={`inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                tab === "stack"
                  ? "border-indigo-400 text-indigo-300"
                  : "border-transparent text-slate-400 hover:text-slate-200"
              }`}
            >
              <Code2 className="h-3.5 w-3.5" /> Stack Exports (DBML · ODCS · dbt · DLT)
            </button>
            <button
              onClick={() => setTab("reverse")}
              className={`px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                tab === "reverse"
                  ? "border-sky-400 text-sky-300"
                  : "border-transparent text-slate-400 hover:text-slate-200"
              }`}
            >
              Reverse Engineer Unity Catalog
            </button>
          </div>
          <div className="flex items-center gap-2 py-1.5 text-[11px]">
            <span className="text-slate-400">Execution Mode:</span>
            <select
              value={mode}
              onChange={(e) => setMode(e.target.value as any)}
              className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-white"
            >
              <option value="sandbox">Dev Sandbox Simulator (Demo Safe)</option>
              <option value="live">Live Databricks SQL Warehouse</option>
            </select>
          </div>
        </div>

        {tab === "deploy" && (
          <div className="flex-1 overflow-y-auto p-6 space-y-4 text-xs">
            {!isApproved && (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-500/40 bg-amber-950/30 p-3.5 text-amber-200">
                <div className="flex items-start gap-2">
                  <Lock className="h-4 w-4 shrink-0 text-amber-400 mt-0.5" />
                  <div>
                    <div className="font-bold">
                      Peer Architect Approval Required (Current Status: {projectStatus})
                    </div>
                    <div className="text-[11px] text-amber-200/80">
                      Preview multi-platform SQL DDL below anytime. Direct Dev Deploy and CI/CD Pack unlock once a peer architect approves the model.
                    </div>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    onClose();
                    onOpenApproval();
                  }}
                  className="shrink-0 rounded-lg bg-amber-500 px-3 py-1.5 text-xs font-bold text-slate-950 hover:bg-amber-400"
                >
                  Open Review &amp; Approval →
                </button>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2.5">
                <select
                  value={dialect}
                  onChange={(e) => setDialect(e.target.value)}
                  className="rounded-lg border border-indigo-500/40 bg-slate-900 px-3 py-1.5 text-xs font-semibold text-indigo-200"
                >
                  {DIALECT_OPTIONS.map((opt) => (
                    <option key={opt.id} value={opt.id}>
                      {opt.label}
                    </option>
                  ))}
                </select>
                <select
                  value={targetEnv}
                  onChange={(e) => setTargetEnv(e.target.value)}
                  className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white font-mono"
                >
                  <option value="dev">dev</option>
                  <option value="qa">qa</option>
                  <option value="preprod">preprod</option>
                  <option value="prod">prod</option>
                </select>
                {ddlData && (
                  <span className="rounded-full bg-emerald-500/15 border border-emerald-500/30 px-2.5 py-0.5 text-[11px] text-emerald-300">
                    {ddlData.statements_count} objects · {ddlData.sqlglot_validated} sqlglot-verified
                  </span>
                )}
                {ddlData && ddlData.type_conversions_count > 0 && (
                  <span
                    className="rounded-full bg-amber-500/15 border border-amber-400/40 px-2.5 py-0.5 text-[11px] text-amber-200"
                    title={`Model targets ${ddlData.model_platform?.toUpperCase()}; ${ddlData.type_conversions_count} physical datatype(s) auto-translated for ${dialect.toUpperCase()} DDL preview.`}
                  >
                    {ddlData.type_conversions_count} types mapped ({ddlData.model_platform?.toUpperCase()} → {dialect.toUpperCase()})
                  </span>
                )}
              </div>

              <div className="flex items-center gap-2">
                {ddlData?.full_script && (
                  <button
                    onClick={() => handleCopy(ddlData.full_script)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200 hover:border-indigo-400"
                  >
                    {copied ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
                    {copied ? "Copied" : "Copy SQL"}
                  </button>
                )}
                {isApproved ? (
                  <a
                    href={api.cicdZipUrl(projectId)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-indigo-400"
                  >
                    <Download className="h-3.5 w-3.5 text-indigo-400" />
                    CI/CD Pack (DAB + SQL)
                  </a>
                ) : (
                  <button
                    type="button"
                    disabled
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-900/50 px-3 py-1.5 text-xs font-medium text-slate-500 cursor-not-allowed"
                    title="Requires peer architect approval"
                  >
                    <Lock className="h-3.5 w-3.5" /> CI/CD Pack
                  </button>
                )}
                {dialect === "databricks" && (
                  <button
                    onClick={handleDeploy}
                    disabled={!isApproved || loading || targetEnv !== "dev"}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-orange-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-orange-500 disabled:opacity-40"
                  >
                    {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Rocket className="h-3.5 w-3.5" />}
                    Deploy to Databricks Dev
                  </button>
                )}
              </div>
            </div>

            {deployResult && (
              <div className="rounded-xl border border-emerald-500/40 bg-emerald-950/25 p-4 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="inline-flex items-center gap-1.5 font-semibold text-emerald-300">
                    <CheckCircle2 className="h-4 w-4" />
                    Deployment {deployResult.status} ({deployResult.mode.toUpperCase()} · {deployResult.target_env.toUpperCase()})
                  </span>
                  <span className="text-[11px] text-slate-400">{deployResult.statements_count} objects applied</span>
                </div>
                <div className="max-h-36 overflow-y-auto rounded-lg bg-slate-950 p-2.5 font-mono text-[11px] space-y-1">
                  {deployResult.logs.map((l: any, i: number) => (
                    <div key={i} className="flex items-center gap-2">
                      <span className="text-emerald-400">[{l.status}]</span>
                      <span className="text-sky-300">{l.kind}</span>
                      <span className="text-slate-200">{l.object}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div>
              <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-300 mb-1.5">
                <Terminal className="h-3.5 w-3.5 text-orange-400" />
                Generated {dialect.toUpperCase()} SQL DDL
              </div>
              <pre className="max-h-[400px] overflow-auto rounded-xl border border-slate-800 bg-[#060911] p-4 font-mono text-[11.5px] leading-relaxed text-sky-100">
                {ddlData?.full_script || "Loading DDL..."}
              </pre>
            </div>
          </div>
        )}

        {tab === "stack" && (
          <div className="flex-1 overflow-y-auto p-6 space-y-4 text-xs">
            <div className="grid grid-cols-1 sm:grid-cols-5 gap-2">
              {STACK_FORMATS.map((f) => (
                <button
                  key={f.id}
                  onClick={() => setStackFmt(f.id)}
                  className={`rounded-xl border p-2.5 text-left transition ${
                    stackFmt === f.id
                      ? "border-indigo-400 bg-indigo-950/50 text-white"
                      : "border-slate-800 bg-slate-950/50 text-slate-300 hover:border-slate-700"
                  }`}
                >
                  <div className="font-bold text-[11.5px]">{f.label}</div>
                  <div className="text-[10px] text-slate-400 mt-0.5 leading-snug">{f.desc}</div>
                </button>
              ))}
            </div>

            <div className="flex items-center justify-between">
              <div className="font-mono text-[11px] text-indigo-300">
                {stackArtifact?.filename || "Generating artifact..."}
              </div>
              <div className="flex items-center gap-2">
                {stackArtifact && (
                  <button
                    onClick={() => handleCopy(stackArtifact.content)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200 hover:border-indigo-400"
                  >
                    {copied ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
                    {copied ? "Copied!" : "Copy Code"}
                  </button>
                )}
                <a
                  href={api.downloadCodeExportUrl(projectId, stackFmt, targetEnv)}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500"
                >
                  <Download className="h-3.5 w-3.5" /> Download File
                </a>
              </div>
            </div>

            <pre className="max-h-[400px] overflow-auto rounded-xl border border-slate-800 bg-[#060911] p-4 font-mono text-[11.5px] leading-relaxed text-emerald-100">
              {stackArtifact?.content || "Loading modern data stack code..."}
            </pre>
          </div>
        )}

        {tab === "reverse" && (
          <div className="flex-1 overflow-y-auto p-6 space-y-4 text-xs">
            <p className="text-slate-300">
              Deep Unity Catalog introspection queries `INFORMATION_SCHEMA.TABLES`, `COLUMNS`, `TABLE_CONSTRAINTS`, `KEY_COLUMN_USAGE`, `TABLE_TAGS`, and `COLUMN_TAGS` to bring live tables, real PK/FK relationships, comments, and PII tags directly onto the visual canvas.
            </p>
            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">Unity Catalog Name</label>
                <input
                  value={reCatalog}
                  onChange={(e) => setReCatalog(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-xs text-white"
                />
              </div>
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">Schema Name</label>
                <input
                  value={reSchema}
                  onChange={(e) => setReSchema(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-xs text-white"
                />
              </div>
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">Import Into Layer</label>
                <select
                  value={reLayer}
                  onChange={(e) => setReLayer(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white"
                >
                  <option value="BRONZE">Bronze (Direct)</option>
                  <option value="BRONZE_HYDRATE">Bronze Hydrate</option>
                  <option value="SILVER">Silver</option>
                  <option value="GOLD">Gold</option>
                </select>
              </div>
            </div>

            <button
              onClick={handleReverseEngineer}
              disabled={loading}
              className="inline-flex items-center gap-2 rounded-lg bg-sky-600 px-4 py-2 text-xs font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
            >
              {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
              Deep Reverse Engineer Unity Catalog Schema
            </button>

            {reResult && (
              <div className="rounded-xl border border-emerald-500/40 bg-emerald-950/25 p-4 text-emerald-200 space-y-1.5">
                <div className="flex items-center gap-2 font-semibold">
                  <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                  Reverse-engineered ({reResult.mode.toUpperCase()}): added {reResult.summary.entities_created} tables &amp;{" "}
                  {reResult.summary.relationships_created} relationships onto the canvas!
                </div>
                {reResult.metadata_depth && (
                  <div className="text-[11px] text-emerald-200/80 font-mono">
                    Discovered: {reResult.metadata_depth.pk_constraints_discovered} PKs ·{" "}
                    {reResult.metadata_depth.fk_constraints_discovered} FKs ·{" "}
                    {reResult.metadata_depth.table_tags_discovered} Table Tags ·{" "}
                    {reResult.metadata_depth.pii_column_tags_discovered} PII Column Tags
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
