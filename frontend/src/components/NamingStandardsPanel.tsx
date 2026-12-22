"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  ShieldCheck,
  Wand2,
  CheckCircle2,
  AlertTriangle,
  Plus,
  Trash2,
  Search,
  GitPullRequest,
  Users,
  BookOpen,
  Sliders,
  Sparkles,
  Code2,
  Upload,
  Check,
  XCircle,
  Clock,
  Send,
  Lock,
  Undo2,
} from "lucide-react";
import {
  AuthMe,
  LintReport,
  ProjectDetail,
  StandardsChangeRequest,
  WorkspaceSettings,
} from "@/lib/types";
import { api } from "@/lib/api";

interface NamingStandardsPanelProps {
  project: ProjectDetail | null;
  settings: WorkspaceSettings;
  lintReport: LintReport | null;
  currentUser?: AuthMe | null;
  onRefreshed: () => Promise<void>;
}

const ARCHITECT_PERSONAS = [
  { name: "Priya Nair", role: "Principal Data Architect" },
  { name: "Marcus Vance", role: "Lead Lakehouse Architect" },
  { name: "Elena Rostova", role: "Enterprise Data Modeler" },
  { name: "David Chen", role: "Domain Architect — Finance" },
];

type SubTab = "audit" | "glossary" | "modeling" | "guardrails" | "approvals" | "json";

