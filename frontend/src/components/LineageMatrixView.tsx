"use client";

import React, { useMemo, useState } from "react";
import { FileSpreadsheet, FileText, Search, ArrowRight } from "lucide-react";
import { ProjectDetail } from "@/lib/types";
import { api } from "@/lib/api";

export function LineageMatrixView({ project }: { project: ProjectDetail }) {
  const [stageFilter, setStageFilter] = useState<string>("ALL");
  const [query, setQuery] = useState("");

  const entityMap = useMemo(() => {
    const map: Record<string, { physical: string; fqn: string; layer: string }> = {};
    project.entities.forEach((e) => {
      map[e.id] = {
        physical: e.physical_name,
        fqn: `${e.catalog_name}.${e.schema_name}.${e.physical_name}`,
        layer: e.layer,
      };
    });
    return map;
  }, [project.entities]);

  const filtered = useMemo(() => {
    return project.mappings.filter((m) => {
      if (stageFilter !== "ALL" && m.mapping_stage !== stageFilter) return false;
      if (!query.trim()) return true;
      const q = query.toLowerCase();
      const s = entityMap[m.source_entity_id]?.physical || "";
      const t = entityMap[m.target_entity_id]?.physical || "";
      return (
        s.toLowerCase().includes(q) ||
        t.toLowerCase().includes(q) ||
        m.source_column_name.toLowerCase().includes(q) ||
        m.target_column_name.toLowerCase().includes(q) ||
        m.transformation_rule.toLowerCase().includes(q)
      );
    });
  }, [project.mappings, stageFilter, query, entityMap]);

  return (
    <div className="flex h-full flex-col bg-[#090d16] p-5 overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <div>
          <h2 className="text-base font-bold text-white">
            Source-to-Target (S2T) ETL Specification Matrix
          </h2>
          <p className="text-xs text-slate-400">
            Live column-level lineage across Bronze Raw → Bronze Hydrate → Silver → Gold. Always in sync with your ER models.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <a
            href={api.excelS2tUrl(project.id)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-500 shadow"
          >
            <FileSpreadsheet className="h-3.5 w-3.5" />
            Export Excel S2T Spec (.xlsx)
          </a>
          <a
            href={api.wordArchUrl(project.id)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-500 shadow"
          >
            <FileText className="h-3.5 w-3.5" />
            Export Word Arch Doc (.docx)
          </a>
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
        <div className="flex items-center gap-1.5">
          {[
            ["ALL", "All Stages"],
            ["RAW_TO_HYDRATE", "Bronze Raw → Hydrate"],
            ["BRONZE_TO_SILVER", "Bronze → Silver"],
            ["SILVER_TO_GOLD", "Silver → Gold"],
          ].map(([key, label]) => (
            <button
              key={key}
              onClick={() => setStageFilter(key)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                stageFilter === key
                  ? "bg-indigo-600 text-white"
                  : "bg-slate-900 text-slate-400 border border-slate-800 hover:text-white"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="relative w-72">
          <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter table, column, or rule..."
            className="w-full rounded-lg border border-slate-800 bg-slate-900 pl-8 pr-3 py-1.5 text-xs text-white focus:border-indigo-500 focus:outline-none"
          />
        </div>
      </div>

      {/* Table */}
      <div className="flex-1 overflow-auto rounded-xl border border-slate-800 bg-[#0d1424]">
        <table className="w-full text-left text-xs border-collapse">
          <thead className="sticky top-0 bg-slate-900/95 text-[11px] uppercase tracking-wider text-slate-400 border-b border-slate-800">
            <tr>
              <th className="px-3 py-2.5">Stage</th>
              <th className="px-3 py-2.5">Source Table.Column</th>
              <th className="px-2 py-2.5"></th>
              <th className="px-3 py-2.5">Target Table.Column</th>
              <th className="px-3 py-2.5">Transformation / Derivation Rule</th>
              <th className="px-3 py-2.5">DQ Rule</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {filtered.map((m) => {
              const s = entityMap[m.source_entity_id];
              const t = entityMap[m.target_entity_id];
              return (
                <tr key={m.id} className="hover:bg-slate-800/40">
                  <td className="px-3 py-2 whitespace-nowrap">
                    <span
                      className={`rounded px-2 py-0.5 text-[10px] font-semibold ${
                        m.mapping_stage === "RAW_TO_HYDRATE"
                          ? "bg-amber-500/20 text-amber-300"
                          : m.mapping_stage === "BRONZE_TO_SILVER"
                          ? "bg-sky-500/20 text-sky-300"
                          : "bg-yellow-400/20 text-yellow-300"
                      }`}
                    >
                      {m.mapping_stage}
                    </span>
                  </td>
                  <td className="px-3 py-2 font-mono text-[11px] text-slate-300">
                    <span className="text-slate-500">{s?.physical}.</span>
                    <span className="text-amber-200">{m.source_column_name}</span>
                  </td>
                  <td className="px-2 py-2 text-slate-600">
                    <ArrowRight className="h-3.5 w-3.5" />
                  </td>
                  <td className="px-3 py-2 font-mono text-[11px] text-slate-200">
                    <span className="text-slate-500">{t?.physical}.</span>
                    <span className="text-emerald-300">{m.target_column_name}</span>
                  </td>
                  <td className="px-3 py-2 font-mono text-[11px] text-indigo-200 max-w-md">
                    {m.transformation_rule}
                  </td>
                  <td className="px-3 py-2 text-[11px] text-slate-400">{m.dq_rule || "—"}</td>
                </tr>
              );
            })}
            {filtered.length === 0 && (
              <tr>
                <td colSpan={6} className="py-12 text-center text-slate-500">
                  No column mappings match the current filter. Use AI Architect to generate Bronze → Silver → Gold mappings automatically.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
