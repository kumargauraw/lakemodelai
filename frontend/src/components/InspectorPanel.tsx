"use client";

import React, { useState, useEffect, useRef } from "react";
import { X, Plus, Trash2, Save, Key, Link2, ShieldAlert, CheckCircle2, AlertTriangle, Sparkles, Loader2 } from "lucide-react";
import { ColumnDef, Entity, LintReport, ProjectDetail } from "@/lib/types";
import { api } from "@/lib/api";

interface InspectorPanelProps {
  project: ProjectDetail;
  entity: Entity;
  focusedColumnName?: string | null;
  lintReport: LintReport | null;
  onClose: () => void;
  onUpdated: () => Promise<void>;
}

const PLATFORM_COMMON_TYPES: Record<string, string[]> = {
  databricks: ["STRING", "BIGINT", "INT", "DOUBLE", "DECIMAL(18,2)", "BOOLEAN", "DATE", "TIMESTAMP", "TIMESTAMP_NTZ", "VARIANT", "BINARY", "ARRAY<STRING>"],
  snowflake: ["VARCHAR", "NUMBER(38,0)", "INTEGER", "FLOAT", "DECIMAL(18,2)", "BOOLEAN", "DATE", "TIMESTAMP_NTZ", "TIMESTAMP_LTZ", "TIMESTAMP_TZ", "VARIANT", "OBJECT", "ARRAY", "BINARY"],
  bigquery: ["STRING", "INT64", "FLOAT64", "NUMERIC", "BIGNUMERIC", "BOOL", "DATE", "DATETIME", "TIMESTAMP", "JSON", "BYTES", "ARRAY<STRING>"],
  iceberg: ["STRING", "BIGINT", "INT", "DOUBLE", "DECIMAL(18,2)", "BOOLEAN", "DATE", "TIMESTAMP", "TIMESTAMP_NTZ", "TIMESTAMPTZ", "BINARY", "UUID"],
  postgres: ["TEXT", "VARCHAR(255)", "BIGINT", "INTEGER", "DOUBLE PRECISION", "NUMERIC(18,2)", "BOOLEAN", "DATE", "TIMESTAMP", "TIMESTAMPTZ", "JSONB", "BYTEA", "UUID"],
};

