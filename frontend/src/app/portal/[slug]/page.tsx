"use client";

import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { FileSpreadsheet, FileText, Eye, ArrowLeft, CheckCircle2 } from "lucide-react";
import { ProjectDetail } from "@/lib/types";
import { api } from "@/lib/api";
import { ErdCanvas } from "@/components/ErdCanvas";
import { LakeModelLogo } from "@/components/LakeModelLogo";

export default function BusinessPortalPage() {
  const params = useParams();
  const slug = String(params?.slug || "");
  const [project, setProject] = useState<ProjectDetail | null>(null);
  const [viewMode, setViewMode] = useState<"logical" | "physical">("logical");
  const [layerFilter, setLayerFilter] = useState<string>("ALL");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!slug) return;
    api
      .getPortal(slug)
      .then(setProject)
      .catch((e) => setError(e.message || "Portal not found"));
  }, [slug]);

  if (error) {
    return (
      <div className="flex h-screen items-center justify-center bg-[#090d16] p-6 text-slate-200">
        <div className="max-w-md w-full rounded-2xl border border-slate-800 bg-[#0d1424] p-6 text-center space-y-3 shadow-2xl">
          <div className="text-sm font-bold text-white">Business Portal Access</div>
          <p className="text-xs text-rose-300">{error}</p>
          <p className="text-[11px] text-slate-400">
            Sign in to LakeModel AI with your Email/Phone OTP to view published Business Portals.
          </p>
          <Link
            href="/"
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Sign In to LakeModel AI
          </Link>
        </div>
      </div>
    );
  }
  if (!project) {
    return (
      <div className="flex h-screen items-center justify-center bg-[#090d16] text-slate-400 text-sm">
        Loading Published Enterprise Data Model Portal...
      </div>
    );
  }

  return (
    <div className="flex h-screen flex-col bg-[#090d16] text-slate-100">
      <header className="flex items-center justify-between border-b border-slate-800 bg-[#0d1424] px-6 py-3.5">
        <div className="flex items-center gap-3">
          <LakeModelLogo variant="portal" className="h-9 w-9 shrink-0 rounded-[9px] shadow-md shadow-emerald-500/20" />
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-sm font-bold text-white">{project.name}</h1>
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 border border-emerald-500/30 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                <CheckCircle2 className="h-3 w-3" /> Published Business Portal · {project.version_tag}
              </span>
            </div>
            <p className="text-[11px] text-slate-400 max-w-2xl truncate">
              {project.description}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <div className="flex items-center rounded-lg border border-slate-800 bg-slate-900 p-0.5 text-[11px]">
            <button
              onClick={() => setViewMode("logical")}
              className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-medium ${
                viewMode === "logical" ? "bg-indigo-600 text-white" : "text-slate-400"
              }`}
            >
              <Eye className="h-3 w-3" /> Business (Logical)
            </button>
            <button
              onClick={() => setViewMode("physical")}
              className={`rounded-md px-2.5 py-1 font-medium ${
                viewMode === "physical" ? "bg-indigo-600 text-white" : "text-slate-400"
              }`}
            >
              Physical ({(project.target_platform || "databricks").toUpperCase()})
            </button>
          </div>

          <select
            value={layerFilter}
            onChange={(e) => setLayerFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
          >
            <option value="ALL">All Medallion Layers</option>
            <option value="GOLD">Gold Presentation & Metric Views</option>
            <option value="SILVER">Silver Relational</option>
            <option value="BRONZE">Bronze Raw & Hydrate</option>
          </select>

          <a
            href={api.excelS2tUrl(project.id)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200 hover:border-emerald-400"
          >
            <FileSpreadsheet className="h-3.5 w-3.5 text-emerald-400" /> S2T Excel
          </a>
          <a
            href={api.wordArchUrl(project.id)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200 hover:border-sky-400"
          >
            <FileText className="h-3.5 w-3.5 text-sky-400" /> Arch Word Doc
          </a>
          <Link
            href="/"
            className="inline-flex items-center gap-1 rounded-lg bg-slate-800 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-700"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Architect Studio
          </Link>
        </div>
      </header>

      <div className="flex-1 overflow-hidden">
        <ErdCanvas
          project={project}
          viewMode={viewMode}
          layerFilter={layerFilter}
          showLineageEdges={true}
          lintReport={null}
          readOnly={true}
        />
      </div>
    </div>
  );
}
