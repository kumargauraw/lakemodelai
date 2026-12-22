"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Sparkles,
  X,
  FileJson,
  FileCode2,
  FileSpreadsheet,
  Database,
  Upload,
  CheckCircle2,
  Loader2,
  AlertTriangle,
  Square,
  ArrowRightCircle,
  Lock,
} from "lucide-react";
import { ProjectDetail } from "@/lib/types";
import { api } from "@/lib/api";

interface AiArchitectModalProps {
  activeProject?: ProjectDetail | null;
  activeProjectId: string | null;
  activeProjectName: string | null;
  onClose: () => void;
  onGenerated: (targetProjectId: string) => Promise<void>;
}

type ModalWorkflow = "source" | "promote";
type TargetMode = "new" | "append" | "replace";
type SourceFormat = "JSON" | "XML" | "SQL" | "CSV" | "EXCEL_SPEC" | "PARQUET";

const STRUCTURED_FORMATS: SourceFormat[] = ["SQL", "CSV", "EXCEL_SPEC", "PARQUET"];

export function AiArchitectModal({
  activeProject,
  activeProjectId,
  activeProjectName,
  onClose,
  onGenerated,
}: AiArchitectModalProps) {
  const hasOpenModel = Boolean(activeProjectId);

  const existingBronzeTables = useMemo(
    () => (activeProject?.entities || []).filter((e) => e.layer === "BRONZE" || e.layer === "BRONZE_HYDRATE"),
    [activeProject]
  );
  const existingSilverTables = useMemo(
    () => (activeProject?.entities || []).filter((e) => e.layer === "SILVER"),
    [activeProject]
  );
  const canPromote = hasOpenModel && (existingBronzeTables.length > 0 || existingSilverTables.length > 0);
  const isApprovedLocked = activeProject?.status === "APPROVED";

  // Smart default: if user opens AI Modeler on a Bronze-only (or Bronze+Silver without Gold) DRAFT model, still show clear tabs
  const [workflow, setWorkflow] = useState<ModalWorkflow>("source");
  const [promoteFrom, setPromoteFrom] = useState<"BRONZE" | "SILVER">(
    existingBronzeTables.length > 0 ? "BRONZE" : "SILVER"
  );
  const [selectedSourceIds, setSelectedSourceIds] = useState<string[]>([]);
  const [promoteSilver, setPromoteSilver] = useState(true);
  const [promoteGold, setPromoteGold] = useState(false);
  const [promoteMetricViews, setPromoteMetricViews] = useState(false);
  const [promotePrompt, setPromotePrompt] = useState("");

  // Sync default selected tables whenever promoteFrom changes
  const promotableTables = promoteFrom === "BRONZE" ? existingBronzeTables : existingSilverTables;
  useEffect(() => {
    setSelectedSourceIds(promotableTables.map((t) => t.id));
    if (promoteFrom === "SILVER") {
      setPromoteSilver(false);
      setPromoteGold(true);
      setPromoteMetricViews(true);
    } else {
      setPromoteSilver(true);
      setPromoteGold(false);
      setPromoteMetricViews(false);
    }
  }, [promoteFrom, existingBronzeTables.length, existingSilverTables.length]);

  const [targetMode, setTargetMode] = useState<TargetMode>("new");
  const [newModelName, setNewModelName] = useState("New Lakehouse Medallion Model");
  const [targetPlatform, setTargetPlatform] = useState<string>("databricks");
  const [scenario, setScenario] = useState(
    "Azure Event Hub streaming JSON order events from OMS_CLOUD_US. Store unaltered payloads in Bronze Raw, hydrate with exact source definitions in Bronze Hydrate, build Silver business-requirement relational entities with corporate naming standards, and generate Gold Kimball Star Schema (Dims + Fact) with Semantic Metric Views."
  );
  const [sourceSystem, setSourceSystem] = useState("OMS_CLOUD_US");
  const [sourceFormat, setSourceFormat] = useState<SourceFormat>("JSON");
  const [domain, setDomain] = useState(activeProject?.domain || "commerce");
  const [samplePayload, setSamplePayload] = useState("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [includeRaw, setIncludeRaw] = useState(true);
  const [includeHydrate, setIncludeHydrate] = useState(true);
  const [includeSilver, setIncludeSilver] = useState(true);
  const [includeGold, setIncludeGold] = useState(true);
  const [includeMetricViews, setIncludeMetricViews] = useState(true);
  const [loading, setLoading] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [resultMsg, setResultMsg] = useState<string | null>(null);
  const [createdTableNames, setCreatedTableNames] = useState<string[]>([]);
  const [warningMsg, setWarningMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const isStructuredDirectBronze = STRUCTURED_FORMATS.includes(sourceFormat);

  useEffect(() => {
    if (!loading) {
      setElapsedSec(0);
      return;
    }
    const timer = setInterval(() => setElapsedSec((s) => s + 1), 1000);
    return () => clearInterval(timer);
  }, [loading]);

  const handleFormatChange = (nextFmt: SourceFormat) => {
    setSourceFormat(nextFmt);
    setUploadFile(null);
    if (STRUCTURED_FORMATS.includes(nextFmt)) {
      setIncludeRaw(false);
      setIncludeHydrate(true);
    } else {
      setIncludeRaw(true);
      setIncludeHydrate(true);
    }
  };

  const handleCancel = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    setLoading(false);
    setError("Generation cancelled by user.");
  };

  const togglePromoteTable = (id: string) => {
    setSelectedSourceIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const loadSample = async (kind: "json" | "xml" | "sql" | "csv" | "spec") => {
    const samples = await api.getGoldenSamples();
    setUploadFile(null);
    if (kind === "json") {
      handleFormatChange("JSON");
      setSourceSystem("OMS_CLOUD_US");
      setDomain("commerce");
      setSamplePayload(samples.eventhub_orders_json);
      setScenario(
        "Streaming Azure Event Hub JSON order events (OrderPlaced) with nested customer profile, shipping address, and repeating orderLineItems. Generate Bronze Raw (VARIANT/JSON), Bronze Hydrate (source-faithful), Silver Relational (company standards + PK/FK), and Gold Kimball Star Schema + Semantic Metric Views."
      );
    } else if (kind === "xml") {
      handleFormatChange("XML");
      setSourceSystem("WMS_EAST_HUB");
      setDomain("logistics");
      setSamplePayload(samples.eventhub_shipment_xml);
      setScenario(
        "Streaming Azure Event Hub XML shipment telemetry events from WMS_EAST_HUB with ShipmentHeader and nested TrackingStops. Generate Bronze Raw, Bronze Hydrate (preserving XML field names), Silver Shipment Relational model, and Gold Fulfillment Star Schema + Freight KPI Metric View."
      );
    } else if (kind === "sql") {
      handleFormatChange("SQL");
      setSourceSystem("ERP_BILLING_SQL");
      setDomain("billing");
      setSamplePayload(samples.sql_table_script);
      setScenario(
        "Structured SQL Server operational tables (CustomerAccount & CustomerInvoice). Ingest directly into Bronze (no Raw staging), generate standardized Silver relational tables with corporate naming, and Gold billing Star Schema."
      );
    } else if (kind === "csv") {
      handleFormatChange("CSV");
      setSourceSystem("VENDOR_AP_FEED");
      setDomain("procurement");
      setSamplePayload(samples.sample_csv_data);
      setScenario(
        "Daily vendor invoice CSV feed. Ingest directly into Bronze (no Raw staging), standardize into Silver relational tables with corporate naming, and build Gold AP analytics."
      );
    } else {
      handleFormatChange("EXCEL_SPEC");
      setSourceSystem("POLICY_ADMIN_SPEC");
      setDomain("insurance");
      setSamplePayload(samples.sample_spec_csv);
      setScenario(
        "Insurance PolicyHolder & PolicyClaim source specification spreadsheet. Create direct Bronze tables preserving exact source definitions (no Raw staging), then build standardized Silver tables."
      );
    }
  };

  const handleGenerate = async () => {
    setLoading(true);
    setError(null);
    setResultMsg(null);
    setCreatedTableNames([]);
    setWarningMsg(null);

    const controller = new AbortController();
    abortRef.current = controller;
    const hardTimeout = setTimeout(() => controller.abort(), 100000);

    try {
      // WORKFLOW B: Promote Existing Bronze -> Silver or Silver -> Gold without touching upstream layers
      if (workflow === "promote") {
        if (!activeProjectId) throw new Error("No open model to promote.");
        if (selectedSourceIds.length === 0) {
          throw new Error(`Select at least one existing ${promoteFrom} table to promote.`);
        }
        const res = await api.promoteLayers(
          {
            project_id: activeProjectId,
            source_layer: promoteFrom,
            source_entity_ids: selectedSourceIds,
            include_silver: promoteFrom === "BRONZE" ? promoteSilver : false,
            include_gold: promoteFrom === "SILVER" ? true : promoteGold,
            include_metric_views: promoteMetricViews,
            scenario_description: promotePrompt,
            target_domain: activeProject?.domain || domain,
          },
          controller.signal
        );
        if (res.warning) setWarningMsg(res.warning);
        if (Array.isArray((res.summary as any).entity_names)) {
          setCreatedTableNames((res.summary as any).entity_names);
        }
        setResultMsg(
          `Promoted ${res.promoted_from.length} ${promoteFrom} table(s) via ${res.engine_used}: created ${res.summary.entities_created} table(s), ${res.summary.relationships_created} PK/FKs, ${res.summary.mappings_created} S2T mappings, ${res.summary.metric_views_created} Metric Views (existing upstream tables untouched).`
        );
        await onGenerated(activeProjectId);
        return;
      }

      // WORKFLOW A: From New Source Payload / File
      let resolvedProjectId = activeProjectId;
      if (!hasOpenModel || targetMode === "new") {
        const cleanName = newModelName.trim() || `${sourceSystem} ${domain} Model`;
        const createdProj = await api.createProject({
          name: cleanName,
          domain: domain || "enterprise",
          target_platform: targetPlatform,
          description: scenario.slice(0, 280),
          source_summary: scenario,
        });
        resolvedProjectId = createdProj.id;
      }

      if (!resolvedProjectId) {
        throw new Error("No target model selected.");
      }

      const replaceFlag = hasOpenModel && targetMode === "replace";

      if (uploadFile) {
        const fd = new FormData();
        fd.append("project_id", resolvedProjectId);
        fd.append("source_format", sourceFormat);
        fd.append("source_system", sourceSystem);
        fd.append("target_domain", domain);
        fd.append("scenario_description", scenario);
        fd.append("include_bronze_raw", String(isStructuredDirectBronze ? false : includeRaw));
        fd.append("include_bronze", String(includeHydrate));
        fd.append("include_silver", String(includeSilver));
        fd.append("include_gold", String(includeGold));
        fd.append("include_metric_views", String(includeMetricViews));
        fd.append("replace_existing", String(replaceFlag));
        fd.append("file", uploadFile);
        const res = await api.generateFromFile(fd, controller.signal);
        if (res.warning) setWarningMsg(res.warning);
        if (Array.isArray((res.summary as any).entity_names)) {
          setCreatedTableNames((res.summary as any).entity_names);
        }
        setResultMsg(
          `Generated via ${res.engine_used}: ${res.summary.entities_created} tables, ${res.summary.relationships_created} PK/FKs, ${res.summary.mappings_created} S2T mappings, ${res.summary.metric_views_created} Metric Views.`
        );
      } else {
        if (sourceFormat === "PARQUET") {
          throw new Error("Please select a .parquet file to upload.");
        }
        const res = await api.generateMedallion(
          {
            project_id: resolvedProjectId,
            scenario_description: scenario,
            source_system: sourceSystem,
            source_format: sourceFormat,
            sample_payload: samplePayload,
            target_domain: domain,
            include_bronze_raw: isStructuredDirectBronze ? false : includeRaw,
            include_bronze_hydrate: includeHydrate,
            include_silver: includeSilver,
            include_gold: includeGold,
            include_metric_views: includeMetricViews,
            replace_existing: replaceFlag,
          },
          controller.signal
        );
        if (res.warning) setWarningMsg(res.warning);
        if (Array.isArray((res.summary as any).entity_names)) {
          setCreatedTableNames((res.summary as any).entity_names);
        }
        setResultMsg(
          `Generated via ${res.engine_used}: ${res.summary.entities_created} tables, ${res.summary.relationships_created} PK/FKs, ${res.summary.mappings_created} S2T mappings, ${res.summary.metric_views_created} Semantic Metric Views.`
        );
      }
      await onGenerated(resolvedProjectId);
    } catch (e: any) {
      if (e?.name === "AbortError") {
        setError(
          "Request timed out or was cancelled. Check your Settings → BYO-LLM model or restart the backend if it reloaded mid-request."
        );
      } else {
        setError(e.message || "Generation failed");
      }
    } finally {
      clearTimeout(hardTimeout);
      abortRef.current = null;
      setLoading(false);
    }
  };

  const fileAccept =
    sourceFormat === "EXCEL_SPEC"
      ? ".xlsx,.xlsm,.csv"
      : sourceFormat === "CSV"
      ? ".csv,.tsv,.txt"
      : sourceFormat === "SQL"
      ? ".sql,.ddl,.txt"
      : sourceFormat === "PARQUET"
      ? ".parquet"
      : sourceFormat === "XML"
      ? ".xml"
      : ".json";

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="w-full max-w-3xl rounded-2xl border border-slate-700 bg-[#0d1424] shadow-2xl overflow-hidden flex flex-col max-h-[92vh]">
        <div className="flex items-center justify-between border-b border-slate-800 px-6 py-4 bg-gradient-to-r from-indigo-950/80 to-slate-900">
          <div className="flex items-center gap-2.5">
            <div className="rounded-lg bg-indigo-500/20 border border-indigo-400/40 p-2 text-indigo-300">
              <Sparkles className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white">
                AI Medallion Architect — Zero-Manual Bronze, Silver &amp; Gold
              </h2>
              <p className="text-xs text-slate-400">
                Ingest new payloads/files OR progressively promote existing Bronze → Silver → Gold without redoing earlier layers.
              </p>
            </div>
          </div>
          <button onClick={onClose} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white">
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Top Workflow Switcher (shown whenever an open model has Bronze or Silver tables to promote!) */}
        {canPromote && (
          <div className="flex items-center gap-2 border-b border-slate-800 bg-slate-950/70 px-6 py-2.5 text-xs">
            <button
              type="button"
              onClick={() => {
                setWorkflow("source");
                setError(null);
              }}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition border ${
                workflow === "source"
                  ? "border-indigo-400 bg-indigo-600/25 text-white"
                  : "border-slate-800 bg-slate-900 text-slate-400 hover:text-white"
              }`}
            >
              <Upload className="h-3.5 w-3.5" /> From New Source Payload / File
            </button>
            <button
              type="button"
              onClick={() => {
                setWorkflow("promote");
                setError(null);
              }}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition border ${
                workflow === "promote"
                  ? "border-sky-400 bg-sky-600/25 text-white"
                  : "border-slate-800 bg-slate-900 text-slate-300 hover:border-sky-500/50 hover:text-white"
              }`}
            >
              <ArrowRightCircle className="h-3.5 w-3.5 text-sky-300" /> Promote Existing Model Layers
              <span className="rounded-full bg-sky-500/20 border border-sky-400/30 px-1.5 py-0.5 text-[10px] font-mono text-sky-200">
                {existingBronzeTables.length} Bronze · {existingSilverTables.length} Silver
              </span>
            </button>
          </div>
        )}

        <div className="flex-1 overflow-y-auto p-6 space-y-4 text-xs">
          {workflow === "promote" && canPromote ? (
            <>
              <div className="rounded-xl border border-sky-500/35 bg-sky-950/20 p-4 space-y-2">
                <div className="font-bold text-sky-200 text-xs">
                  Progressive Medallion Promotion — &quot;{activeProjectName}&quot;
                </div>
                <p className="text-[11.5px] text-slate-300 leading-relaxed">
                  Generate downstream <strong>Silver</strong> or <strong>Gold</strong> tables directly from tables already on your canvas—no need to re-upload files or redo your Bronze layer. Existing upstream tables stay completely untouched, and cross-layer <strong>S2T lineage mappings</strong> are wired automatically!
                </p>
              </div>

              {isApprovedLocked && (
                <div className="flex items-start gap-2 rounded-xl border border-amber-500/40 bg-amber-950/30 p-3.5 text-amber-200">
                  <Lock className="h-4 w-4 shrink-0 text-amber-400 mt-0.5" />
                  <div>
                    <div className="font-bold">Model is APPROVED &amp; Locked</div>
                    <div className="text-[11px] text-amber-200/80">
                      Close this dialog and click <strong>APPROVED · Review → Create New Draft Revision</strong> before promoting new layers into this model.
                    </div>
                  </div>
                </div>
              )}

              {/* Choose Promotion Direction */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <button
                  type="button"
                  disabled={existingBronzeTables.length === 0}
                  onClick={() => setPromoteFrom("BRONZE")}
                  className={`rounded-xl border p-3.5 text-left transition disabled:opacity-40 ${
                    promoteFrom === "BRONZE"
                      ? "border-sky-400 bg-sky-600/20 text-white"
                      : "border-slate-700 bg-slate-900/70 text-slate-300 hover:border-slate-500"
                  }`}
                >
                  <div className="font-bold text-xs">Promote Bronze → Silver (or Silver + Gold)</div>
                  <div className="text-[11px] text-slate-400 mt-0.5">
                    {existingBronzeTables.length} existing Bronze table(s) available on canvas
                  </div>
                </button>
                <button
                  type="button"
                  disabled={existingSilverTables.length === 0}
                  onClick={() => setPromoteFrom("SILVER")}
                  className={`rounded-xl border p-3.5 text-left transition disabled:opacity-40 ${
                    promoteFrom === "SILVER"
                      ? "border-yellow-400 bg-yellow-500/15 text-white"
                      : "border-slate-700 bg-slate-900/70 text-slate-300 hover:border-slate-500"
                  }`}
                >
                  <div className="font-bold text-xs">Promote Silver → Gold Kimball &amp; Metric Views</div>
                  <div className="text-[11px] text-slate-400 mt-0.5">
                    {existingSilverTables.length} existing Silver table(s) available on canvas
                  </div>
                </button>
              </div>

              {/* Select Specific Source Tables */}
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <label className="text-[11px] font-semibold text-slate-300">
                    Select Existing {promoteFrom} Tables to Promote ({selectedSourceIds.length}/{promotableTables.length})
                  </label>
                  <div className="flex items-center gap-2 text-[11px]">
                    <button
                      type="button"
                      onClick={() => setSelectedSourceIds(promotableTables.map((t) => t.id))}
                      className="text-sky-300 hover:text-sky-200"
                    >
                      Select All
                    </button>
                    <span className="text-slate-600">·</span>
                    <button
                      type="button"
                      onClick={() => setSelectedSourceIds([])}
                      className="text-slate-400 hover:text-slate-200"
                    >
                      Clear
                    </button>
                  </div>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-44 overflow-y-auto pr-1">
                  {promotableTables.map((t) => {
                    const checked = selectedSourceIds.includes(t.id);
                    return (
                      <label
                        key={t.id}
                        className={`flex items-center gap-2.5 rounded-lg border px-3 py-2 cursor-pointer transition ${
                          checked
                            ? "border-sky-500/50 bg-sky-950/35 text-white"
                            : "border-slate-800 bg-slate-900/60 text-slate-400 hover:border-slate-700"
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => togglePromoteTable(t.id)}
                          className="rounded border-slate-600 accent-sky-500"
                        />
                        <div className="min-w-0 flex-1">
                          <div className="font-mono text-[11.5px] font-semibold truncate">{t.physical_name}</div>
                          <div className="text-[10px] text-slate-400 truncate">
                            {t.layer} · {t.columns.length} cols · {t.logical_name}
                          </div>
                        </div>
                      </label>
                    );
                  })}
                </div>
              </div>

              {/* Target Layer Checkboxes */}
              <div className="space-y-1.5">
                <label className="block text-[11px] font-semibold text-slate-300">
                  Target Layer(s) to Generate
                </label>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  {promoteFrom === "BRONZE" && (
                    <label className="flex items-center gap-2 rounded-lg border border-sky-500/40 bg-sky-950/25 px-3 py-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={promoteSilver}
                        onChange={(e) => setPromoteSilver(e.target.checked)}
                        className="rounded border-slate-600 accent-sky-500"
                      />
                      <span className="text-[11px] text-sky-100 font-medium">Silver Relational (Standards)</span>
                    </label>
                  )}
                  <label className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-900/70 px-3 py-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={promoteFrom === "SILVER" ? true : promoteGold}
                      disabled={promoteFrom === "SILVER"}
                      onChange={(e) => {
                        setPromoteGold(e.target.checked);
                        if (!e.target.checked) setPromoteMetricViews(false);
                      }}
                      className="rounded border-slate-600 accent-yellow-400"
                    />
                    <span className="text-[11px] text-slate-200">Gold Kimball Star Schema</span>
                  </label>
                  <label className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-900/70 px-3 py-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={promoteMetricViews}
                      disabled={promoteFrom === "BRONZE" && !promoteGold}
                      onChange={(e) => setPromoteMetricViews(e.target.checked)}
                      className="rounded border-slate-600 accent-violet-500"
                    />
                    <span className="text-[11px] text-slate-200">Semantic Metric Views</span>
                  </label>
                </div>
              </div>

              {/* Optional Modeling Instructions */}
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">
                  Additional Modeling Instructions (optional)
                </label>
                <textarea
                  rows={2}
                  value={promotePrompt}
                  onChange={(e) => setPromotePrompt(e.target.value)}
                  placeholder={
                    promoteFrom === "BRONZE"
                      ? "e.g., Normalize customer attributes into a separate Silver table, apply corporate abbreviations, and enforce SCD Type 2..."
                      : "e.g., Build a Kimball Fact table with Dim Date and Dim Customer SCD2 plus revenue & count Metric Views..."
                  }
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white focus:border-sky-400 focus:outline-none"
                />
              </div>
            </>
          ) : (
            <>
              {/* EXPLICIT TARGET MODEL SELECTION */}
              <div className="rounded-xl border border-amber-500/35 bg-amber-950/20 p-3.5 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold text-amber-200">
                    {hasOpenModel
                      ? `Existing Model Open ("${activeProjectName}") — Where should these tables be generated?`
                      : "Creating a Brand-New Data Model"}
                  </span>
                </div>

                {hasOpenModel && (
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                    <button
                      type="button"
                      onClick={() => setTargetMode("new")}
                      className={`rounded-lg border p-2.5 text-left transition ${
                        targetMode === "new"
                          ? "border-emerald-400 bg-emerald-600/20 text-white"
                          : "border-slate-700 bg-slate-900/70 text-slate-300 hover:border-slate-500"
                      }`}
                    >
                      <div className="font-bold text-[11.5px]">Create Brand-New Model</div>
                      <div className="text-[10px] text-slate-400 mt-0.5">
                        Safe default — leaves &quot;{activeProjectName}&quot; untouched
                      </div>
                    </button>
                    <button
                      type="button"
                      onClick={() => setTargetMode("append")}
                      className={`rounded-lg border p-2.5 text-left transition ${
                        targetMode === "append"
                          ? "border-indigo-400 bg-indigo-600/20 text-white"
                          : "border-slate-700 bg-slate-900/70 text-slate-300 hover:border-slate-500"
                      }`}
                    >
                      <div className="font-bold text-[11.5px]">Append to Open Model</div>
                      <div className="text-[10px] text-slate-400 mt-0.5">
                        Add new tables below existing objects in this model
                      </div>
                    </button>
                    <button
                      type="button"
                      onClick={() => setTargetMode("replace")}
                      className={`rounded-lg border p-2.5 text-left transition ${
                        targetMode === "replace"
                          ? "border-rose-400 bg-rose-600/20 text-white"
                          : "border-slate-700 bg-slate-900/70 text-slate-300 hover:border-slate-500"
                      }`}
                    >
                      <div className="font-bold text-[11.5px]">Replace Open Model</div>
                      <div className="text-[10px] text-rose-300/80 mt-0.5">
                        Clears &amp; regenerates all tables in this model
                      </div>
                    </button>
                  </div>
                )}

                {(!hasOpenModel || targetMode === "new") && (
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                    <div className="md:col-span-2">
                      <label className="block text-[11px] text-slate-300 mb-1 font-medium">
                        New Model Name
                      </label>
                      <input
                        value={newModelName}
                        onChange={(e) => setNewModelName(e.target.value)}
                        placeholder="e.g., ERP Billing Direct Bronze to Silver Model"
                        className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white focus:border-emerald-400 focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] text-slate-300 mb-1 font-medium">
                        Target Physical Platform
                      </label>
                      <select
                        value={targetPlatform}
                        onChange={(e) => setTargetPlatform(e.target.value)}
                        className="w-full rounded-lg border border-sky-500/40 bg-slate-900 px-2.5 py-2 text-xs font-semibold text-sky-200 focus:border-sky-400 focus:outline-none"
                      >
                        <option value="databricks">Databricks (Delta)</option>
                        <option value="snowflake">Snowflake</option>
                        <option value="bigquery">Google BigQuery</option>
                        <option value="iceberg">Apache Iceberg</option>
                        <option value="postgres">PostgreSQL</option>
                      </select>
                    </div>
                  </div>
                )}
              </div>

              {/* 1-Click Demo Loaders */}
              <div className="flex flex-wrap items-center gap-2 rounded-xl border border-indigo-500/30 bg-indigo-950/25 p-3">
                <span className="text-[11px] font-semibold text-indigo-200 mr-1">
                  Quick Samples:
                </span>
                <button
                  type="button"
                  onClick={() => loadSample("json")}
                  className="inline-flex items-center gap-1 rounded-lg border border-amber-500/40 bg-amber-500/15 px-2.5 py-1 text-[11px] font-medium text-amber-200 hover:bg-amber-500/25"
                >
                  <FileJson className="h-3 w-3" /> Event Hub JSON
                </button>
                <button
                  type="button"
                  onClick={() => loadSample("xml")}
                  className="inline-flex items-center gap-1 rounded-lg border border-sky-500/40 bg-sky-500/15 px-2.5 py-1 text-[11px] font-medium text-sky-200 hover:bg-sky-500/25"
                >
                  <FileCode2 className="h-3 w-3" /> Shipment XML
                </button>
                <button
                  type="button"
                  onClick={() => loadSample("sql")}
                  className="inline-flex items-center gap-1 rounded-lg border border-orange-500/40 bg-orange-500/15 px-2.5 py-1 text-[11px] font-medium text-orange-200 hover:bg-orange-500/25"
                >
                  <Database className="h-3 w-3" /> SQL Table Script
                </button>
                <button
                  type="button"
                  onClick={() => loadSample("csv")}
                  className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1 text-[11px] font-medium text-emerald-200 hover:bg-emerald-500/25"
                >
                  <FileSpreadsheet className="h-3 w-3" /> Sample CSV
                </button>
                <button
                  type="button"
                  onClick={() => loadSample("spec")}
                  className="inline-flex items-center gap-1 rounded-lg border border-violet-500/40 bg-violet-500/15 px-2.5 py-1 text-[11px] font-medium text-violet-200 hover:bg-violet-500/25"
                >
                  <FileSpreadsheet className="h-3 w-3" /> Spreadsheet Spec
                </button>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <div>
                  <label className="block text-[11px] text-slate-400 mb-1">Source System</label>
                  <input
                    value={sourceSystem}
                    onChange={(e) => setSourceSystem(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white font-mono"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-slate-400 mb-1">Target Domain / Schema</label>
                  <input
                    value={domain}
                    onChange={(e) => setDomain(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white font-mono"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-slate-400 mb-1">Source Structure Format</label>
                  <select
                    value={sourceFormat}
                    onChange={(e) => handleFormatChange(e.target.value as SourceFormat)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white"
                  >
                    <option value="JSON">Event Hub / File JSON (Raw + Hydrate)</option>
                    <option value="XML">Event Hub / File XML (Raw + Hydrate)</option>
                    <option value="SQL">SQL Table Script (.sql / DDL → Direct Bronze)</option>
                    <option value="CSV">Sample CSV Data (.csv → Direct Bronze)</option>
                    <option value="EXCEL_SPEC">Source Spec Spreadsheet (.xlsx/.csv → Direct Bronze)</option>
                    <option value="PARQUET">Parquet File (.parquet → Direct Bronze)</option>
                  </select>
                </div>
              </div>

              {isStructuredDirectBronze && (
                <div className="rounded-lg border border-orange-500/35 bg-orange-950/20 px-3.5 py-2 text-[11px] text-orange-200">
                  <strong>Direct-to-Bronze Mode:</strong> Structured sources ({sourceFormat}) skip Bronze Raw staging and create{" "}
                  <strong>Bronze</strong> tables directly preserving source column definitions &amp; native target-platform types.
                </div>
              )}

              <div>
                <label className="block text-[11px] text-slate-400 mb-1">
                  Business Scenario &amp; Modeling Requirements
                </label>
                <textarea
                  rows={3}
                  value={scenario}
                  onChange={(e) => {
                    const v = e.target.value;
                    setScenario(v);
                    if (/\b(do\s+not|don't|dont|no|without|skip|exclude)\s+(?:generate|create|build|include)?\s*(?:any\s+)?gold\b/i.test(v)) {
                      setIncludeGold(false);
                      setIncludeMetricViews(false);
                    }
                    if (/\b(do\s+not|don't|dont|no|without|skip|exclude)\s+(?:generate|create|build|include)?\s*(?:any\s+)?(?:unity\s+catalog\s+)?metric\s+view/i.test(v)) {
                      setIncludeMetricViews(false);
                    }
                  }}
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
                />
              </div>

              {/* File Upload Box */}
              <div className="rounded-xl border border-dashed border-slate-700 bg-slate-900/40 p-3.5 flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <Upload className="h-4 w-4 text-indigo-400 shrink-0" />
                  <div className="text-[11px] text-slate-300">
                    {uploadFile ? (
                      <span>
                        Selected file: <strong className="text-emerald-300 font-mono">{uploadFile.name}</strong>
                      </span>
                    ) : (
                      <span>
                        Upload a <strong className="font-mono text-slate-200">{fileAccept}</strong> file
                        {sourceFormat !== "PARQUET" ? " (or paste content below)" : ""}
                      </span>
                    )}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <input
                    type="file"
                    accept={fileAccept}
                    onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
                    className="text-[11px] text-slate-300 max-w-[230px]"
                  />
                  {uploadFile && (
                    <button
                      type="button"
                      onClick={() => setUploadFile(null)}
                      className="text-[11px] text-rose-300 hover:text-rose-200"
                    >
                      Clear
                    </button>
                  )}
                </div>
              </div>

              {/* Paste Text Area */}
              {sourceFormat !== "PARQUET" && !uploadFile && (
                <div>
                  <label className="block text-[11px] text-slate-400 mb-1">
                    {sourceFormat === "SQL"
                      ? "Paste SQL CREATE TABLE Script (SQL Server, Oracle, Postgres, MySQL, Snowflake, Databricks)"
                      : sourceFormat === "CSV"
                      ? "Paste Sample CSV (Header Row + Sample Data Rows)"
                      : sourceFormat === "EXCEL_SPEC"
                      ? "Or Paste CSV Data Dictionary Spec (Table Name, Column Name, Data Type, Nullable, PK, Description)"
                      : `Sample Source Payload (${sourceFormat}) — Preserved Verbatim in Bronze Hydrate`}
                  </label>
                  <textarea
                    rows={7}
                    value={samplePayload}
                    onChange={(e) => setSamplePayload(e.target.value)}
                    placeholder={
                      sourceFormat === "SQL"
                        ? "CREATE TABLE dbo.Orders (OrderId BIGINT PRIMARY KEY, ...);"
                        : sourceFormat === "CSV"
                        ? "OrderId,CustomerName,OrderDate,TotalAmount\n1001,Acme Corp,2026-11-12,450.00"
                        : sourceFormat === "EXCEL_SPEC"
                        ? "Upload an .xlsx spreadsheet above OR paste CSV spec rows here (Table Name, Column Name, Data Type, Nullable, PK, Description)..."
                        : `Paste a sample ${sourceFormat} message here (or click a Quick Sample above)...`
                    }
                    className="w-full rounded-lg border border-slate-700 bg-[#070b14] px-3 py-2 font-mono text-[11px] text-emerald-200 focus:border-indigo-500 focus:outline-none"
                  />
                </div>
              )}

              {/* Layer toggles */}
              <div className="grid grid-cols-2 md:grid-cols-3 gap-2 pt-1">
                {(!isStructuredDirectBronze
                  ? [
                      ["Bronze Raw (VARIANT)", includeRaw, setIncludeRaw],
                      ["Bronze Hydrate (Source Names)", includeHydrate, setIncludeHydrate],
                      ["Silver Relational (Standards)", includeSilver, setIncludeSilver],
                      ["Gold Kimball Star Schema", includeGold, setIncludeGold],
                      ["Semantic Metric Views", includeMetricViews, setIncludeMetricViews],
                    ]
                  : [
                      ["Bronze (Direct — Source Names)", includeHydrate, setIncludeHydrate],
                      ["Silver Relational (Standards)", includeSilver, setIncludeSilver],
                      ["Gold Kimball Star Schema", includeGold, setIncludeGold],
                      ["Semantic Metric Views", includeMetricViews, setIncludeMetricViews],
                    ]
                ).map(([label, checked, setter]: any) => (
                  <label
                    key={label}
                    className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-900/70 px-3 py-2 cursor-pointer hover:border-slate-700"
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={(e) => setter(e.target.checked)}
                      className="rounded border-slate-600 bg-slate-800 text-indigo-500"
                    />
                    <span className="text-[11px] text-slate-200">{label}</span>
                  </label>
                ))}
              </div>
            </>
          )}

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 p-3 text-rose-200">
              {error}
            </div>
          )}
          {warningMsg && (
            <div className="flex items-start gap-2 rounded-lg border border-amber-500/40 bg-amber-950/35 p-3 text-amber-200">
              <AlertTriangle className="h-4 w-4 shrink-0 text-amber-400 mt-0.5" />
              <span>{warningMsg}</span>
            </div>
          )}
          {resultMsg && (
            <div className="rounded-lg border border-emerald-500/40 bg-emerald-950/40 p-3 text-emerald-200 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
                  <span>{resultMsg}</span>
                </div>
                <button
                  type="button"
                  onClick={onClose}
                  className="shrink-0 rounded-md bg-emerald-600 px-3 py-1 text-[11px] font-semibold text-white hover:bg-emerald-500"
                >
                  View on Canvas →
                </button>
              </div>
              {createdTableNames.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {createdTableNames.map((n, i) => (
                    <span
                      key={i}
                      className="rounded bg-slate-900/80 border border-emerald-500/30 px-2 py-0.5 font-mono text-[10.5px] text-emerald-100"
                    >
                      {n}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        <div className="flex items-center justify-between gap-2 border-t border-slate-800 px-6 py-3.5 bg-slate-950/60">
          <div className="text-[11px] text-slate-400">
            {loading && (
              <span>
                Running Medallion pipeline ({elapsedSec}s elapsed · auto-fallback at 90s)...
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {loading ? (
              <button
                type="button"
                onClick={handleCancel}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/50 bg-rose-500/15 px-4 py-2 text-xs font-semibold text-rose-200 hover:bg-rose-500/25"
              >
                <Square className="h-3 w-3 fill-current" /> Cancel
              </button>
            ) : (
              <button
                type="button"
                onClick={onClose}
                className="rounded-lg border border-slate-700 px-4 py-2 text-xs font-medium text-slate-300 hover:bg-slate-800"
              >
                Close
              </button>
            )}
            <button
              type="button"
              onClick={handleGenerate}
              disabled={loading || (workflow === "promote" && (isApprovedLocked || selectedSourceIds.length === 0))}
              className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-5 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              {loading ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : workflow === "promote" ? (
                <ArrowRightCircle className="h-4 w-4" />
              ) : (
                <Sparkles className="h-4 w-4" />
              )}
              {loading
                ? `Architecting (${elapsedSec}s)...`
                : workflow === "promote"
                ? `Promote ${promoteFrom} → ${promoteFrom === "SILVER" ? "Gold" : promoteGold ? "Silver + Gold" : "Silver"}`
                : "Generate Medallion Model"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