export function InspectorPanel({
  project,
  entity,
  focusedColumnName,
  lintReport,
  onClose,
  onUpdated,
}: InspectorPanelProps) {
  const colRefs = useRef<Record<string, HTMLDivElement | null>>({});
  const targetPlatform = (project.target_platform || "databricks").toLowerCase();
  const nativeTypes = PLATFORM_COMMON_TYPES[targetPlatform] || PLATFORM_COMMON_TYPES.databricks;
  const [logicalName, setLogicalName] = useState(entity.logical_name);
  const [physicalName, setPhysicalName] = useState(entity.physical_name);
  const [catalogName, setCatalogName] = useState(entity.catalog_name);
  const [schemaName, setSchemaName] = useState(entity.schema_name);
  const [description, setDescription] = useState(entity.description);
  const [scdType, setScdType] = useState(entity.scd_type);
  const [clustering, setClustering] = useState(entity.liquid_clustering.join(", "));
  const [columns, setColumns] = useState<ColumnDef[]>(entity.columns);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [enriching, setEnriching] = useState(false);
  const [enrichNotice, setEnrichNotice] = useState<string | null>(null);

  useEffect(() => {
    setLogicalName(entity.logical_name);
    setPhysicalName(entity.physical_name);
    setCatalogName(entity.catalog_name);
    setSchemaName(entity.schema_name);
    setDescription(entity.description);
    setScdType(entity.scd_type);
    setClustering(entity.liquid_clustering.join(", "));
    setColumns(entity.columns);
    setEnrichNotice(null);
    setSaveError(null);
  }, [entity]);

  useEffect(() => {
    if (!focusedColumnName) return;
    const el = colRefs.current[focusedColumnName.toLowerCase()];
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }, [focusedColumnName, entity.id]);

  const handleAiEnrich = async () => {
    setEnriching(true);
    setEnrichNotice(null);
    try {
      const res = await api.enrichEntity(project.id, entity.id);
      setEnrichNotice(`Enriched ${res.updated_columns} columns via ${res.engine_used}.`);
      await onUpdated();
    } finally {
      setEnriching(false);
    }
  };

  const entityLint = lintReport?.entities.find((e) => e.entity_id === entity.id);
  const upstreamMappings = project.mappings.filter((m) => m.target_entity_id === entity.id);

  const handleSave = async () => {
    setSaving(true);
    setSaveError(null);
    try {
      await api.updateEntity(project.id, entity.id, {
        logical_name: logicalName,
        physical_name: physicalName,
        catalog_name: catalogName,
        schema_name: schemaName,
        description,
        scd_type: scdType,
        liquid_clustering: clustering
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        columns: columns.map((c, idx) => ({
          ordinal: idx,
          logical_name: c.logical_name,
          physical_name: c.physical_name,
          data_type: c.data_type,
          nullable: c.nullable,
          is_pk: c.is_pk,
          is_fk: c.is_fk,
          is_pii: c.is_pii,
          default_value: c.default_value,
          description: c.description,
          source_path: c.source_path,
        })),
      });
      await onUpdated();
    } catch (e: any) {
      setSaveError(e.message || "Failed to save table changes");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    if (!confirm(`Delete table "${entity.physical_name}" and all its columns from this model?`)) {
      return;
    }
    await api.deleteEntity(project.id, entity.id);
    onClose();
    await onUpdated();
  };

  const addColumn = () => {
    setColumns([
      ...columns,
      {
        id: `tmp-${Date.now()}`,
        ordinal: columns.length,
        logical_name: "New Attribute",
        physical_name: "new_attr_cd",
        data_type: nativeTypes[0] || "STRING",
        nullable: true,
        is_pk: false,
        is_fk: false,
        is_pii: false,
        default_value: "",
        description: "",
        source_path: "",
      },
    ]);
  };

  return (
    <aside className="flex h-full w-[420px] shrink-0 flex-col border-l border-slate-800 bg-[#0d1424] text-slate-200">
      <div className="flex items-center justify-between border-b border-slate-800 px-4 py-3">
        <div>
          <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-indigo-400">
            <span>{entity.layer} · {entity.table_kind}</span>
            <span className="rounded bg-sky-500/15 border border-sky-400/30 px-1.5 py-0.2 font-mono text-[9.5px] text-sky-300">
              {targetPlatform}
            </span>
          </div>
          <h3 className="text-sm font-bold text-white truncate max-w-[300px]">
            {entity.physical_name}
          </h3>
        </div>
        <button
          onClick={onClose}
          className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-4 text-xs">
        {/* 1-Click AI Auto-Document & PII Enrich */}
        <div className="flex items-center justify-between gap-2 rounded-lg border border-violet-500/35 bg-violet-950/25 px-3 py-2">
          <div className="text-[11px] text-violet-200">
            <strong>AI Metadata Enrich</strong>
            <div className="text-[10px] text-violet-300/75">
              Auto-fill descriptions, logical names & PII tags
            </div>
          </div>
          <button
            onClick={handleAiEnrich}
            disabled={enriching}
            className="shrink-0 inline-flex items-center gap-1.5 rounded-lg bg-violet-600 px-2.5 py-1.5 text-[11px] font-semibold text-white hover:bg-violet-500 disabled:opacity-50"
          >
            {enriching ? <Loader2 className="h-3 w-3 animate-spin" /> : <Sparkles className="h-3 w-3" />}
            {enriching ? "Enriching..." : "Auto-Document"}
          </button>
        </div>

        {saveError && (
          <div className="rounded-lg border border-rose-500/50 bg-rose-950/45 px-3 py-2 text-[11px] text-rose-200">
            <div className="font-bold text-rose-300 mb-0.5">Strict Platform Datatype Validation</div>
            {saveError}
          </div>
        )}

        <datalist id="platform-native-types">
          {nativeTypes.map((t) => (
            <option key={t} value={t} />
          ))}
        </datalist>

        {enrichNotice && (
          <div className="rounded-lg border border-emerald-500/40 bg-emerald-950/30 px-3 py-1.5 text-[11px] text-emerald-200">
            {enrichNotice}
          </div>
        )}

        {/* Compliance Status */}
        {entityLint && (
          <div
            className={`rounded-lg border p-3 ${
              entityLint.issues.length === 0
                ? "border-emerald-500/30 bg-emerald-950/30"
                : "border-amber-500/40 bg-amber-950/30"
            }`}
          >
            <div className="flex items-center justify-between mb-1">
              <span className="inline-flex items-center gap-1.5 font-semibold text-slate-100">
                {entityLint.issues.length === 0 ? (
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                ) : (
                  <AlertTriangle className="h-3.5 w-3.5 text-amber-400" />
                )}
                {entityLint.policy}
              </span>
              <span className="font-bold text-emerald-300">{entityLint.score}%</span>
            </div>
            {entityLint.issues.slice(0, 3).map((iss, i) => (
              <div key={i} className="mt-1 text-[11px] text-amber-200/90">
                • <span className="font-mono">{iss.target}</span>: {iss.message} →{" "}
                <span className="font-mono text-emerald-300">{iss.suggestion}</span>
              </div>
            ))}
          </div>
        )}

        {/* Table Metadata */}
        <div className="grid grid-cols-2 gap-2.5">
          <div>
            <label className="block text-[10.5px] text-slate-400 mb-1">Logical Name</label>
            <input
              value={logicalName}
              onChange={(e) => setLogicalName(e.target.value)}
              className="w-full rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="block text-[10.5px] text-slate-400 mb-1">Physical Name</label>
            <input
              value={physicalName}
              onChange={(e) => setPhysicalName(e.target.value)}
              className="w-full rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-mono text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="block text-[10.5px] text-slate-400 mb-1">Catalog / Database</label>
            <input
              value={catalogName}
              onChange={(e) => setCatalogName(e.target.value)}
              className="w-full rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-mono text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="block text-[10.5px] text-slate-400 mb-1">Schema</label>
            <input
              value={schemaName}
              onChange={(e) => setSchemaName(e.target.value)}
              className="w-full rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-mono text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="block text-[10.5px] text-slate-400 mb-1">SCD Strategy</label>
            <select
              value={scdType}
              onChange={(e) => setScdType(e.target.value)}
              className="w-full rounded-md border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-white"
            >
              <option value="NONE">NONE</option>
              <option value="SCD1">SCD Type 1 (Overwrite)</option>
              <option value="SCD2">SCD Type 2 (Historical)</option>
            </select>
          </div>
          <div>
            <label className="block text-[10.5px] text-slate-400 mb-1">Clustering / Sort Keys</label>
            <input
              value={clustering}
              onChange={(e) => setClustering(e.target.value)}
              placeholder="col1, col2"
              className="w-full rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-mono text-xs text-white"
            />
          </div>
        </div>

        <div>
          <label className="block text-[10.5px] text-slate-400 mb-1">Business Description</label>
          <textarea
            rows={2}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            className="w-full rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white focus:border-indigo-500 focus:outline-none"
          />
        </div>

        {/* Columns Editor */}
        <div>
          <div className="flex items-center justify-between mb-2">
            <span className="font-semibold text-slate-200">
              Columns ({columns.length})
            </span>
            <button
              onClick={addColumn}
              className="inline-flex items-center gap-1 rounded bg-indigo-600/20 border border-indigo-500/40 px-2 py-1 text-[11px] font-medium text-indigo-300 hover:bg-indigo-600/30"
            >
              <Plus className="h-3 w-3" /> Add Column
            </button>
          </div>

          <div className="space-y-2">
            {columns.map((col, idx) => {
              const isColFocused =
                Boolean(focusedColumnName) &&
                col.physical_name.toLowerCase() === focusedColumnName!.toLowerCase();
              return (
              <div
                key={col.id}
                ref={(el) => {
                  colRefs.current[col.physical_name.toLowerCase()] = el;
                }}
                className={`rounded-lg border p-2 space-y-1.5 transition ${
                  isColFocused
                    ? "border-indigo-400/70 bg-indigo-950/35 ring-1 ring-indigo-400/40"
                    : "border-slate-800 bg-slate-900/70"
                }`}
              >
                <div className="flex items-center gap-1.5">
                  <input
                    value={col.physical_name}
                    onChange={(e) => {
                      const next = [...columns];
                      next[idx] = { ...col, physical_name: e.target.value };
                      setColumns(next);
                    }}
                    className="flex-1 rounded border border-slate-700 bg-slate-950 px-2 py-1 font-mono text-[11px] text-white"
                  />
                  <input
                    list="platform-native-types"
                    value={col.data_type}
                    onChange={(e) => {
                      const next = [...columns];
                      next[idx] = { ...col, data_type: e.target.value };
                      setColumns(next);
                    }}
                    title={`Native ${targetPlatform.toUpperCase()} datatype`}
                    className="w-32 rounded border border-slate-700 bg-slate-950 px-2 py-1 font-mono text-[11px] text-sky-300"
                  />
                  <button
                    onClick={() => setColumns(columns.filter((_, i) => i !== idx))}
                    className="text-slate-500 hover:text-rose-400 p-1"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
                <div className="flex items-center justify-between gap-2 text-[10.5px]">
                  <input
                    value={col.logical_name}
                    onChange={(e) => {
                      const next = [...columns];
                      next[idx] = { ...col, logical_name: e.target.value };
                      setColumns(next);
                    }}
                    placeholder="Logical business name"
                    className="flex-1 rounded border border-slate-800 bg-slate-950/60 px-2 py-0.5 text-slate-300"
                  />
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => {
                        const next = [...columns];
                        next[idx] = { ...col, nullable: !col.nullable };
                        setColumns(next);
                      }}
                      className={`px-1.5 py-0.5 rounded font-mono text-[9.5px] font-bold ${
                        !col.nullable
                          ? "bg-indigo-500/20 text-indigo-300 border border-indigo-500/40"
                          : "bg-slate-800 text-slate-400"
                      }`}
                      title="Toggle NOT NULL / NULL"
                    >
                      {col.nullable ? "NULL" : "NN"}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        const next = [...columns];
                        next[idx] = { ...col, is_pk: !col.is_pk };
                        setColumns(next);
                      }}
                      className={`p-1 rounded ${col.is_pk ? "bg-amber-500/20 text-amber-400" : "text-slate-600"}`}
                      title="Primary Key"
                    >
                      <Key className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        const next = [...columns];
                        next[idx] = { ...col, is_fk: !col.is_fk };
                        setColumns(next);
                      }}
                      className={`p-1 rounded ${col.is_fk ? "bg-sky-500/20 text-sky-400" : "text-slate-600"}`}
                      title="Foreign Key"
                    >
                      <Link2 className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        const next = [...columns];
                        next[idx] = { ...col, is_pii: !col.is_pii };
                        setColumns(next);
                      }}
                      className={`p-1 rounded ${col.is_pii ? "bg-rose-500/20 text-rose-400" : "text-slate-600"}`}
                      title="PII / Confidential"
                    >
                      <ShieldAlert className="h-3 w-3" />
                    </button>
                  </div>
                </div>
                <input
                  value={col.description}
                  onChange={(e) => {
                    const next = [...columns];
                    next[idx] = { ...col, description: e.target.value };
                    setColumns(next);
                  }}
                  placeholder="Column description / catalog comment..."
                  className="w-full rounded border border-slate-800/80 bg-slate-950/40 px-2 py-0.5 text-[10.5px] text-slate-400 focus:text-slate-200 focus:outline-none"
                />
              </div>
              );
            })}
          </div>
        </div>

        {/* Upstream S2T Mappings Preview */}
        {upstreamMappings.length > 0 && (
          <div className="border-t border-slate-800 pt-3">
            <div className="font-semibold text-slate-200 mb-2">
              Upstream S2T Lineage ({upstreamMappings.length} rules)
            </div>
            <div className="space-y-1.5">
              {upstreamMappings.slice(0, 6).map((m) => (
                <div
                  key={m.id}
                  className="rounded border border-slate-800 bg-slate-900/50 p-2 text-[11px]"
                >
                  <div className="font-mono text-indigo-300">
                    {m.source_column_name} → {m.target_column_name}
                  </div>
                  <div className="text-slate-400 text-[10px] mt-0.5 truncate">
                    {m.transformation_rule}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Footer Actions */}
      <div className="flex items-center justify-between border-t border-slate-800 px-4 py-3 bg-slate-950/60">
        <button
          onClick={handleDelete}
          className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-300 hover:bg-rose-500/20"
        >
          <Trash2 className="h-3.5 w-3.5" /> Delete
        </button>
        <button
          onClick={handleSave}
          disabled={saving}
          className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
        >
          <Save className="h-3.5 w-3.5" /> {saving ? "Saving..." : "Save Changes"}
        </button>
      </div>
    </aside>
  );
}