export function NamingStandardsPanel({
  project,
  settings,
  lintReport,
  currentUser,
  onRefreshed,
}: NamingStandardsPanelProps) {
  const lockedToVerifiedUser = Boolean(currentUser?.authenticated && !currentUser?.allow_persona_switcher);
  const [subTab, setSubTab] = useState<SubTab>("glossary");
  const [selectedPersona, setSelectedPersona] = useState(ARCHITECT_PERSONAS[0]);
  const activePersona = lockedToVerifiedUser
    ? { name: currentUser!.display_name, role: currentUser!.role || "Data Architect" }
    : selectedPersona;
  const [draft, setDraft] = useState<Record<string, any>>(() =>
    structuredClone(settings.naming_standards)
  );
  const [changeRequests, setChangeRequests] = useState<StandardsChangeRequest[]>([]);
  const [minApprovals, setMinApprovals] = useState<number>(settings.standards_min_approvals || 2);
  const [searchTerm, setSearchTerm] = useState("");

  // Add-item form states
  const [newTerm, setNewTerm] = useState("");
  const [newAbbr, setNewAbbr] = useState("");
  const [newSuffix, setNewSuffix] = useState("");
  const [newSuffixDesc, setNewSuffixDesc] = useState("");
  const [newSuffixType, setNewSuffixType] = useState("");
  const [newRuleTitle, setNewRuleTitle] = useState("");
  const [newRuleLayer, setNewRuleLayer] = useState("GOLD");
  const [newRuleText, setNewRuleText] = useState("");
  const [newPiiKeyword, setNewPiiKeyword] = useState("");

  // Submit Change Request modal state
  const [showSubmitModal, setShowSubmitModal] = useState(false);
  const [crTitle, setCrTitle] = useState("");
  const [crRationale, setCrRationale] = useState("");
  const [submitting, setSubmitting] = useState(false);

  // Review state
  const [reviewComments, setReviewComments] = useState<Record<string, string>>({});
  const [fixing, setFixing] = useState(false);
  const [banner, setBanner] = useState<{ type: "info" | "success" | "error"; text: string } | null>(
    null
  );

  const loadChangeRequests = useCallback(async () => {
    try {
      const list = await api.listChangeRequests();
      setChangeRequests(list);
    } catch {}
  }, []);

  useEffect(() => {
    loadChangeRequests();
  }, [loadChangeRequests]);

  useEffect(() => {
    setDraft(structuredClone(settings.naming_standards));
    setMinApprovals(settings.standards_min_approvals || 2);
  }, [settings.naming_standards, settings.standards_min_approvals]);

  const hasUnsavedChanges = useMemo(() => {
    return JSON.stringify(draft) !== JSON.stringify(settings.naming_standards);
  }, [draft, settings.naming_standards]);

  const pendingCRs = useMemo(
    () => changeRequests.filter((cr) => cr.status === "PENDING_REVIEW"),
    [changeRequests]
  );

  const modelingRules = draft.modeling_rules || {
    identifier_styling: {
      global_case: "lowercase",
      bronze_word_separator: "none",
      silver_gold_word_separator: "underscore",
      apply_abbreviations_silver_gold: true,
    },
    bronze: { source_faithful_naming: true, raw_payload_type: "VARIANT", explode_nested_arrays: true, enable_change_data_feed: true, dedup_hash_column: "_record_hash" },
    silver: { methodology: "BUSINESS_RELATIONAL", require_audit_columns: true, enforce_pk_fk_rely: true, default_liquid_clustering: true, pii_detection_keywords: [] },
    gold: { methodology: "KIMBALL_STAR", auto_include_dim_date: true, default_dim_scd_type: "SCD2", scd2_tracking_columns: ["eff_strt_ts", "eff_end_ts", "curr_rec_ind"], require_metric_views_for_facts: true, tag_genie_ready: true },
    custom_ai_rules: [],
  };

  const stylingRule = {
    global_case: modelingRules.identifier_styling?.global_case || "lowercase",
    bronze_word_separator: modelingRules.identifier_styling?.bronze_word_separator || "none",
    silver_gold_word_separator: modelingRules.identifier_styling?.silver_gold_word_separator || "underscore",
    apply_abbreviations_silver_gold:
      modelingRules.identifier_styling?.apply_abbreviations_silver_gold ?? true,
  };

  const updateModelingRule = (
    layer: "identifier_styling" | "bronze" | "silver" | "gold",
    key: string,
    value: any
  ) => {
    setDraft((prev) => {
      const next = structuredClone(prev);
      next.modeling_rules = next.modeling_rules || {};
      next.modeling_rules[layer] = next.modeling_rules[layer] || {};
      next.modeling_rules[layer][key] = value;
      if (layer === "bronze" && key === "source_faithful_naming") {
        next.bronze_source_faithful = value;
      }
      if (layer === "identifier_styling" && key === "global_case") {
        next.case_style = value === "UPPERCASE" ? "UPPER_SNAKE_CASE" : "snake_case";
      }
      return next;
    });
  };

  // Live preview helper for Global Identifier Styling (mirrors backend naming_engine.py)
  const previewIdentifier = (sourceSample: string, target: "bronze" | "silver" | "gold") => {
    const applyCase = (s: string) =>
      stylingRule.global_case === "UPPERCASE"
        ? s.toUpperCase()
        : stylingRule.global_case === "lowercase"
        ? s.toLowerCase()
        : s;

    const splitTokens = (s: string) =>
      s
        .replace(/[^A-Za-z0-9]+/g, " ")
        .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
        .replace(/([A-Z]+)([A-Z][a-z])/g, "$1 $2")
        .trim()
        .split(/\s+/)
        .map((t) => t.toLowerCase())
        .filter(Boolean);

    if (target === "bronze") {
      if (stylingRule.bronze_word_separator === "underscore") {
        return applyCase(splitTokens(sourceSample).join("_"));
      }
      return applyCase(sourceSample.replace(/[^A-Za-z0-9_]+/g, ""));
    }

    const abbrevs: Record<string, string> = draft.abbreviations || {};
    let toks = splitTokens(sourceSample);
    const isBool = (toks[0] === "is" || toks[0] === "has") && toks.length > 1;
    if (isBool) toks = toks.slice(1);
    const mapped = toks.map((t) =>
      stylingRule.apply_abbreviations_silver_gold ? abbrevs[t] || t : t
    );
    if (isBool && !["flg", "ind", "flag", "indicator"].includes(mapped[mapped.length - 1])) {
      mapped.push(stylingRule.apply_abbreviations_silver_gold ? "ind" : "indicator");
    }
    const sep = stylingRule.silver_gold_word_separator === "underscore" ? "_" : "";
    const base = mapped.join(sep);
    if (target === "gold" && sourceSample === "orderHeader") {
      const pfx = draft.table_prefixes?.GOLD_FACT || "fact_";
      return applyCase(`${pfx}${base}`);
    }
    return applyCase(base);
  };

  // --- Glossary Actions (staged into draft) ---
  const addAbbreviation = () => {
    const t = newTerm.trim().toLowerCase();
    const a = newAbbr.trim().toLowerCase();
    if (!t || !a) return;
    setDraft((prev) => ({
      ...prev,
      abbreviations: { ...(prev.abbreviations || {}), [t]: a },
    }));
    setNewTerm("");
    setNewAbbr("");
  };

  const removeAbbreviation = (term: string) => {
    setDraft((prev) => {
      const next = { ...(prev.abbreviations || {}) };
      delete next[term];
      return { ...prev, abbreviations: next };
    });
  };

  const addClassWord = () => {
    const s = newSuffix.trim().toLowerCase().replace(/^_/, "");
    if (!s) return;
    setDraft((prev) => {
      const next: Record<string, any> = {
        ...prev,
        class_word_suffixes: {
          ...(prev.class_word_suffixes || {}),
          [s]: newSuffixDesc.trim() || "Corporate class word suffix",
        },
      };
      if (newSuffixType.trim()) {
        next.type_standards = {
          ...(prev.type_standards || {}),
          [s]: newSuffixType.trim().toUpperCase(),
        };
      }
      return next;
    });
    setNewSuffix("");
    setNewSuffixDesc("");
    setNewSuffixType("");
  };

  const removeClassWord = (suffix: string) => {
    setDraft((prev) => {
      const nextCw = { ...(prev.class_word_suffixes || {}) };
      const nextTs = { ...(prev.type_standards || {}) };
      delete nextCw[suffix];
      delete nextTs[suffix];
      return { ...prev, class_word_suffixes: nextCw, type_standards: nextTs };
    });
  };

  const handleCsvUpload = async (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await api.importGlossaryCsv(fd);
      setDraft((prev) => ({
        ...prev,
        abbreviations: { ...(prev.abbreviations || {}), ...res.abbreviations },
      }));
      setBanner({
        type: "info",
        text: `Staged ${res.count} glossary abbreviations into your Draft. Submit a Change Request for 2-architect approval to activate.`,
      });
    } catch (e: any) {
      setBanner({ type: "error", text: e.message || "CSV import failed" });
    }
  };

  // --- Custom AI Guardrails ---
  const addGuardrail = () => {
    if (!newRuleTitle.trim() || !newRuleText.trim()) return;
    setDraft((prev) => {
      const next = structuredClone(prev);
      next.modeling_rules = next.modeling_rules || {};
      const list = next.modeling_rules.custom_ai_rules || [];
      list.push({
        id: `rule-${Date.now()}`,
        title: newRuleTitle.trim(),
        layer: newRuleLayer,
        rule_text: newRuleText.trim(),
        enabled: true,
      });
      next.modeling_rules.custom_ai_rules = list;
      return next;
    });
    setNewRuleTitle("");
    setNewRuleText("");
  };

  const toggleGuardrail = (id: string) => {
    setDraft((prev) => {
      const next = structuredClone(prev);
      next.modeling_rules.custom_ai_rules = (next.modeling_rules.custom_ai_rules || []).map((r: any) =>
        r.id === id ? { ...r, enabled: !r.enabled } : r
      );
      return next;
    });
  };

  const deleteGuardrail = (id: string) => {
    setDraft((prev) => {
      const next = structuredClone(prev);
      next.modeling_rules.custom_ai_rules = (next.modeling_rules.custom_ai_rules || []).filter(
        (r: any) => r.id !== id
      );
      return next;
    });
  };

  // --- Governance Submission & Peer Review ---
  const handleSubmitCR = async () => {
    setSubmitting(true);
    setBanner(null);
    try {
      const cr = await api.submitChangeRequest({
        title: crTitle.trim() || "Enterprise Standards & Modeling Rules Update",
        rationale: crRationale.trim(),
        proposed_by: activePersona.name,
        proposed_standards: draft,
      });
      setShowSubmitModal(false);
      setCrTitle("");
      setCrRationale("");
      setDraft(structuredClone(settings.naming_standards));
      await loadChangeRequests();
      setSubTab("approvals");
      setBanner({
        type: "success",
        text: `Change Request "${cr.title}" submitted by ${activePersona.name}. Requires ${cr.min_approvals} distinct peer architect approvals before becoming active in the Studio.`,
      });
    } catch (e: any) {
      setBanner({ type: "error", text: e.message || "Could not submit change request" });
    } finally {
      setSubmitting(false);
    }
  };

  const handleReview = async (crId: string, decision: "APPROVED" | "REJECTED") => {
    setBanner(null);
    try {
      const res = await api.reviewChangeRequest(crId, {
        reviewer_name: activePersona.name,
        reviewer_role: activePersona.role,
        decision,
        comment: reviewComments[crId] || "",
      });
      setReviewComments((prev) => ({ ...prev, [crId]: "" }));
      await loadChangeRequests();
      if (res.activated) {
        await onRefreshed();
        setBanner({
          type: "success",
          text: `Quorum met (${res.change_request.approved_count}/${res.change_request.min_approvals})! Standards promoted to Active Published ${res.active_version} and workspace re-linted.`,
        });
      } else if (decision === "REJECTED") {
        setBanner({
          type: "info",
          text: `Change Request rejected by ${activePersona.name}. Active Published standards remain unchanged.`,
        });
      } else {
        setBanner({
          type: "info",
          text: `Approved by ${activePersona.name} (${res.change_request.approved_count}/${res.change_request.min_approvals}). Waiting for ${
            res.change_request.min_approvals - res.change_request.approved_count
          } more distinct architect approval(s) before activation.`,
        });
      }
    } catch (e: any) {
      setBanner({ type: "error", text: e.message || "Review failed" });
    }
  };

  const handleUpdateQuorum = async (val: number) => {
    const safe = Math.max(2, val);
    setMinApprovals(safe);
    const res = await api.updateGovernancePolicy(safe);
    await onRefreshed();
    setBanner({ type: "info", text: res.message });
  };

  const handleAutoStandardize = async () => {
    if (!project) return;
    setFixing(true);
    setBanner(null);
    try {
      const res = await api.autoStandardize(project.id);
      await onRefreshed();
      setBanner({
        type: "success",
        text: `Applied ${res.changes_applied} standardizations to Bronze/Silver/Gold using Active Published ${settings.standards_version}.`,
      });
    } finally {
      setFixing(false);
    }
  };

  const filteredAbbrevs = useMemo(() => {
    const entries = Object.entries((draft.abbreviations || {}) as Record<string, string>);
    if (!searchTerm.trim()) return entries.sort((a, b) => a[0].localeCompare(b[0]));
    const q = searchTerm.toLowerCase();
    return entries
      .filter(([k, v]) => k.includes(q) || v.includes(q))
      .sort((a, b) => a[0].localeCompare(b[0]));
  }, [draft.abbreviations, searchTerm]);

  return (
    <div className="flex h-full w-full flex-col bg-[#090d16] overflow-hidden">
      {/* Top Governance Status & Acting Architect Bar */}
      <div className="shrink-0 border-b border-slate-800 bg-[#0d1424] px-5 py-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-500/15 border border-emerald-500/40 text-emerald-300">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-bold text-white">
                  Standards & Data Modeling Rules Studio
                </h2>
                <span className="rounded-full bg-emerald-500/15 border border-emerald-500/40 px-2 py-0.5 text-[10px] font-bold text-emerald-300">
                  Active Published {settings.standards_version}
                </span>
                <span className="inline-flex items-center gap-1 rounded-full bg-indigo-500/15 border border-indigo-500/40 px-2 py-0.5 text-[10px] font-semibold text-indigo-200">
                  <Lock className="h-2.5 w-2.5" /> Quorum: {minApprovals}+ Architects Required
                </span>
              </div>
              <p className="text-[11px] text-slate-400">
                All additions, edits, or deletions to corporate naming standards & modeling rules go through peer architect review before activating across the studio.
              </p>
            </div>
          </div>

          {/* Acting Architect Persona Switcher + Quorum selector */}
          <div className="flex items-center gap-2.5 text-xs">
            <div className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5">
              <Users className="h-3.5 w-3.5 text-indigo-400" />
              {lockedToVerifiedUser ? (
                <>
                  <span className="text-[11px] text-slate-400">Signed in as:</span>
                  <span className="text-xs font-semibold text-emerald-300">{activePersona.name}</span>
                  <span className="rounded bg-emerald-500/15 border border-emerald-400/30 px-1.5 py-0.5 text-[9.5px] font-mono text-emerald-300">
                    VERIFIED
                  </span>
                </>
              ) : (
                <>
                  <span className="text-[11px] text-slate-400">Acting Architect:</span>
                  <select
                    value={selectedPersona.name}
                    onChange={(e) => {
                      const found = ARCHITECT_PERSONAS.find((p) => p.name === e.target.value);
                      if (found) setSelectedPersona(found);
                    }}
                    className="bg-transparent text-xs font-semibold text-white focus:outline-none"
                  >
                    {ARCHITECT_PERSONAS.map((p) => (
                      <option key={p.name} value={p.name} className="bg-slate-900">
                        {p.name} ({p.role.split(" ")[0]})
                      </option>
                    ))}
                  </select>
                </>
              )}
            </div>

            <div className="hidden xl:flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-900/70 px-2.5 py-1.5">
              <span className="text-[11px] text-slate-400">Min Approvals:</span>
              <select
                value={minApprovals}
                onChange={(e) => handleUpdateQuorum(Number(e.target.value))}
                className="bg-transparent text-xs font-bold text-indigo-300 focus:outline-none"
              >
                {[2, 3, 4].map((n) => (
                  <option key={n} value={n} className="bg-slate-900">
                    {n} Architects
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>

        {/* Sub-tab navigation */}
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1">
            {[
              ["glossary", "Glossary & Class Words", BookOpen],
              ["modeling", "Medallion Modeling Rules", Sliders],
              ["guardrails", "AI Architecture Guardrails", Sparkles],
              ["approvals", `Approval Queue (${pendingCRs.length})`, GitPullRequest],
              ["audit", `Compliance Audit (${lintReport?.overall_score ?? 100}%)`, ShieldCheck],
              ["json", "JSON Snapshot", Code2],
            ].map(([key, label, Icon]: any) => (
              <button
                key={key}
                onClick={() => setSubTab(key)}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                  subTab === key
                    ? "bg-indigo-600 text-white shadow"
                    : key === "approvals" && pendingCRs.length > 0
                    ? "border border-amber-500/40 bg-amber-500/15 text-amber-200 hover:bg-amber-500/25"
                    : "text-slate-400 hover:bg-slate-800/70 hover:text-slate-100"
                }`}
              >
                <Icon className="h-3.5 w-3.5" /> {label}
              </button>
            ))}
          </div>

          {/* Staged Draft Call-To-Action */}
          {hasUnsavedChanges && (
            <div className="flex items-center gap-2 rounded-lg border border-amber-500/50 bg-amber-950/40 px-3 py-1">
              <span className="text-[11px] font-semibold text-amber-200">
                Draft Modified (Not Active Yet)
              </span>
              <button
                onClick={() => setDraft(structuredClone(settings.naming_standards))}
                className="inline-flex items-center gap-1 rounded px-2 py-1 text-[11px] text-slate-300 hover:bg-slate-800"
              >
                <Undo2 className="h-3 w-3" /> Discard
              </button>
              <button
                onClick={() => setShowSubmitModal(true)}
                className="inline-flex items-center gap-1 rounded-md bg-amber-500 px-3 py-1 text-[11px] font-bold text-slate-950 hover:bg-amber-400"
              >
                <Send className="h-3 w-3" /> Submit for {minApprovals}-Architect Approval
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Feedback Banner */}
      {banner && (
        <div
          className={`mx-5 mt-3 rounded-lg border px-4 py-2.5 text-xs flex items-center justify-between ${
            banner.type === "error"
              ? "border-rose-500/40 bg-rose-950/40 text-rose-200"
              : banner.type === "success"
              ? "border-emerald-500/40 bg-emerald-950/40 text-emerald-200"
              : "border-indigo-500/40 bg-indigo-950/40 text-indigo-200"
          }`}
        >
          <span>{banner.text}</span>
          <button onClick={() => setBanner(null)} className="text-xs opacity-70 hover:opacity-100">
            Dismiss
          </button>
        </div>
      )}

      {/* Main Content Body */}
      <div className="flex-1 overflow-y-auto p-5">
        {/* TAB 1: GLOSSARY & CLASS WORDS */}
        {subTab === "glossary" && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            {/* Enterprise Abbreviations Table */}
            <div className="rounded-xl border border-slate-800 bg-[#0d1424] flex flex-col overflow-hidden">
              <div className="border-b border-slate-800 px-4 py-3 flex items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-bold text-white">
                    Enterprise Business Glossary & Abbreviations ({Object.keys(draft.abbreviations || {}).length})
                  </h3>
                  <p className="text-[11px] text-slate-400">
                    Deterministically applied when promoting Bronze Hydrate → Silver & Gold
                  </p>
                </div>
                <label className="cursor-pointer inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-[11px] font-medium text-slate-200 hover:border-indigo-400">
                  <Upload className="h-3 w-3 text-indigo-400" /> Import CSV
                  <input
                    type="file"
                    accept=".csv"
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) handleCsvUpload(f);
                    }}
                  />
                </label>
              </div>

              {/* Add Row */}
              <div className="border-b border-slate-800/80 bg-slate-950/50 p-3 flex items-center gap-2 text-xs">
                <input
                  value={newTerm}
                  onChange={(e) => setNewTerm(e.target.value)}
                  placeholder="Business word (e.g. subscription)"
                  className="flex-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
                />
                <input
                  value={newAbbr}
                  onChange={(e) => setNewAbbr(e.target.value)}
                  placeholder="Abbrev (e.g. subscr)"
                  className="w-36 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-mono text-emerald-300"
                />
                <button
                  onClick={addAbbreviation}
                  className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 font-semibold text-white hover:bg-indigo-500"
                >
                  <Plus className="h-3.5 w-3.5" /> Add
                </button>
              </div>

              <div className="px-3 py-2 border-b border-slate-800/70">
                <div className="relative">
                  <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
                  <input
                    value={searchTerm}
                    onChange={(e) => setSearchTerm(e.target.value)}
                    placeholder="Search terms or abbreviations..."
                    className="w-full rounded-lg border border-slate-800 bg-slate-950 pl-8 pr-3 py-1.5 text-xs text-white focus:border-indigo-500 focus:outline-none"
                  />
                </div>
              </div>

              <div className="max-h-[420px] overflow-y-auto divide-y divide-slate-800/60 text-xs">
                {filteredAbbrevs.map(([term, abbr]) => (
                  <div
                    key={term}
                    className="flex items-center justify-between px-4 py-2 hover:bg-slate-900/50"
                  >
                    <span className="text-slate-200 font-medium capitalize">{term}</span>
                    <div className="flex items-center gap-3">
                      <span className="rounded bg-indigo-500/15 border border-indigo-500/30 px-2 py-0.5 font-mono text-[11px] text-indigo-300">
                        {abbr}
                      </span>
                      <button
                        onClick={() => removeAbbreviation(term)}
                        className="text-slate-600 hover:text-rose-400"
                        title="Stage removal"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* Class Words & Platform Data Type Standards */}
            <div className="rounded-xl border border-slate-800 bg-[#0d1424] flex flex-col overflow-hidden">
              <div className="border-b border-slate-800 px-4 py-3">
                <h3 className="text-sm font-bold text-white">
                  Class Word Suffixes &amp; Platform Type Standards
                </h3>
                <p className="text-[11px] text-slate-400">
                  Enforce standard suffixes (`_amt`, `_dt`, `_key`) and their baseline data types (auto-adapted per target platform)
                </p>
              </div>

              <div className="border-b border-slate-800/80 bg-slate-950/50 p-3 grid grid-cols-12 gap-2 text-xs">
                <input
                  value={newSuffix}
                  onChange={(e) => setNewSuffix(e.target.value)}
                  placeholder="Suffix (e.g. rt)"
                  className="col-span-3 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1.5 font-mono text-white"
                />
                <input
                  value={newSuffixDesc}
                  onChange={(e) => setNewSuffixDesc(e.target.value)}
                  placeholder="Definition (e.g. Exchange rate)"
                  className="col-span-4 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1.5 text-white"
                />
                <input
                  value={newSuffixType}
                  onChange={(e) => setNewSuffixType(e.target.value)}
                  placeholder="Type (DECIMAL(10,4))"
                  className="col-span-3 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1.5 font-mono text-sky-300"
                />
                <button
                  onClick={addClassWord}
                  className="col-span-2 inline-flex items-center justify-center gap-1 rounded-lg bg-indigo-600 px-2 py-1.5 font-semibold text-white hover:bg-indigo-500"
                >
                  <Plus className="h-3.5 w-3.5" /> Add
                </button>
              </div>

              <div className="max-h-[465px] overflow-y-auto divide-y divide-slate-800/60 text-xs">
                {Object.entries((draft.class_word_suffixes || {}) as Record<string, string>).map(
                  ([suffix, desc]) => {
                    const dtype = (draft.type_standards || {})[suffix] || "Any";
                    return (
                      <div
                        key={suffix}
                        className="flex items-center justify-between gap-2 px-4 py-2.5 hover:bg-slate-900/50"
                      >
                        <div className="min-w-0">
                          <span className="font-mono font-bold text-amber-300">_{suffix}</span>
                          <span className="ml-2 text-slate-300">{desc}</span>
                        </div>
                        <div className="flex items-center gap-2 shrink-0">
                          <span className="rounded bg-sky-500/15 border border-sky-500/30 px-2 py-0.5 font-mono text-[10.5px] text-sky-300">
                            {dtype}
                          </span>
                          <button
                            onClick={() => removeClassWord(suffix)}
                            className="text-slate-600 hover:text-rose-400"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                    );
                  }
                )}
              </div>
            </div>
          </div>
        )}

        {/* TAB 2: MEDALLION DATA MODELING RULES */}
        {subTab === "modeling" && (
          <div className="space-y-5">
            {/* GLOBAL TABLE & FIELD NAMING STYLE CARD */}
            <div className="rounded-xl border border-indigo-500/40 bg-[#0d1424] p-5 text-xs space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
                <div>
                  <h3 className="text-sm font-bold text-white">
                    Global Table &amp; Field Naming Style (Applies Across All Platforms &amp; Layers)
                  </h3>
                  <p className="text-[11px] text-slate-400 mt-0.5">
                    Configure global casing (`lowercase` / `UPPERCASE`) and word-separation rules for Bronze vs. Silver & Gold. Changes require {minApprovals}-architect peer approval.
                  </p>
                </div>
                <span className="rounded-full bg-indigo-500/20 border border-indigo-500/40 px-2.5 py-0.5 text-[10.5px] font-semibold text-indigo-200">
                  Global Standard Setting
                </span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
                <div>
                  <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                    Global Identifier Casing
                  </label>
                  <select
                    value={stylingRule.global_case}
                    onChange={(e) =>
                      updateModelingRule("identifier_styling", "global_case", e.target.value)
                    }
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-mono text-white"
                  >
                    <option value="lowercase">lowercase (Lakehouse default)</option>
                    <option value="UPPERCASE">UPPERCASE (All tables & fields)</option>
                    <option value="preserve">Preserve Source Case (Bronze)</option>
                  </select>
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                    Bronze Layer Word Separator
                  </label>
                  <select
                    value={stylingRule.bronze_word_separator}
                    onChange={(e) =>
                      updateModelingRule("identifier_styling", "bronze_word_separator", e.target.value)
                    }
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white"
                  >
                    <option value="none">No Extra Underscores (productName → productname)</option>
                    <option value="underscore">Insert Underscores (productName → product_name)</option>
                  </select>
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-slate-300 mb-1">
                    Silver & Gold Word Separator
                  </label>
                  <select
                    value={stylingRule.silver_gold_word_separator}
                    onChange={(e) =>
                      updateModelingRule(
                        "identifier_styling",
                        "silver_gold_word_separator",
                        e.target.value
                      )
                    }
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white"
                  >
                    <option value="underscore">Auto Underscore Between Words (product_name)</option>
                    <option value="none">No Underscore Separator (productname)</option>
                  </select>
                </div>

                <label className="flex items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-900/70 px-3 py-2 cursor-pointer">
                  <div>
                    <div className="font-semibold text-white text-[11px]">
                      Auto-Abbreviate Silver/Gold
                    </div>
                    <div className="text-[10px] text-slate-400">
                      Use Glossary (`product_name` vs `prod_nm`)
                    </div>
                  </div>
                  <input
                    type="checkbox"
                    checked={Boolean(stylingRule.apply_abbreviations_silver_gold)}
                    onChange={(e) =>
                      updateModelingRule(
                        "identifier_styling",
                        "apply_abbreviations_silver_gold",
                        e.target.checked
                      )
                    }
                    className="h-4 w-4 accent-indigo-500"
                  />
                </label>
              </div>

              {/* Live Real-Time Transformation Preview */}
              <div className="rounded-lg border border-slate-800 bg-[#070b14] overflow-hidden">
                <div className="bg-slate-900/80 px-3 py-1.5 text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">
                  Live Naming Transformation Preview
                </div>
                <table className="w-full text-left font-mono text-[11px]">
                  <thead className="border-b border-slate-800 text-[10px] text-slate-500">
                    <tr>
                      <th className="px-3 py-1.5">Source Input</th>
                      <th className="px-3 py-1.5 text-amber-300">Bronze Hydrate Output</th>
                      <th className="px-3 py-1.5 text-sky-300">Silver Output</th>
                      <th className="px-3 py-1.5 text-yellow-300">Gold Output</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {["productName", "customerAccountNumber", "isPriorityShipment", "orderHeader"].map(
                      (sample) => (
                        <tr key={sample}>
                          <td className="px-3 py-1.5 text-slate-300">{sample}</td>
                          <td className="px-3 py-1.5 text-amber-200">
                            {previewIdentifier(sample, "bronze")}
                          </td>
                          <td className="px-3 py-1.5 text-sky-200">
                            {previewIdentifier(sample, "silver")}
                          </td>
                          <td className="px-3 py-1.5 text-yellow-200">
                            {previewIdentifier(sample, "gold")}
                          </td>
                        </tr>
                      )
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 text-xs">
              {/* BRONZE RULES CARD */}
              <div className="rounded-xl border border-amber-500/40 bg-[#0d1424] p-4 space-y-3">
                <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
                  <span className="font-bold text-amber-300 text-sm">1. Bronze Layer Rules</span>
                  <span className="rounded bg-amber-500/15 px-2 py-0.5 text-[10px] text-amber-200">
                    Raw & Hydrate
                  </span>
                </div>

                <label className="flex items-center justify-between gap-2 rounded-lg bg-slate-900/70 p-2.5 cursor-pointer">
                  <div>
                    <div className="font-semibold text-white">Source-Faithful Hydrate Naming</div>
                    <div className="text-[10.5px] text-slate-400">
                      Preserve exact source system table & column names
                    </div>
                  </div>
                  <input
                    type="checkbox"
                    checked={Boolean(modelingRules.bronze?.source_faithful_naming)}
                    onChange={(e) =>
                      updateModelingRule("bronze", "source_faithful_naming", e.target.checked)
                    }
                    className="h-4 w-4 accent-amber-500"
                  />
                </label>

                <label className="flex items-center justify-between gap-2 rounded-lg bg-slate-900/70 p-2.5 cursor-pointer">
                  <div>
                    <div className="font-semibold text-white">Explode Nested JSON/XML Arrays</div>
                    <div className="text-[10.5px] text-slate-400">
                      Split repeating arrays into child Bronze Hydrate tables
                    </div>
                  </div>
                  <input
                    type="checkbox"
                    checked={Boolean(modelingRules.bronze?.explode_nested_arrays)}
                    onChange={(e) =>
                      updateModelingRule("bronze", "explode_nested_arrays", e.target.checked)
                    }
                    className="h-4 w-4 accent-amber-500"
                  />
                </label>

                <div>
                  <label className="block text-[11px] text-slate-400 mb-1">
                    Bronze Raw Payload Column Type
                  </label>
                  <select
                    value={modelingRules.bronze?.raw_payload_type || "VARIANT"}
                    onChange={(e) => updateModelingRule("bronze", "raw_payload_type", e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-white"
                  >
                    <option value="VARIANT">VARIANT (Semi-Structured · maps to JSON/JSONB)</option>
                    <option value="STRING">STRING (Raw UTF-8 Payload)</option>
                    <option value="BINARY">BINARY (Opaque Bytes)</option>
                  </select>
                </div>

                <div>
                  <label className="block text-[11px] text-slate-400 mb-1">
                    Catalog / Database Template (Bronze)
                  </label>
                  <input
                    value={draft.catalog_templates?.BRONZE_RAW || "{env}_bronze"}
                    onChange={(e) =>
                      setDraft((prev) => ({
                        ...prev,
                        catalog_templates: {
                          ...(prev.catalog_templates || {}),
                          BRONZE_RAW: e.target.value,
                          BRONZE_HYDRATE: e.target.value,
                        },
                      }))
                    }
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-amber-200"
                  />
                </div>
              </div>

              {/* SILVER RULES CARD */}
              <div className="rounded-xl border border-sky-500/40 bg-[#0d1424] p-4 space-y-3">
                <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
                  <span className="font-bold text-sky-300 text-sm">2. Silver Layer Rules</span>
                  <span className="rounded bg-sky-500/15 px-2 py-0.5 text-[10px] text-sky-200">
                    Business Relational
                  </span>
                </div>

                <label className="flex items-center justify-between gap-2 rounded-lg bg-slate-900/70 p-2.5 cursor-pointer">
                  <div>
                    <div className="font-semibold text-white">Require Corporate Audit Columns</div>
                    <div className="text-[10.5px] text-slate-400">
                      Auto-add eff_strt_ts, load_ts, src_sys_cd
                    </div>
                  </div>
                  <input
                    type="checkbox"
                    checked={Boolean(modelingRules.silver?.require_audit_columns)}
                    onChange={(e) =>
                      updateModelingRule("silver", "require_audit_columns", e.target.checked)
                    }
                    className="h-4 w-4 accent-sky-500"
                  />
                </label>

                <label className="flex items-center justify-between gap-2 rounded-lg bg-slate-900/70 p-2.5 cursor-pointer">
                  <div>
                    <div className="font-semibold text-white">Enforce PK/FK RELY Constraints</div>
                    <div className="text-[10.5px] text-slate-400">
                      Emit NOT ENFORCED / RELY keys where supported by target dialect
                    </div>
                  </div>
                  <input
                    type="checkbox"
                    checked={Boolean(modelingRules.silver?.enforce_pk_fk_rely)}
                    onChange={(e) =>
                      updateModelingRule("silver", "enforce_pk_fk_rely", e.target.checked)
                    }
                    className="h-4 w-4 accent-sky-500"
                  />
                </label>

                <div>
                  <label className="block text-[11px] text-slate-400 mb-1">
                    Catalog / Database Template (Silver)
                  </label>
                  <input
                    value={draft.catalog_templates?.SILVER || "{env}_silver"}
                    onChange={(e) =>
                      setDraft((prev) => ({
                        ...prev,
                        catalog_templates: { ...(prev.catalog_templates || {}), SILVER: e.target.value },
                      }))
                    }
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-sky-200"
                  />
                </div>

                <div>
                  <label className="block text-[11px] text-slate-400 mb-1">
                    PII Auto-Detection Keywords (Auto-Tags Columns &amp; Governance Metadata)
                  </label>
                  <div className="flex flex-wrap gap-1 mb-2">
                    {(modelingRules.silver?.pii_detection_keywords || []).map((kw: string) => (
                      <span
                        key={kw}
                        className="inline-flex items-center gap-1 rounded bg-rose-500/15 border border-rose-500/30 px-2 py-0.5 text-[10.5px] font-mono text-rose-200"
                      >
                        {kw}
                        <button
                          onClick={() =>
                            updateModelingRule(
                              "silver",
                              "pii_detection_keywords",
                              (modelingRules.silver?.pii_detection_keywords || []).filter(
                                (k: string) => k !== kw
                              )
                            )
                          }
                          className="hover:text-white"
                        >
                          ×
                        </button>
                      </span>
                    ))}
                  </div>
                  <div className="flex gap-1.5">
                    <input
                      value={newPiiKeyword}
                      onChange={(e) => setNewPiiKeyword(e.target.value)}
                      placeholder="Add keyword (e.g. passport)"
                      className="flex-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-white"
                    />
                    <button
                      onClick={() => {
                        const kw = newPiiKeyword.trim().toLowerCase();
                        if (!kw) return;
                        const curr = modelingRules.silver?.pii_detection_keywords || [];
                        if (!curr.includes(kw)) {
                          updateModelingRule("silver", "pii_detection_keywords", [...curr, kw]);
                        }
                        setNewPiiKeyword("");
                      }}
                      className="rounded-lg bg-slate-800 px-2.5 py-1 text-white hover:bg-slate-700"
                    >
                      Add
                    </button>
                  </div>
                </div>
              </div>

              {/* GOLD KIMBALL RULES CARD */}
              <div className="rounded-xl border border-yellow-400/40 bg-[#0d1424] p-4 space-y-3">
                <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
                  <span className="font-bold text-yellow-300 text-sm">3. Gold Presentation Rules</span>
                  <span className="rounded bg-yellow-400/15 px-2 py-0.5 text-[10px] text-yellow-200">
                    Kimball Star + Metrics
                  </span>
                </div>

                <label className="flex items-center justify-between gap-2 rounded-lg bg-slate-900/70 p-2.5 cursor-pointer">
                  <div>
                    <div className="font-semibold text-white">Auto-Include Conformed `dim_date`</div>
                    <div className="text-[10.5px] text-slate-400">
                      Link every Gold Fact table to enterprise Date Dimension
                    </div>
                  </div>
                  <input
                    type="checkbox"
                    checked={Boolean(modelingRules.gold?.auto_include_dim_date)}
                    onChange={(e) =>
                      updateModelingRule("gold", "auto_include_dim_date", e.target.checked)
                    }
                    className="h-4 w-4 accent-yellow-400"
                  />
                </label>

                <label className="flex items-center justify-between gap-2 rounded-lg bg-slate-900/70 p-2.5 cursor-pointer">
                  <div>
                    <div className="font-semibold text-white">Require Semantic Metric Views for Facts</div>
                    <div className="text-[10.5px] text-slate-400">
                      Generate governed Genie/AI-BI YAML Metric Views
                    </div>
                  </div>
                  <input
                    type="checkbox"
                    checked={Boolean(modelingRules.gold?.require_metric_views_for_facts)}
                    onChange={(e) =>
                      updateModelingRule("gold", "require_metric_views_for_facts", e.target.checked)
                    }
                    className="h-4 w-4 accent-yellow-400"
                  />
                </label>

                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block text-[11px] text-slate-400 mb-1">Default Dim SCD</label>
                    <select
                      value={modelingRules.gold?.default_dim_scd_type || "SCD2"}
                      onChange={(e) =>
                        updateModelingRule("gold", "default_dim_scd_type", e.target.value)
                      }
                      className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-white"
                    >
                      <option value="SCD2">SCD Type 2 (History)</option>
                      <option value="SCD1">SCD Type 1 (Overwrite)</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-[11px] text-slate-400 mb-1">Gold Catalog</label>
                    <input
                      value={draft.catalog_templates?.GOLD || "{env}_gold"}
                      onChange={(e) =>
                        setDraft((prev) => ({
                          ...prev,
                          catalog_templates: { ...(prev.catalog_templates || {}), GOLD: e.target.value },
                        }))
                      }
                      className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-mono text-yellow-200"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-3 gap-2">
                  {[
                    ["GOLD_DIM", "Dim Prefix"],
                    ["GOLD_FACT", "Fact Prefix"],
                    ["GOLD_METRIC_VIEW", "Metric Prefix"],
                  ].map(([k, lbl]) => (
                    <div key={k}>
                      <label className="block text-[10px] text-slate-400 mb-1">{lbl}</label>
                      <input
                        value={draft.table_prefixes?.[k] || ""}
                        onChange={(e) =>
                          setDraft((prev) => ({
                            ...prev,
                            table_prefixes: { ...(prev.table_prefixes || {}), [k]: e.target.value },
                          }))
                        }
                        className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 font-mono text-[11px] text-white"
                      />
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* TAB 3: CUSTOM AI ARCHITECTURE GUARDRAILS */}
        {subTab === "guardrails" && (
          <div className="max-w-4xl mx-auto space-y-4 text-xs">
            <div className="rounded-xl border border-indigo-500/30 bg-[#0d1424] p-4 space-y-3">
              <h3 className="text-sm font-bold text-white flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-indigo-400" />
                Add Enterprise AI Modeling Rule (Injected into AI Architect & MCP Server)
              </h3>
              <div className="grid grid-cols-12 gap-2.5">
                <input
                  value={newRuleTitle}
                  onChange={(e) => setNewRuleTitle(e.target.value)}
                  placeholder="Rule title (e.g. Multi-Currency Fact Mandate)"
                  className="col-span-8 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
                />
                <select
                  value={newRuleLayer}
                  onChange={(e) => setNewRuleLayer(e.target.value)}
                  className="col-span-4 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
                >
                  <option value="ALL">All Layers</option>
                  <option value="BRONZE">Bronze Raw & Hydrate</option>
                  <option value="SILVER">Silver Relational</option>
                  <option value="GOLD">Gold Kimball & Metric Views</option>
                </select>
              </div>
              <textarea
                rows={2}
                value={newRuleText}
                onChange={(e) => setNewRuleText(e.target.value)}
                placeholder="Describe the architectural rule in plain English (e.g. Every Gold Fact table storing monetary values must include curr_cd and cluster by date_key)..."
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
              />
              <button
                onClick={addGuardrail}
                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 font-semibold text-white hover:bg-indigo-500"
              >
                <Plus className="h-3.5 w-3.5" /> Add Rule to Draft
              </button>
            </div>

            <div className="space-y-2.5">
              {(modelingRules.custom_ai_rules || []).map((rule: any) => (
                <div
                  key={rule.id}
                  className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 flex items-start justify-between gap-4"
                >
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="rounded bg-indigo-500/20 border border-indigo-500/30 px-2 py-0.5 text-[10px] font-bold text-indigo-300">
                        {rule.layer}
                      </span>
                      <span className="font-bold text-white text-sm">{rule.title}</span>
                      {!rule.enabled && (
                        <span className="text-[10px] text-slate-500 italic">(Disabled)</span>
                      )}
                    </div>
                    <p className="text-slate-300 leading-relaxed">{rule.rule_text}</p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <input
                      type="checkbox"
                      checked={Boolean(rule.enabled)}
                      onChange={() => toggleGuardrail(rule.id)}
                      className="h-4 w-4 accent-indigo-500 cursor-pointer"
                      title="Enable/Disable rule"
                    />
                    <button
                      onClick={() => deleteGuardrail(rule.id)}
                      className="rounded p-1 text-slate-500 hover:text-rose-400"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* TAB 4: MULTI-ARCHITECT APPROVAL QUEUE */}
        {subTab === "approvals" && (
          <div className="max-w-5xl mx-auto space-y-4 text-xs">
            {changeRequests.length === 0 ? (
              <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-10 text-center space-y-2">
                <GitPullRequest className="mx-auto h-8 w-8 text-slate-600" />
                <div className="text-sm font-semibold text-slate-300">
                  No Standards Change Requests Yet
                </div>
                <p className="text-slate-500 max-w-md mx-auto">
                  Edit any abbreviation, class word, Medallion modeling rule, or AI guardrail in the other tabs, then click{" "}
                  <strong>Submit for {minApprovals}-Architect Approval</strong> to test the peer review workflow.
                </p>
              </div>
            ) : (
              changeRequests.map((cr) => {
                const isProposer = cr.proposed_by.toLowerCase() === activePersona.name.toLowerCase();
                const alreadyVoted = cr.approvals.some(
                  (a) => a.reviewer_name.toLowerCase() === activePersona.name.toLowerCase()
                );
                const pct = Math.min(100, Math.round((cr.approved_count / cr.min_approvals) * 100));

                return (
                  <div
                    key={cr.id}
                    className={`rounded-xl border bg-[#0d1424] overflow-hidden ${
                      cr.status === "PENDING_REVIEW"
                        ? "border-amber-500/40"
                        : cr.status === "APPROVED"
                        ? "border-emerald-500/40"
                        : "border-slate-800"
                    }`}
                  >
                    <div className="border-b border-slate-800 px-5 py-3.5 flex flex-wrap items-center justify-between gap-3 bg-slate-900/60">
                      <div>
                        <div className="flex items-center gap-2">
                          <span
                            className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[10px] font-bold ${
                              cr.status === "PENDING_REVIEW"
                                ? "bg-amber-500/20 text-amber-300"
                                : cr.status === "APPROVED"
                                ? "bg-emerald-500/20 text-emerald-300"
                                : "bg-rose-500/20 text-rose-300"
                            }`}
                          >
                            {cr.status === "PENDING_REVIEW" && <Clock className="h-3 w-3" />}
                            {cr.status === "APPROVED" && <CheckCircle2 className="h-3 w-3" />}
                            {cr.status === "REJECTED" && <XCircle className="h-3 w-3" />}
                            {cr.status}
                          </span>
                          <span className="text-sm font-bold text-white">{cr.title}</span>
                          <span className="font-mono text-[11px] text-slate-400">
                            {cr.base_version} → {cr.target_version}
                          </span>
                        </div>
                        <div className="text-[11px] text-slate-400 mt-1">
                          Proposed by <strong className="text-slate-200">{cr.proposed_by}</strong>
                          {cr.rationale ? ` · Rationale: ${cr.rationale}` : ""}
                        </div>
                      </div>

                      {/* Quorum Progress */}
                      <div className="w-52">
                        <div className="flex items-center justify-between text-[11px] mb-1">
                          <span className="text-slate-400">Peer Approvals</span>
                          <span className="font-bold text-emerald-300">
                            {cr.approved_count} / {cr.min_approvals} Required
                          </span>
                        </div>
                        <div className="h-2 rounded-full bg-slate-800 overflow-hidden">
                          <div
                            className="h-full bg-emerald-500 transition-all"
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      </div>
                    </div>

                    {/* Structured Visual Diff Table */}
                    <div className="p-5 space-y-4">
                      <div>
                        <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-2">
                          Structured Change Diff ({cr.diff_summary.length} changes)
                        </div>
                        <div className="rounded-lg border border-slate-800 overflow-hidden">
                          <table className="w-full text-left text-[11.5px]">
                            <thead className="bg-slate-900 text-[10px] uppercase text-slate-400">
                              <tr>
                                <th className="px-3 py-2">Action</th>
                                <th className="px-3 py-2">Section</th>
                                <th className="px-3 py-2">Rule / Key</th>
                                <th className="px-3 py-2">Before</th>
                                <th className="px-3 py-2">After</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-800/70">
                              {cr.diff_summary.map((d, idx) => (
                                <tr key={idx}>
                                  <td className="px-3 py-2">
                                    <span
                                      className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${
                                        d.action === "ADDED"
                                          ? "bg-emerald-500/20 text-emerald-300"
                                          : d.action === "REMOVED"
                                          ? "bg-rose-500/20 text-rose-300"
                                          : "bg-amber-500/20 text-amber-300"
                                      }`}
                                    >
                                      {d.action}
                                    </span>
                                  </td>
                                  <td className="px-3 py-2 text-slate-400">{d.section}</td>
                                  <td className="px-3 py-2 font-mono text-white">{d.key}</td>
                                  <td className="px-3 py-2 font-mono text-rose-300/80 max-w-xs truncate">
                                    {d.before || "—"}
                                  </td>
                                  <td className="px-3 py-2 font-mono text-emerald-300 max-w-xs truncate">
                                    {d.after || "—"}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>

                      {/* Recorded Votes */}
                      {cr.approvals.length > 0 && (
                        <div className="space-y-1.5">
                          <div className="text-[11px] font-semibold text-slate-400">
                            Architect Review History:
                          </div>
                          {cr.approvals.map((a) => (
                            <div
                              key={a.id}
                              className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-900/50 px-3 py-2"
                            >
                              <div className="flex items-center gap-2">
                                <span
                                  className={`font-bold ${
                                    a.decision === "APPROVED" ? "text-emerald-400" : "text-rose-400"
                                  }`}
                                >
                                  {a.decision}
                                </span>
                                <span className="font-semibold text-white">{a.reviewer_name}</span>
                                <span className="text-slate-500">({a.reviewer_role})</span>
                                {a.comment && (
                                  <span className="text-slate-300 italic">— &quot;{a.comment}&quot;</span>
                                )}
                              </div>
                            </div>
                          ))}
                        </div>
                      )}

                      {/* Review Action Bar */}
                      {cr.status === "PENDING_REVIEW" && (
                        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-950/70 p-3">
                          {isProposer ? (
                            <div className="text-amber-300 text-[11.5px]">
                              <strong>Separation of Duties:</strong> You proposed this change as{" "}
                              <strong>{activePersona.name}</strong>. Switch the{" "}
                              <strong>Acting Architect</strong> selector in the top-right bar to another architect to review & approve.
                            </div>
                          ) : alreadyVoted ? (
                            <div className="text-sky-300 text-[11.5px]">
                              <strong>{activePersona.name}</strong> has already reviewed this request. Switch to another architect for the next required approval.
                            </div>
                          ) : (
                            <>
                              <input
                                value={reviewComments[cr.id] || ""}
                                onChange={(e) =>
                                  setReviewComments((prev) => ({ ...prev, [cr.id]: e.target.value }))
                                }
                                placeholder={`Add review comment as ${activePersona.name}...`}
                                className="flex-1 min-w-[240px] rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-white"
                              />
                              <div className="flex items-center gap-2">
                                <button
                                  onClick={() => handleReview(cr.id, "REJECTED")}
                                  className="inline-flex items-center gap-1 rounded-lg border border-rose-500/40 bg-rose-500/15 px-3 py-1.5 font-semibold text-rose-200 hover:bg-rose-500/25"
                                >
                                  <XCircle className="h-3.5 w-3.5" /> Reject
                                </button>
                                <button
                                  onClick={() => handleReview(cr.id, "APPROVED")}
                                  className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-4 py-1.5 font-semibold text-white hover:bg-emerald-500"
                                >
                                  <Check className="h-3.5 w-3.5" /> Approve ({cr.approved_count + 1}/
                                  {cr.min_approvals})
                                </button>
                              </div>
                            </>
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </div>
        )}

        {/* TAB 5: LIVE COMPLIANCE AUDIT */}
        {subTab === "audit" && (
          <div className="max-w-5xl mx-auto space-y-4">
            {!project ? (
              <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-10 text-center space-y-2">
                <ShieldCheck className="mx-auto h-8 w-8 text-slate-500" />
                <div className="text-sm font-semibold text-slate-200">
                  No Model Currently Open
                </div>
                <p className="text-xs text-slate-400 max-w-md mx-auto">
                  You can configure global Naming Standards, Glossary Abbreviations, Medallion Modeling Rules, and approve peer Change Requests right here. Open a model from the Repository to run a per-table Compliance Audit.
                </p>
              </div>
            ) : (
              <>
                <div className="flex items-center justify-between rounded-xl border border-slate-800 bg-[#0d1424] px-5 py-4">
                  <div>
                    <h3 className="text-sm font-bold text-white">
                      Active Project Audit — {project.name} (against Published {settings.standards_version})
                    </h3>
                    <p className="text-[11px] text-slate-400">
                      Bronze enforces global casing while preserving source words; Silver &amp; Gold enforce full corporate naming, underscores &amp; type rules.
                    </p>
                  </div>
                  <button
                    onClick={handleAutoStandardize}
                    disabled={fixing}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
                  >
                    <Wand2 className="h-3.5 w-3.5" />
                    {fixing ? "Standardizing..." : "Auto-Standardize Model"}
                  </button>
                </div>

                {lintReport?.entities.map((ent) => (
                  <div
                    key={ent.entity_id}
                    className="rounded-xl border border-slate-800 bg-[#0d1424] p-4"
                  >
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        {ent.issues.length === 0 ? (
                          <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                        ) : (
                          <AlertTriangle className="h-4 w-4 text-amber-400" />
                        )}
                        <span className="font-mono text-xs font-bold text-white">{ent.physical_name}</span>
                        <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                          {ent.layer}
                        </span>
                        <span className="text-[11px] text-slate-400">· {ent.policy}</span>
                      </div>
                      <span
                        className={`text-xs font-bold ${
                          ent.score >= 90 ? "text-emerald-400" : "text-amber-300"
                        }`}
                      >
                        {ent.score}%
                      </span>
                    </div>
                    {ent.issues.length > 0 && (
                      <div className="mt-2 space-y-1 pl-6 text-[11px]">
                        {ent.issues.map((iss, idx) => (
                          <div key={idx} className="text-slate-300">
                            <span className="font-mono text-amber-300">{iss.target}</span>: {iss.message}{" "}
                            → <span className="font-mono text-emerald-300">{iss.suggestion}</span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </>
            )}
          </div>
        )}

        {/* TAB 6: JSON SNAPSHOT */}
        {subTab === "json" && (
          <div className="max-w-5xl mx-auto rounded-xl border border-slate-800 bg-[#060911] p-4">
            <div className="flex items-center justify-between mb-2 text-xs text-slate-400">
              <span>Current Draft / Active Standards JSON Snapshot ({settings.standards_version})</span>
              <span className="text-[11px] text-indigo-300">
                Use the visual tabs to stage changes & submit for multi-architect approval
              </span>
            </div>
            <pre className="max-h-[520px] overflow-auto font-mono text-[11px] text-sky-200">
              {JSON.stringify(draft, null, 2)}
            </pre>
          </div>
        )}
      </div>

      {/* Submit Change Request Modal */}
      {showSubmitModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
          <div className="w-full max-w-lg rounded-2xl border border-slate-700 bg-[#0d1424] p-6 space-y-4 text-xs">
            <div>
              <h3 className="text-base font-bold text-white">
                Submit Standards Change Request for Peer Review
              </h3>
              <p className="text-slate-400 mt-0.5">
                Proposed by <strong className="text-indigo-300">{activePersona.name}</strong>. Changes will remain isolated from the Architect Studio until{" "}
                <strong>{minApprovals} distinct peer architects</strong> approve.
              </p>
            </div>
            <div className="space-y-3">
              <div>
                <label className="block text-slate-400 mb-1">Change Request Title</label>
                <input
                  value={crTitle}
                  onChange={(e) => setCrTitle(e.target.value)}
                  placeholder="e.g., Add Finance abbreviations & Gold Multi-Currency Guardrail"
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Architectural Rationale</label>
                <textarea
                  rows={3}
                  value={crRationale}
                  onChange={(e) => setCrRationale(e.target.value)}
                  placeholder="Explain why these naming or modeling rules should be adopted across enterprise data domains..."
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                onClick={() => setShowSubmitModal(false)}
                className="rounded-lg border border-slate-700 px-4 py-2 text-slate-300 hover:bg-slate-800"
              >
                Cancel
              </button>
              <button
                onClick={handleSubmitCR}
                disabled={submitting}
                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
              >
                <Send className="h-3.5 w-3.5" />
                {submitting ? "Submitting..." : "Submit for Approval"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
