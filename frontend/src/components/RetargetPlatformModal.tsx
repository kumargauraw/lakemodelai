"use client";

import React, { useEffect, useState } from "react";
import { X, ArrowRightLeft, Copy, CheckCircle2, AlertTriangle, Loader2, ShieldCheck } from "lucide-react";
import { PlatformConversionItem, ProjectDetail } from "@/lib/types";
import { api } from "@/lib/api";

interface RetargetPlatformModalProps {
  project: ProjectDetail;
  onClose: () => void;
  onCompleted: (targetProjectId: string) => Promise<void>;
}

const PLATFORMS = [
  { id: "databricks", label: "Databricks Unity Catalog", desc: "Delta Lake · STRING, BIGINT, TIMESTAMP/TIMESTAMP_NTZ, VARIANT" },
  { id: "snowflake", label: "Snowflake Data Cloud", desc: "VARCHAR, NUMBER(38,0), TIMESTAMP_NTZ/LTZ/TZ, VARIANT" },
  { id: "bigquery", label: "Google BigQuery", desc: "STRING, INT64, FLOAT64, BOOL, DATETIME, TIMESTAMP, JSON" },
  { id: "iceberg", label: "Apache Iceberg (Spark/Trino)", desc: "STRING, BIGINT, DOUBLE, TIMESTAMP/TIMESTAMP_NTZ, UUID" },
  { id: "postgres", label: "PostgreSQL", desc: "TEXT, BIGINT, DOUBLE PRECISION, TIMESTAMPTZ/TIMESTAMP, JSONB" },
];

