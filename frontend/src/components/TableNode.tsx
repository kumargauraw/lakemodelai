"use client";

import React from "react";
import { Handle, Position } from "@xyflow/react";
import { Key, Link2, ShieldAlert, Layers, BarChart3, Sparkles, GitBranch } from "lucide-react";
import { Entity, MetricView } from "@/lib/types";

const LAYER_STYLES: Record<
  string,
  { border: string; headerBg: string; badgeBg: string; badgeText: string; label: string }
> = {
  SOURCE: {
    border: "border-slate-500/70",
    headerBg: "bg-slate-800/90",
    badgeBg: "bg-slate-700",
    badgeText: "text-slate-200",
    label: "SOURCE",
  },
  BRONZE_RAW: {
    border: "border-amber-600/80",
    headerBg: "bg-amber-950/90",
    badgeBg: "bg-amber-500/20 border border-amber-500/40",
    badgeText: "text-amber-300",
    label: "BRONZE RAW",
  },
  BRONZE: {
    border: "border-orange-500/80",
    headerBg: "bg-orange-950/90",
    badgeBg: "bg-orange-500/20 border border-orange-500/40",
    badgeText: "text-orange-300",
    label: "BRONZE",
  },
  BRONZE_HYDRATE: {
    border: "border-orange-500/80",
    headerBg: "bg-orange-950/90",
    badgeBg: "bg-orange-500/20 border border-orange-500/40",
    badgeText: "text-orange-300",
    label: "BRONZE HYDRATE",
  },
  SILVER: {
    border: "border-sky-500/80",
    headerBg: "bg-sky-950/90",
    badgeBg: "bg-sky-500/20 border border-sky-400/40",
    badgeText: "text-sky-300",
    label: "SILVER",
  },
  GOLD: {
    border: "border-yellow-400/80",
    headerBg: "bg-yellow-950/85",
    badgeBg: "bg-yellow-400/20 border border-yellow-400/40",
    badgeText: "text-yellow-300",
    label: "GOLD",
  },
};

export interface TableNodeData {
  entity: Entity;
  viewMode: "physical" | "logical";
  complianceScore?: number;
  selected?: boolean;
  impactActive?: boolean;
  isImpactedNode?: boolean;
  impactedColumns?: string[];
  focusedColumn?: string | null;
  searchHighlight?: boolean;
  onSelectColumnImpact?: (entityId: string, columnName: string) => void;
}

