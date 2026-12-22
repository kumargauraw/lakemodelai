"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  X,
  GitCompare,
  History,
  Radar,
  Copy,
  Check,
  AlertTriangle,
  PlusCircle,
  MinusCircle,
  RefreshCw,
  RotateCcw,
  Camera,
  Loader2,
  ShieldAlert,
} from "lucide-react";
import { CompleteCompareResult, ModelSnapshot, ProjectDetail } from "@/lib/types";
import { api } from "@/lib/api";

interface CompleteCompareModalProps {
  project: ProjectDetail;
  onClose: () => void;
  onRestored: () => Promise<void>;
}

const DIALECTS = [
  { id: "databricks", label: "Databricks (Delta)" },
  { id: "snowflake", label: "Snowflake" },
  { id: "bigquery", label: "Google BigQuery" },
  { id: "iceberg", label: "Apache Iceberg" },
  { id: "postgres", label: "PostgreSQL" },
];

export function CompleteCompareModal({ project, onClose, onRestored }: CompleteCompareModalProps) {
  const [tab, setTab] = useState<"compare" | "snapshots" | "drift">("compare");
  const [snapshots, setSnapshots] = useState<ModelSnapshot[]>([]);
  const [baseSnapId, setBaseSnapId] = useState<string>("");
  const [targetSnapId, setTargetSnapId] = useState<string>("current");
  const [dialect, setDialect] = useState<string>((project.target_platform || "databricks").toLowerCase());
  const [targetEnv, setTargetEnv] = useState<string>("dev");
  const [diffResult, setDiffResult] = useState<CompleteCompareResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [copiedSql, setCopiedSql] = useState(false);

  // Snapshot creation
  const [snapLabel, setSnapLabel] = useState("");
  const [snapBusy, setSnapBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  // Drift check
  const [driftCatalog, setDriftCatalog] = useState("dev_silver");
  const [driftSchema, setDriftSchema] = useState(project.domain || "commerce");
  const [driftLayer, setDriftLayer] = useState("SILVER");
  const [driftMode, setDriftMode] = useState<"sandbox" | "live">("sandbox");
  const [driftRes, setDriftRes] = useState<{ mode: string; catalog_schema: string; diff: CompleteCompareResult } | null>(null);

  const loadSnapshots = useCallback(async () => {
    const list = await api.listSnapshots(project.id);
    setSnapshots(list);
    if (list.length > 0 && !baseSnapId) {
      setBaseSnapId(list[0].id);
    }
  }, [project.id, baseSnapId]);

  useEffect(() => {
    loadSnapshots().catch(() => {});
  }, [loadSnapshots]);

  const runCompare = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.compareVersions(project.id, {
        base_snapshot_id: baseSnapId || undefined,
        target_snapshot_id: targetSnapId,
        dialect,
        target_env: targetEnv,
      });
      setDiffResult(res);
    } finally {
      setLoading(false);
    }
  }, [project.id, baseSnapId, targetSnapId, dialect, targetEnv]);

  useEffect(() => {
    if (tab === "compare") {
      runCompare().catch(() => {});
    }
  }, [tab, runCompare]);

  const handleCreateSnapshot = async () => {
    setSnapBusy(true);
    setStatusMsg(null);
    try {
      const created = await api.createSnapshot(project.id, {
        label: snapLabel.trim() || `${project.version_tag} Checkpoint (r${project.revision || 1})`,
      });
      setSnapLabel("");
      await loadSnapshots();
      setBaseSnapId(created.id);
      setStatusMsg(`Saved immutable snapshot "${created.label}"`);
    } finally {
      setSnapBusy(false);
    }
  };

  const handleRestore = async (snap: ModelSnapshot) => {
    if (project.status === "APPROVED") {
      setStatusMsg("Cannot restore an APPROVED model. Click 'APPROVED · Review' → 'Create New Draft Revision' first.");
      return;
    }
    if (!confirm(`Restore current DRAFT workspace to snapshot "${snap.label}"? Unsaved changes will be replaced.`)) {
      return;
    }
    setSnapBusy(true);
    try {
      await api.restoreSnapshot(project.id, snap.id);
      await onRestored();
      setStatusMsg(`Restored model cleanly from "${snap.label}".`);
    } catch (e: any) {
      setStatusMsg(e.message || "Restore failed");
    } finally {
      setSnapBusy(false);
    }
  };

  const handleRunDrift = async () => {
    setLoading(true);
    setDriftRes(null);
    try {
      const res = await api.checkDrift(project.id, {
        catalog_name: driftCatalog,
        schema_name: driftSchema,
        layer: driftLayer,
        mode_override: driftMode,
      });
      setDriftRes(res);
    } finally {
      setLoading(false);
    }
  };

  const handleCopySql = (sql: string) => {
    navigator.clipboard?.writeText(sql);
    setCopiedSql(true);
    setTimeout(() => setCopiedSql(false), 1800);
  };

  const renderDiffBody = (diff: CompleteCompareResult) => (
    <div className="space-y-4">
      {/* KPI Summary Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-950/20 p-2.5">
          <div className="text-[10px] text-emerald-300/80 uppercase font-semibold">Added</div>
          <div className="text-base font-bold text-emerald-300">
            +{diff.summary.added_tables} tbl · +{diff.summary.added_columns} col
          </div>
        </div>
        <div className="rounded-xl border border-amber-500/30 bg-amber-950/20 p-2.5">
          <div className="text-[10px] text-amber-300/80 uppercase font-semibold">Modified</div>
          <div className="text-base font-bold text-amber-300">
            ~{diff.summary.modified_tables} tbl · ~{diff.summary.modified_columns} col
          </div>
        </div>
        <div className="rounded-xl border border-rose-500/30 bg-rose-950/20 p-2.5">
          <div className="text-[10px] text-rose-300/80 uppercase font-semibold">Removed</div>
          <div className="text-base font-bold text-rose-300">
            -{diff.summary.removed_tables} tbl · -{diff.summary.removed_columns} col
          </div>
        </div>
        <div className="rounded-xl border border-sky-500/30 bg-sky-950/20 p-2.5">
          <div className="text-[10px] text-sky-300/80 uppercase font-semibold">FK / Metrics</div>
          <div className="text-base font-bold text-sky-300">
            {diff.summary.relationship_changes} FK · {diff.summary.metric_view_changes} MV
          </div>
        </div>
        <div
          className={`rounded-xl border p-2.5 ${
            diff.summary.breaking_changes > 0
              ? "border-rose-500/60 bg-rose-950/45"
              : "border-emerald-500/30 bg-emerald-950/20"
          }`}
        >
          <div className="text-[10px] uppercase font-semibold text-slate-300">Breaking Risk</div>
          <div
            className={`text-base font-bold flex items-center gap-1 ${
              diff.summary.breaking_changes > 0 ? "text-rose-300" : "text-emerald-300"
            }`}
          >
            {diff.summary.breaking_changes > 0 && <ShieldAlert className="h-4 w-4" />}
            {diff.summary.breaking_changes} Breaking
          </div>
        </div>
      </div>

      {/* Structural Diff Cards */}
      <div className="space-y-2">
        <div className="text-[11px] font-semibold text-slate-300">
          Structural Diff ({diff.base_label} → {diff.target_label})
        </div>
        {diff.changes.length === 0 ? (
          <div className="rounded-xl border border-emerald-500/30 bg-emerald-950/20 p-4 text-emerald-200 text-xs">
            No structural differences detected — baseline and target schemas are 100% aligned!
          </div>
        ) : (
          <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
            {diff.changes.map((ch, idx) => (
              <div
                key={idx}
                className={`rounded-xl border p-3 ${
                  ch.breaking
                    ? "border-rose-500/50 bg-rose-950/20"
                    : ch.action === "ADDED"
                    ? "border-emerald-500/35 bg-emerald-950/15"
                    : "border-amber-500/35 bg-amber-950/15"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    {ch.action === "ADDED" ? (
                      <PlusCircle className="h-3.5 w-3.5 text-emerald-400" />
                    ) : ch.action === "REMOVED" ? (
                      <MinusCircle className="h-3.5 w-3.5 text-rose-400" />
                    ) : (
                      <RefreshCw className="h-3.5 w-3.5 text-amber-400" />
                    )}
                    <span className="font-semibold text-white">{ch.summary}</span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-mono text-slate-300">
                      {ch.layer}
                    </span>
                    {ch.breaking && (
                      <span className="inline-flex items-center gap-1 rounded bg-rose-500/25 border border-rose-400/50 px-1.5 py-0.5 text-[10px] font-bold text-rose-200">
                        <AlertTriangle className="h-2.5 w-2.5" /> BREAKING
                      </span>
                    )}
                  </div>
                </div>
                {ch.column_changes && ch.column_changes.length > 0 && (
                  <div className="mt-2 space-y-1 border-t border-slate-800/80 pt-2 font-mono text-[11px]">
                    {ch.column_changes.map((cc, ci) => (
                      <div key={ci} className="flex items-center justify-between gap-2 text-slate-300">
                        <span>
                          <span
                            className={
                              cc.action === "ADDED"
                                ? "text-emerald-400"
                                : cc.action === "REMOVED"
                                ? "text-rose-400"
                                : "text-amber-300"
                            }
                          >
                            [{cc.action}]
                          </span>{" "}
                          <strong>{cc.column}</strong>: {cc.after}
                        </span>
                        {cc.breaking && (
                          <span className="text-[9.5px] font-bold text-rose-300">BREAKING</span>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Generated ALTER TABLE Migration SQL */}
      <div>
        <div className="flex items-center justify-between mb-1.5">
          <span className="text-[11px] font-semibold text-slate-300">
            Generated Safe ALTER TABLE Migration Script ({diff.dialect.toUpperCase()})
          </span>
          <button
            onClick={() => handleCopySql(diff.migration_sql)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-[11px] text-slate-200 hover:border-indigo-400"
          >
            {copiedSql ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
            {copiedSql ? "Copied SQL" : "Copy Migration SQL"}
          </button>
        </div>
        <pre className="max-h-64 overflow-auto rounded-xl border border-slate-800 bg-[#060911] p-3.5 font-mono text-[11.5px] text-sky-100 leading-relaxed">
          {diff.migration_sql}
        </pre>
      </div>
    </div>
  );

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="w-full max-w-5xl rounded-2xl border border-slate-700 bg-[#0d1424] shadow-2xl overflow-hidden flex flex-col max-h-[92vh]">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-800 px-6 py-4 bg-slate-900">
          <div className="flex items-center gap-2.5">
            <div className="rounded-lg bg-indigo-500/20 border border-indigo-400/40 p-2 text-indigo-300">
              <GitCompare className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white">
                Complete Compare, Version Snapshots &amp; Live Catalog Drift
              </h2>
              <p className="text-xs text-slate-400">
                Erwin-grade structural diffing, breaking-change detection, multi-dialect ALTER TABLE migrations, and point-in-time rollback.
              </p>
            </div>
          </div>
          <button onClick={onClose} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white">
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Sub-tabs */}
        <div className="flex items-center gap-1 border-b border-slate-800 px-6 bg-slate-950/60">
          <button
            onClick={() => setTab("compare")}
            className={`inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
              tab === "compare"
                ? "border-indigo-400 text-indigo-300"
                : "border-transparent text-slate-400 hover:text-slate-200"
            }`}
          >
            <GitCompare className="h-3.5 w-3.5" /> Complete Compare &amp; ALTER Diff
          </button>
          <button
            onClick={() => setTab("snapshots")}
            className={`inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
              tab === "snapshots"
                ? "border-emerald-400 text-emerald-300"
                : "border-transparent text-slate-400 hover:text-slate-200"
            }`}
          >
            <History className="h-3.5 w-3.5" /> Version Snapshots ({snapshots.length})
          </button>
          <button
            onClick={() => setTab("drift")}
            className={`inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
              tab === "drift"
                ? "border-amber-400 text-amber-300"
                : "border-transparent text-slate-400 hover:text-slate-200"
            }`}
          >
            <Radar className="h-3.5 w-3.5" /> Live Unity Catalog Drift
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-6 text-xs space-y-4">
          {statusMsg && (
            <div className="rounded-xl border border-indigo-500/40 bg-indigo-950/30 px-4 py-2.5 text-indigo-200">
              {statusMsg}
            </div>
          )}

          {tab === "compare" && (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 rounded-xl border border-slate-800 bg-slate-950/50 p-3.5">
                <div>
                  <label className="block text-[10.5px] text-slate-400 mb-1">Baseline Snapshot</label>
                  <select
                    value={baseSnapId}
                    onChange={(e) => setBaseSnapId(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
                  >
                    {snapshots.length === 0 && <option value="">Empty Baseline</option>}
                    {snapshots.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.label} (r{s.revision})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-[10.5px] text-slate-400 mb-1">Compare Against</label>
                  <select
                    value={targetSnapId}
                    onChange={(e) => setTargetSnapId(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
                  >
                    <option value="current">
                      Current Workspace ({project.version_tag} · r{project.revision || 1})
                    </option>
                    {snapshots.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.label} (r{s.revision})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-[10.5px] text-slate-400 mb-1">Migration SQL Dialect</label>
                  <select
                    value={dialect}
                    onChange={(e) => setDialect(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
                  >
                    {DIALECTS.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-[10.5px] text-slate-400 mb-1">Target Env</label>
                  <select
                    value={targetEnv}
                    onChange={(e) => setTargetEnv(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white font-mono"
                  >
                    <option value="dev">dev</option>
                    <option value="qa">qa</option>
                    <option value="preprod">preprod</option>
                    <option value="prod">prod</option>
                  </select>
                </div>
              </div>

              {loading && (
                <div className="flex items-center gap-2 text-slate-400 py-6 justify-center">
                  <Loader2 className="h-4 w-4 animate-spin" /> Running structural Complete Compare...
                </div>
              )}
              {!loading && diffResult && renderDiffBody(diffResult)}
            </>
          )}

          {tab === "snapshots" && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-800 bg-slate-950/50 p-3.5">
                <input
                  value={snapLabel}
                  onChange={(e) => setSnapLabel(e.target.value)}
                  placeholder={`Checkpoint label (e.g., ${project.version_tag} Pre-Silver Refactor)`}
                  className="flex-1 min-w-[220px] rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
                />
                <button
                  onClick={handleCreateSnapshot}
                  disabled={snapBusy}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                >
                  <Camera className="h-3.5 w-3.5" /> Save Immutable Snapshot
                </button>
              </div>

              <div className="space-y-2">
                {snapshots.map((s) => (
                  <div
                    key={s.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900/70 p-3.5"
                  >
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-bold text-white">{s.label}</span>
                        <span className="rounded bg-indigo-500/20 border border-indigo-400/30 px-1.5 py-0.5 font-mono text-[10px] text-indigo-200">
                          {s.version_tag} · r{s.revision}
                        </span>
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                            s.status_at_snapshot === "APPROVED"
                              ? "bg-emerald-500/20 text-emerald-300"
                              : "bg-amber-500/20 text-amber-300"
                          }`}
                        >
                          {s.status_at_snapshot}
                        </span>
                      </div>
                      <div className="text-[11px] text-slate-400 mt-1">
                        {s.entity_count} tables · {s.relationship_count} FKs · {s.mapping_count} S2T mappings ·{" "}
                        {s.metric_view_count} Metric Views · by {s.created_by}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        onClick={() => {
                          setBaseSnapId(s.id);
                          setTargetSnapId("current");
                          setTab("compare");
                        }}
                        className="rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-[11px] text-slate-200 hover:border-indigo-400"
                      >
                        Diff vs. Current
                      </button>
                      <button
                        onClick={() => handleRestore(s)}
                        disabled={snapBusy || project.status === "APPROVED"}
                        title={
                          project.status === "APPROVED"
                            ? "Re-open as DRAFT first to restore"
                            : "Restore workspace to this snapshot"
                        }
                        className="inline-flex items-center gap-1 rounded-lg border border-amber-500/40 bg-amber-500/10 px-2.5 py-1.5 text-[11px] font-semibold text-amber-200 hover:bg-amber-500/25 disabled:opacity-40"
                      >
                        <RotateCcw className="h-3 w-3" /> Rollback
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {tab === "drift" && (
            <div className="space-y-4">
              <p className="text-slate-300">
                Compare your modeled schema against a live Databricks Unity Catalog schema (or Sandbox simulator) to detect unmodeled hotfix columns or missing tables and generate reconciliation `ALTER TABLE` SQL.
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 rounded-xl border border-slate-800 bg-slate-950/50 p-3.5">
                <div>
                  <label className="block text-[10.5px] text-slate-400 mb-1">Unity Catalog</label>
                  <input
                    value={driftCatalog}
                    onChange={(e) => setDriftCatalog(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-mono text-xs text-white"
                  />
                </div>
                <div>
                  <label className="block text-[10.5px] text-slate-400 mb-1">Schema</label>
                  <input
                    value={driftSchema}
                    onChange={(e) => setDriftSchema(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-mono text-xs text-white"
                  />
                </div>
                <div>
                  <label className="block text-[10.5px] text-slate-400 mb-1">Layer</label>
                  <select
                    value={driftLayer}
                    onChange={(e) => setDriftLayer(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
                  >
                    <option value="BRONZE">Bronze</option>
                    <option value="BRONZE_HYDRATE">Bronze Hydrate</option>
                    <option value="SILVER">Silver</option>
                    <option value="GOLD">Gold</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[10.5px] text-slate-400 mb-1">Mode</label>
                  <select
                    value={driftMode}
                    onChange={(e) => setDriftMode(e.target.value as any)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
                  >
                    <option value="sandbox">Sandbox Drift Simulator</option>
                    <option value="live">Live Databricks Warehouse</option>
                  </select>
                </div>
              </div>
              <button
                onClick={handleRunDrift}
                disabled={loading}
                className="inline-flex items-center gap-2 rounded-lg bg-amber-600 px-4 py-2 text-xs font-semibold text-white hover:bg-amber-500 disabled:opacity-50"
              >
                {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Radar className="h-3.5 w-3.5" />}
                Scan Unity Catalog for Schema Drift
              </button>
              {driftRes && renderDiffBody(driftRes.diff)}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
