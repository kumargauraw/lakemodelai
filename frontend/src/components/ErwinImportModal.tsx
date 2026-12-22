"use client";

import React, { useState } from "react";
import { Upload, X, FileSpreadsheet, CheckCircle2, ArrowRight, Loader2 } from "lucide-react";
import { api } from "@/lib/api";

interface ErwinImportModalProps {
  activeProjectId: string | null;
  activeProjectName: string | null;
  onClose: () => void;
  onImported: (targetProjectId: string) => Promise<void>;
}

export function ErwinImportModal({
  activeProjectId,
  activeProjectName,
  onClose,
  onImported,
}: ErwinImportModalProps) {
  const hasOpenModel = Boolean(activeProjectId);
  const [importMode, setImportMode] = useState<"new" | "append">("new");
  const [newModelName, setNewModelName] = useState("Erwin Migrated Data Model");
  const [file, setFile] = useState<File | null>(null);
  const [targetLayer, setTargetLayer] = useState("SILVER");
  const [catalogName, setCatalogName] = useState("dev_silver");
  const [schemaName, setSchemaName] = useState("billing_erwin");
  const [loading, setLoading] = useState(false);
  const [report, setReport] = useState<any | null>(null);
  const [error, setError] = useState<string | null>(null);

  const resolveTargetProject = async (fallbackName: string): Promise<string> => {
    if (!hasOpenModel || importMode === "new") {
      const created = await api.createProject({
        name: newModelName.trim() || fallbackName,
        domain: schemaName || "erwin_migrated",
        description: "Migrated from Erwin Data Modeler XML into a governed multi-platform Lakehouse model.",
      });
      return created.id;
    }
    return activeProjectId!;
  };

  const handleUpload = async () => {
    if (!file) return;
    setLoading(true);
    setError(null);
    try {
      const targetId = await resolveTargetProject(file.name.replace(/\.xml$/i, ""));
      const fd = new FormData();
      fd.append("project_id", targetId);
      fd.append("target_layer", targetLayer);
      fd.append("catalog_name", catalogName);
      fd.append("schema_name", schemaName);
      fd.append("file", file);
      const res = await api.importErwinXml(fd);
      setReport(res);
      await onImported(targetId);
    } catch (e: any) {
      setError(e.message || "Erwin XML import failed");
    } finally {
      setLoading(false);
    }
  };

  const handleImportSample = async () => {
    setLoading(true);
    setError(null);
    try {
      const targetId = await resolveTargetProject("Enterprise Customer Billing Mart (Erwin)");
      const res = await api.importSampleErwin(targetId, targetLayer, schemaName);
      setReport(res);
      await onImported(targetId);
    } catch (e: any) {
      setError(e.message || "Sample import failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="w-full max-w-2xl rounded-2xl border border-slate-700 bg-[#0d1424] shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
        <div className="flex items-center justify-between border-b border-slate-800 px-6 py-4 bg-slate-900">
          <div>
            <h2 className="text-base font-bold text-white">
              Import Legacy Erwin Data Modeler XML
            </h2>
            <p className="text-xs text-slate-400">
              Migrate Erwin Logical &amp; Physical entities, PK/FKs, comments &amp; UDPs into a governed Lakehouse model (retargetable across Databricks, Snowflake, BigQuery, Iceberg &amp; PostgreSQL).
            </p>
          </div>
          <button onClick={onClose} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-6 space-y-4 text-xs">
          {/* Target Destination */}
          <div className="rounded-xl border border-slate-700 bg-slate-900/60 p-3.5 space-y-2.5">
            <div className="font-semibold text-slate-200">
              {hasOpenModel
                ? `Target Model Destination (Currently open: "${activeProjectName}")`
                : "Importing into a Brand-New Model"}
            </div>
            {hasOpenModel && (
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => setImportMode("new")}
                  className={`rounded-lg border px-3 py-2 text-left text-[11px] ${
                    importMode === "new"
                      ? "border-emerald-400 bg-emerald-600/20 text-white font-semibold"
                      : "border-slate-700 bg-slate-950 text-slate-300"
                  }`}
                >
                  Create Brand-New Model (Safe Default)
                </button>
                <button
                  type="button"
                  onClick={() => setImportMode("append")}
                  className={`rounded-lg border px-3 py-2 text-left text-[11px] ${
                    importMode === "append"
                      ? "border-indigo-400 bg-indigo-600/20 text-white font-semibold"
                      : "border-slate-700 bg-slate-950 text-slate-300"
                  }`}
                >
                  Append into &quot;{activeProjectName}&quot;
                </button>
              </div>
            )}
            {(!hasOpenModel || importMode === "new") && (
              <input
                value={newModelName}
                onChange={(e) => setNewModelName(e.target.value)}
                placeholder="New Model Name for Erwin Import"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
              />
            )}
          </div>

          {/* 1-Click Executive Demo Sample */}
          <div className="flex items-center justify-between gap-4 rounded-xl border border-emerald-500/30 bg-emerald-950/25 p-4">
            <div>
              <div className="font-semibold text-emerald-200 text-xs">
                1-Click Demo: Enterprise Customer Billing Mart (Oracle Erwin XML)
              </div>
              <div className="text-[11px] text-slate-400 mt-0.5">
                Imports 4 legacy Oracle Erwin tables (`CUST_MSTR`, `BILL_ACCT`, `CUST_INVC`, `PYMT_TXN`) with Logical+Physical names, PK/FKs, PII UDPs, and automatic Delta type conversion.
              </div>
            </div>
            <button
              onClick={handleImportSample}
              disabled={loading}
              className="shrink-0 inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
            >
              {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FileSpreadsheet className="h-3.5 w-3.5" />}
              Import Sample Erwin XML
            </button>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Target Medallion Layer</label>
              <select
                value={targetLayer}
                onChange={(e) => setTargetLayer(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white"
              >
                <option value="SILVER">Silver (Relational)</option>
                <option value="GOLD">Gold (Presentation / Kimball)</option>
              </select>
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Catalog / Database</label>
              <input
                value={catalogName}
                onChange={(e) => setCatalogName(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-xs text-white"
              />
            </div>
            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Target Schema</label>
              <input
                value={schemaName}
                onChange={(e) => setSchemaName(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-xs text-white"
              />
            </div>
          </div>

          {/* Custom File Upload */}
          <div className="rounded-xl border border-dashed border-slate-600 bg-slate-900/50 p-6 text-center">
            <Upload className="mx-auto h-7 w-7 text-indigo-400 mb-2" />
            <div className="text-xs text-slate-300 mb-2">
              Or upload your own Erwin Data Modeler `.xml` export file
            </div>
            <input
              type="file"
              accept=".xml"
              onChange={(e) => setFile(e.target.files?.[0] || null)}
              className="text-xs text-slate-300"
            />
          </div>

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 p-3 text-rose-200">
              {error}
            </div>
          )}

          {report && (
            <div className="rounded-xl border border-slate-700 bg-slate-900/90 p-4 space-y-3">
              <div className="flex items-center gap-2 text-emerald-300 font-semibold">
                <CheckCircle2 className="h-4 w-4" />
                Imported Erwin Model: {report.erwin_model_name} ({report.source_db} → Lakehouse Model)
              </div>
              <div className="grid grid-cols-4 gap-2 text-center">
                {[
                  ["Entities", report.summary.entities_imported],
                  ["Columns", report.summary.columns_imported],
                  ["PK/FK Rels", report.summary.relationships_imported],
                  ["Types Converted", report.summary.types_converted_to_delta],
                ].map(([label, val]) => (
                  <div key={label} className="rounded-lg bg-slate-950 p-2 border border-slate-800">
                    <div className="text-base font-bold text-white">{val}</div>
                    <div className="text-[10px] text-slate-400">{label}</div>
                  </div>
                ))}
              </div>
              {report.type_conversions?.length > 0 && (
                <div>
                  <div className="text-[11px] font-semibold text-slate-300 mb-1.5">
                    Automatic Legacy → Standardized Type Conversions (sample):
                  </div>
                  <div className="max-h-36 overflow-y-auto space-y-1 font-mono text-[11px]">
                    {report.type_conversions.slice(0, 8).map((c: any, idx: number) => (
                      <div key={idx} className="flex items-center justify-between rounded bg-slate-950/80 px-2.5 py-1">
                        <span className="text-slate-300">{c.table}.{c.column}</span>
                        <span className="inline-flex items-center gap-1.5">
                          <span className="text-amber-300">{c.legacy_type}</span>
                          <ArrowRight className="h-3 w-3 text-slate-500" />
                          <span className="text-emerald-300">{c.databricks_type}</span>
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-slate-800 px-6 py-3.5 bg-slate-950/60">
          <button
            onClick={onClose}
            className="rounded-lg border border-slate-700 px-4 py-2 text-xs font-medium text-slate-300 hover:bg-slate-800"
          >
            Done
          </button>
          <button
            onClick={handleUpload}
            disabled={!file || loading}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-40"
          >
            <Upload className="h-3.5 w-3.5" /> Import Uploaded XML
          </button>
        </div>
      </div>
    </div>
  );
}