export function TableNode({ data }: { data: TableNodeData }) {
  const {
    entity,
    viewMode,
    complianceScore,
    impactActive,
    isImpactedNode,
    impactedColumns = [],
    focusedColumn,
    searchHighlight,
    onSelectColumnImpact,
  } = data;
  const st = LAYER_STYLES[entity.layer] || LAYER_STYLES.SILVER;
  const pkCols = entity.columns.filter((c) => c.is_pk);
  const nonPkCols = entity.columns.filter((c) => !c.is_pk);
  const impactedSet = new Set(impactedColumns.map((c) => c.toLowerCase()));

  const renderRow = (col: Entity["columns"][number]) => {
    const isHit = impactedSet.has(col.physical_name.toLowerCase());
    const isFocus = focusedColumn?.toLowerCase() === col.physical_name.toLowerCase();
    return (
      <div
        key={col.id}
        onClick={(e) => {
          if (onSelectColumnImpact) {
            e.stopPropagation();
            onSelectColumnImpact(entity.id, col.physical_name);
          }
        }}
        title="Click column to trace upstream & downstream Impact Analysis across Bronze → Silver → Gold"
        className={`flex items-center justify-between gap-2 px-3 py-1 text-[11.5px] cursor-pointer transition ${
          isFocus
            ? "bg-indigo-500/35 ring-1 ring-inset ring-indigo-400 text-white"
            : isHit
            ? "bg-amber-500/20 text-amber-100"
            : "hover:bg-slate-800/50"
        }`}
      >
        <div className="flex items-center gap-1.5 min-w-0">
          {col.is_pk ? (
            <Key className="h-3 w-3 shrink-0 text-amber-400" />
          ) : col.is_fk ? (
            <Link2 className="h-3 w-3 shrink-0 text-sky-400" />
          ) : (
            <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-slate-600 ml-0.5 mr-1" />
          )}
          <span
            className={`truncate ${
              isFocus
                ? "font-bold text-white"
                : isHit
                ? "font-semibold text-amber-200"
                : col.is_pk
                ? "font-semibold text-amber-100"
                : "text-slate-200"
            } ${viewMode === "physical" ? "font-mono text-[11px]" : ""}`}
          >
            {viewMode === "physical" ? col.physical_name : col.logical_name}
          </span>
          {col.is_pii && (
            <span title="PII / Confidential">
              <ShieldAlert className="h-3 w-3 shrink-0 text-rose-400" />
            </span>
          )}
          {isHit && !isFocus && (
            <span title="Impacted by traced column">
              <GitBranch className="h-2.5 w-2.5 shrink-0 text-amber-300" />
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          <span className="font-mono text-[10px] text-slate-400 max-w-[110px] truncate">
            {col.data_type}
          </span>
          {!col.nullable && (
            <span className="text-[9px] font-mono text-slate-500" title="NOT NULL">
              NN
            </span>
          )}
        </div>
      </div>
    );
  };

  const dimClass = impactActive && !isImpactedNode ? "opacity-30 saturate-50" : "opacity-100";
  const ringClass = searchHighlight
    ? "ring-2 ring-emerald-400 shadow-emerald-500/30"
    : impactActive && isImpactedNode
    ? "ring-2 ring-amber-400/80 shadow-amber-500/20"
    : "hover:ring-2 hover:ring-indigo-400/60";

  return (
    <div
      className={`w-[320px] rounded-xl border ${st.border} bg-[#0f172a]/95 shadow-2xl shadow-black/60 backdrop-blur-md transition-all ${dimClass} ${ringClass}`}
    >
      <Handle
        type="target"
        position={Position.Left}
        className="!h-3 !w-3 !border-2 !border-slate-900 !bg-indigo-400"
      />
      <Handle
        type="source"
        position={Position.Right}
        className="!h-3 !w-3 !border-2 !border-slate-900 !bg-emerald-400"
      />

      {/* Header */}
      <div className={`rounded-t-[11px] px-3 py-2.5 ${st.headerBg} border-b border-slate-700/70`}>
        <div className="flex items-center justify-between gap-2 mb-1">
          <span
            className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-semibold tracking-wider ${st.badgeBg} ${st.badgeText}`}
          >
            <Layers className="h-2.5 w-2.5" />
            {st.label}
            {entity.table_kind !== "TABLE" ? ` · ${entity.table_kind}` : ""}
          </span>
          <div className="flex items-center gap-1">
            {entity.scd_type && entity.scd_type !== "NONE" && (
              <span className="rounded bg-purple-500/20 border border-purple-400/30 px-1.5 py-0.5 text-[9px] font-semibold text-purple-200">
                {entity.scd_type}
              </span>
            )}
            {complianceScore !== undefined && (
              <span
                className={`rounded px-1.5 py-0.5 text-[9px] font-bold ${
                  complianceScore >= 90
                    ? "bg-emerald-500/20 text-emerald-300"
                    : "bg-amber-500/20 text-amber-300"
                }`}
                title="Company Naming Compliance Score"
              >
                {complianceScore}%
              </span>
            )}
          </div>
        </div>

        <div className="truncate text-sm font-bold text-slate-50">
          {viewMode === "physical" ? entity.physical_name : entity.logical_name}
        </div>
        <div className="flex items-center justify-between gap-2 text-[11px] text-slate-400 font-mono">
          <span className="truncate">
            {entity.catalog_name}.{entity.schema_name}
          </span>
          {entity.subject_area && entity.subject_area !== "General" && (
            <span className="shrink-0 rounded bg-slate-900/70 px-1.5 py-0.2 text-[9px] font-sans text-slate-300">
              {entity.subject_area}
            </span>
          )}
        </div>
      </div>

      {/* Primary Key Section (Erwin IE style) */}
      {pkCols.length > 0 && (
        <div className="divide-y divide-slate-800/70 border-b border-slate-700/80 bg-slate-900/40 py-1">
          {pkCols.map(renderRow)}
        </div>
      )}

      {/* All Non-PK Columns Rendered As-Is */}
      <div className="divide-y divide-slate-800/60 py-1 rounded-b-[11px]">
        {nonPkCols.map(renderRow)}
        {entity.columns.length === 0 && (
          <div className="px-3 py-2 text-center text-[11px] text-slate-500 italic">
            No columns yet — click table to add columns
          </div>
        )}
      </div>
    </div>
  );
}

export function MetricViewNode({
  data,
}: {
  data: { metricView: MetricView; viewMode: "physical" | "logical"; impactActive?: boolean; isImpactedNode?: boolean };
}) {
  const { metricView, viewMode, impactActive, isImpactedNode } = data;
  const dimClass = impactActive && !isImpactedNode ? "opacity-30 saturate-50" : "opacity-100";
  const ringClass = impactActive && isImpactedNode ? "ring-2 ring-amber-400/80" : "";
  return (
    <div
      className={`w-[300px] rounded-xl border border-violet-500/80 bg-[#140d26]/95 shadow-2xl shadow-violet-950/50 backdrop-blur-md transition-all ${dimClass} ${ringClass}`}
    >
      <Handle
        type="target"
        position={Position.Left}
        className="!h-3 !w-3 !border-2 !border-slate-900 !bg-violet-400"
      />
      <div className="rounded-t-[11px] bg-violet-950/90 px-3 py-2.5 border-b border-violet-700/50">
        <div className="flex items-center justify-between mb-1">
          <span className="inline-flex items-center gap-1 rounded bg-violet-500/20 border border-violet-400/40 px-1.5 py-0.5 text-[10px] font-semibold text-violet-200">
            <BarChart3 className="h-2.5 w-2.5" /> UC METRIC VIEW
          </span>
          <span className="inline-flex items-center gap-1 text-[9.5px] text-emerald-300 font-medium">
            <Sparkles className="h-2.5 w-2.5" /> Genie Ready
          </span>
        </div>
        <div className="truncate text-sm font-bold text-violet-50">
          {viewMode === "physical" ? metricView.physical_name : metricView.logical_name}
        </div>
        <div className="truncate text-[11px] text-violet-300/70 font-mono">
          {metricView.catalog_name}.{metricView.schema_name}
        </div>
      </div>

      <div className="p-2.5 space-y-2 text-[11px]">
        <div>
          <div className="text-[10px] uppercase tracking-wider text-violet-300/70 font-semibold mb-1">
            Measures ({metricView.measures.length})
          </div>
          {metricView.measures.slice(0, 4).map((m, i) => (
            <div key={i} className="flex items-center justify-between gap-2 py-0.5 text-violet-100">
              <span className="font-mono truncate">{m.name}</span>
              <span className="text-[10px] text-violet-300/70 font-mono truncate max-w-[125px]">
                {m.expr}
              </span>
            </div>
          ))}
        </div>
        <div className="border-t border-violet-800/50 pt-1.5">
          <div className="text-[10px] uppercase tracking-wider text-violet-300/70 font-semibold mb-1">
            Dimensions ({metricView.dimensions.length})
          </div>
          <div className="flex flex-wrap gap-1">
            {metricView.dimensions.slice(0, 5).map((d, i) => (
              <span
                key={i}
                className="rounded bg-violet-900/60 border border-violet-700/50 px-1.5 py-0.5 text-[10px] font-mono text-violet-200"
              >
                {d.name}
              </span>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