export function RetargetPlatformModal({
  project,
  onClose,
  onCompleted,
}: RetargetPlatformModalProps) {
  const currentPlat = (project.target_platform || "databricks").toLowerCase();
  const [targetPlatform, setTargetPlatform] = useState<string>(
    currentPlat === "databricks" ? "snowflake" : "databricks"
  );
  const [mode, setMode] = useState<"clone" | "in_place">(
    project.status === "APPROVED" ? "clone" : "clone"
  );
  const [newName, setNewName] = useState("");
  const [preview, setPreview] = useState<{
    conversions_count: number;
    conversions: PlatformConversionItem[];
  } | null>(null);
  const [currentAudit, setCurrentAudit] = useState<any | null>(null);
  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [doneMsg, setDoneMsg] = useState<string | null>(null);

  useEffect(() => {
    api.auditPlatformDatatypes(project.id).then(setCurrentAudit).catch(() => {});
  }, [project.id]);

  useEffect(() => {
    setLoading(true);
    setError(null);
    api
      .retargetPlatform(project.id, {
        target_platform: targetPlatform,
        mode,
        dry_run: true,
      })
      .then((res) =>
        setPreview({
          conversions_count: res.conversions_count ?? 0,
          conversions: res.conversions || [],
        })
      )
      .catch((e: any) => setError(e.message || "Preview failed"))
      .finally(() => setLoading(false));
  }, [project.id, targetPlatform, mode]);

  const handleApply = async () => {
    setApplying(true);
    setError(null);
    setDoneMsg(null);
    try {
      const res = await api.retargetPlatform(project.id, {
        target_platform: targetPlatform,
        mode,
        new_model_name: newName.trim() || undefined,
        dry_run: false,
      });
      const nextId = res.project?.id || project.id;
      setDoneMsg(
        mode === "clone"
          ? `Cloned into native ${targetPlatform.toUpperCase()} model "${res.project?.name}" (${res.conversions_count} physical datatypes converted).`
          : `Converted model in-place to ${targetPlatform.toUpperCase()} (${res.conversions_count} physical datatypes converted).`
      );
      await onCompleted(nextId);
    } catch (e: any) {
      setError(e.message || "Platform retarget failed");
    } finally {
      setApplying(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="w-full max-w-3xl rounded-2xl border border-slate-700 bg-[#0d1424] shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
        <div className="flex items-center justify-between border-b border-slate-800 px-6 py-4 bg-slate-900">
          <div className="flex items-center gap-2.5">
            <div className="rounded-lg bg-sky-500/20 border border-sky-400/40 p-2 text-sky-300">
              <ArrowRightLeft className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white">
                Target Platform &amp; Strict Physical Datatype Manager
              </h2>
              <p className="text-xs text-slate-400">
                Erwin-style Target DBMS engine: strictly enforces valid native datatypes per platform and safely retargets or clones models.
              </p>
            </div>
          </div>
          <button onClick={onClose} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-6 space-y-4 text-xs">
          {/* Current Platform Health Banner */}
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-950/60 p-3.5">
            <div>
              <div className="text-[10.5px] uppercase tracking-wider text-slate-400">
                Current Physical Target Platform
              </div>
              <div className="text-sm font-bold text-white mt-0.5 flex items-center gap-2">
                <span className="rounded bg-indigo-500/20 border border-indigo-400/40 px-2 py-0.5 font-mono text-xs text-indigo-200 uppercase">
                  {currentPlat}
                </span>
                {project.name}
              </div>
            </div>
            {currentAudit && (
              <div
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-semibold ${
                  currentAudit.all_valid
                    ? "border-emerald-500/40 bg-emerald-950/35 text-emerald-300"
                    : "border-rose-500/40 bg-rose-950/35 text-rose-300"
                }`}
              >
                {currentAudit.all_valid ? (
                  <>
                    <ShieldCheck className="h-3.5 w-3.5" /> {currentAudit.valid_columns}/{currentAudit.total_columns} Native Types Valid
                  </>
                ) : (
                  <>
                    <AlertTriangle className="h-3.5 w-3.5" /> {currentAudit.invalid_columns} Incompatible Type(s)
                  </>
                )}
              </div>
            )}
          </div>

          {/* Choose Target Platform */}
          <div>
            <label className="block text-[11px] font-semibold text-slate-300 mb-2">
              Select Target Physical Platform
            </label>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {PLATFORMS.map((pl) => (
                <button
                  key={pl.id}
                  type="button"
                  onClick={() => setTargetPlatform(pl.id)}
                  className={`rounded-xl border p-3 text-left transition ${
                    targetPlatform === pl.id
                      ? "border-sky-400 bg-sky-950/40 text-white"
                      : "border-slate-800 bg-slate-900/60 text-slate-300 hover:border-slate-600"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-xs">{pl.label}</span>
                    {pl.id === currentPlat && (
                      <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[9.5px] font-mono text-slate-300">
                        CURRENT
                      </span>
                    )}
                  </div>
                  <div className="text-[10.5px] text-slate-400 mt-0.5">{pl.desc}</div>
                </button>
              ))}
            </div>
          </div>

          {/* Retarget Mode: Clone vs In-Place */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <button
              type="button"
              onClick={() => setMode("clone")}
              className={`rounded-xl border p-3 text-left transition ${
                mode === "clone"
                  ? "border-emerald-400 bg-emerald-950/30 text-white"
                  : "border-slate-800 bg-slate-900/60 text-slate-300"
              }`}
            >
              <div className="font-bold flex items-center gap-1.5">
                <Copy className="h-3.5 w-3.5 text-emerald-400" /> Clone as New Platform Model (Safe Default)
              </div>
              <div className="text-[10.5px] text-slate-400 mt-0.5">
                Leaves &quot;{project.name}&quot; untouched and creates a new DRAFT physical model for {targetPlatform.toUpperCase()}.
              </div>
            </button>
            <button
              type="button"
              disabled={project.status === "APPROVED"}
              onClick={() => setMode("in_place")}
              className={`rounded-xl border p-3 text-left transition disabled:opacity-40 ${
                mode === "in_place"
                  ? "border-amber-400 bg-amber-950/30 text-white"
                  : "border-slate-800 bg-slate-900/60 text-slate-300"
              }`}
            >
              <div className="font-bold flex items-center gap-1.5">
                <ArrowRightLeft className="h-3.5 w-3.5 text-amber-400" /> Convert This Model In-Place
              </div>
              <div className="text-[10.5px] text-slate-400 mt-0.5">
                {project.status === "APPROVED"
                  ? "Disabled on APPROVED models — use Clone or reopen as Draft."
                  : `Updates target platform and converts incompatible physical columns directly in this DRAFT model.`}
              </div>
            </button>
          </div>

          {mode === "clone" && (
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Cloned Model Name (optional)</label>
              <input
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder={`${project.name} (${targetPlatform.toUpperCase()})`}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
              />
            </div>
          )}

          {/* Live Dry-Run Datatype Conversion Preview */}
          <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3.5 space-y-2">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-slate-200">
                Datatype Conversion Preview ({currentPlat.toUpperCase()} → {targetPlatform.toUpperCase()})
              </span>
              {loading ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin text-sky-400" />
              ) : (
                <span className="rounded-full bg-sky-500/15 border border-sky-400/30 px-2.5 py-0.5 font-mono text-[10.5px] text-sky-200">
                  {preview?.conversions_count ?? 0} column(s) will be converted
                </span>
              )}
            </div>

            {preview && preview.conversions.length === 0 ? (
              <div className="text-[11px] text-emerald-300">
                All existing columns are already natively valid for {targetPlatform.toUpperCase()}!
              </div>
            ) : (
              <div className="max-h-44 overflow-y-auto space-y-1 font-mono text-[11px] pr-1">
                {(preview?.conversions || []).slice(0, 25).map((c, idx) => (
                  <div
                    key={idx}
                    className="flex items-center justify-between gap-2 rounded bg-slate-900/90 px-2.5 py-1"
                  >
                    <span className="text-slate-300 truncate">
                      {c.table}.{c.column}
                    </span>
                    <span className="shrink-0 flex items-center gap-1.5">
                      <span className="text-amber-300">{c.current_type || c.from}</span>
                      <span className="text-slate-500">→</span>
                      <span className="text-emerald-300 font-semibold">{c.suggested_type || c.to}</span>
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 p-3 text-rose-200">
              {error}
            </div>
          )}
          {doneMsg && (
            <div className="flex items-center gap-2 rounded-lg border border-emerald-500/40 bg-emerald-950/35 p-3 text-emerald-200">
              <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
              <span>{doneMsg}</span>
            </div>
          )}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-slate-800 px-6 py-3.5 bg-slate-950/60">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-700 px-4 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
          >
            Close
          </button>
          <button
            type="button"
            disabled={applying}
            onClick={handleApply}
            className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
          >
            {applying ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ArrowRightLeft className="h-3.5 w-3.5" />}
            {mode === "clone"
              ? `Clone to ${targetPlatform.toUpperCase()}`
              : `Convert to ${targetPlatform.toUpperCase()}`}
          </button>
        </div>
      </div>
    </div>
  );
}
