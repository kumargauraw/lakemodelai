"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  Sparkles,
  Upload,
  Database,
  FileSpreadsheet,
  FileText,
  Settings,
  ShieldCheck,
  GitFork,
  Layers,
  Plus,
  ExternalLink,
  Eye,
  MessageSquare,
  Send,
  X,
  FolderOpen,
  Search,
  Home,
  Trash2,
  ArrowRight,
  Clock,
  Table2,
  Link2,
  Lock,
  Unlock,
  CheckCircle2,
  BookOpen,
  GitCompare,
  Users,
  Radio,
  ArrowRightLeft,
  LogOut,
} from "lucide-react";
import { AuthMe, Entity, LintReport, PresencePeer, ProjectDetail, ProjectSummary, WorkspaceSettings } from "@/lib/types";
import { api } from "@/lib/api";
import { AuthGate } from "./AuthGate";
import { LakeModelLogo } from "./LakeModelLogo";
import { ErdCanvas } from "./ErdCanvas";
import { InspectorPanel } from "./InspectorPanel";
import { AiArchitectModal } from "./AiArchitectModal";
import { ErwinImportModal } from "./ErwinImportModal";
import { DatabricksModal } from "./DatabricksModal";
import { LineageMatrixView } from "./LineageMatrixView";
import { NamingStandardsPanel } from "./NamingStandardsPanel";
import { SettingsModal } from "./SettingsModal";
import { AddTableModal, RelationshipsModal } from "./ManualEditModals";
import { ModelApprovalModal } from "./ModelApprovalModal";
import { UserGuideModal } from "./UserGuideModal";
import { CompleteCompareModal } from "./CompleteCompareModal";
import { RetargetPlatformModal } from "./RetargetPlatformModal";

export function StudioShell() {
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [activeProject, setActiveProject] = useState<ProjectDetail | null>(null);
  const [settings, setSettings] = useState<WorkspaceSettings | null>(null);
  const [currentUser, setCurrentUser] = useState<AuthMe | null>(null);
  const [lintReport, setLintReport] = useState<LintReport | null>(null);
  const [selectedEntity, setSelectedEntity] = useState<Entity | null>(null);
  const [selectedColumnName, setSelectedColumnName] = useState<string | null>(null);
  const [repoSearch, setRepoSearch] = useState("");
  const [bootLoaded, setBootLoaded] = useState(false);
  const [bootError, setBootError] = useState<string | null>(null);

  // Real-time Multi-User Presence, SSE Live Sync & Model Mart Checkout Lock
  const [peers, setPeers] = useState<PresencePeer[]>([]);
  const [liveToast, setLiveToast] = useState<{ summary: string; source: string } | null>(null);
  const [lockBusy, setLockBusy] = useState(false);
  const [clientId] = useState(() => `cli_${Math.random().toString(36).slice(2, 10)}`);

  // "home" = Clean Repository Hub (default on launch/refresh so no model is auto-opened!)
  const [activeTab, setActiveTab] = useState<"home" | "erd" | "lineage" | "standards">("home");
  const [viewMode, setViewMode] = useState<"physical" | "logical">("physical");
  const [layerFilter, setLayerFilter] = useState<string>("ALL");
  const [showLineageEdges, setShowLineageEdges] = useState<boolean>(true);

  const [showAiModal, setShowAiModal] = useState(false);
  const [showErwinModal, setShowErwinModal] = useState(false);
  const [showDbxModal, setShowDbxModal] = useState(false);
  const [showCompareModal, setShowCompareModal] = useState(false);
  const [showRetargetModal, setShowRetargetModal] = useState(false);
  const [showSettingsModal, setShowSettingsModal] = useState(false);
  const [showAddTableModal, setShowAddTableModal] = useState(false);
  const [showRelsModal, setShowRelsModal] = useState(false);
  const [showApprovalModal, setShowApprovalModal] = useState(false);
  const [showGuideModal, setShowGuideModal] = useState(false);
  const [guideInitialTab, setGuideInitialTab] = useState<"manual" | "checklist">("manual");
  const [showNewProj, setShowNewProj] = useState(false);
  const [newProjName, setNewProjName] = useState("");
  const [newProjDomain, setNewProjDomain] = useState("finance");
  const [newProjPlatform, setNewProjPlatform] = useState("databricks");

  // Co-Architect Chat & Surgical Model Editor Drawer
  const [chatOpen, setChatOpen] = useState(false);
  const [chatMode, setChatMode] = useState<"edit" | "ask">("edit");
  const [autoApplyEdits, setAutoApplyEdits] = useState(false);
  const [chatInput, setChatInput] = useState("");
  const [chatLoading, setChatLoading] = useState(false);
  const [applyingPlanIdx, setApplyingPlanIdx] = useState<number | null>(null);
  const [chatHistory, setChatHistory] = useState<
    {
      role: "user" | "assistant";
      text: string;
      engine?: string;
      warning?: string | null;
      operations?: any[];
      preview?: { action: string; summary: string }[];
      applied?: boolean;
      appliedLog?: string[];
    }[]
  >([
    {
      role: "assistant",
      text: "Hi Architect! In Edit Model mode, tell me what to add, update, or remove (tables, columns, types, PII tags, or PK/FK links) and I'll prepare a surgical edit plan for your open model.",
    },
  ]);

  const loadProjectById = useCallback(async (id: string, switchToErd = true) => {
    const [detail, lint, projs] = await Promise.all([
      api.getProject(id),
      api.lintProject(id),
      api.listProjects(),
    ]);
    setProjects(projs);
    setActiveProject(detail);
    setLintReport(lint);
    setSelectedEntity((prev) =>
      prev ? detail.entities.find((e) => e.id === prev.id) || null : null
    );
    if (switchToErd) {
      setActiveTab("erd");
    }
  }, []);

  const refreshMetadata = useCallback(async () => {
    const [projs, ws] = await Promise.all([api.listProjects(), api.getSettings()]);
    setProjects(projs);
    setSettings(ws);
    if (activeProject) {
      if (projs.some((p) => p.id === activeProject.id)) {
        const [detail, lint] = await Promise.all([
          api.getProject(activeProject.id),
          api.lintProject(activeProject.id),
        ]);
        setActiveProject(detail);
        setLintReport(lint);
      } else {
        setActiveProject(null);
        setLintReport(null);
        setActiveTab("home");
      }
    }
    setBootLoaded(true);
  }, [activeProject]);

  const bootstrapStudio = useCallback(async () => {
    setBootError(null);
    try {
      // Check auth status FIRST before calling protected workspace endpoints so unauthenticated
      // visitors land cleanly on AuthGate without triggering 401 errors.
      const me = await api.getMe();
      setCurrentUser(me);

      const needsAuth = Boolean(me && me.auth_gate_enabled !== false && !me.authenticated);
      if (needsAuth) {
        setProjects([]);
        setActiveProject(null);
        setSelectedEntity(null);
        setSelectedColumnName(null);
        return;
      }

      const [projs, ws] = await Promise.all([api.listProjects(), api.getSettings()]);
      setProjects(projs);
      setSettings(ws);

      // Restore the exact model, tab, inspector entity & view filters from the URL on page refresh / deep link.
      // A fresh visit to `/` (no query params) still lands cleanly on Repository Home without auto-opening a model.
      if (typeof window !== "undefined") {
        const params = new URLSearchParams(window.location.search);
        const urlModelId = (params.get("model") || "").trim();
        const urlTab = (params.get("tab") || "").trim();
        const urlView = (params.get("view") || "").trim();
        const urlLayer = (params.get("layer") || "").trim().toUpperCase();
        const urlEntityId = (params.get("entity") || "").trim();

        if (urlView === "logical" || urlView === "physical") {
          setViewMode(urlView);
        }
        if (["ALL", "BRONZE", "SILVER", "GOLD"].includes(urlLayer)) {
          setLayerFilter(urlLayer);
        }

        if (urlModelId && projs.some((p) => p.id === urlModelId)) {
          const [detail, lint] = await Promise.all([
            api.getProject(urlModelId),
            api.lintProject(urlModelId),
          ]);
          setActiveProject(detail);
          setLintReport(lint);
          if (urlEntityId) {
            const matchedEntity = detail.entities.find((e) => e.id === urlEntityId) || null;
            setSelectedEntity(matchedEntity);
          }
          const restoredTab =
            urlTab === "lineage" || urlTab === "standards" || urlTab === "home"
              ? urlTab
              : "erd";
          setActiveTab(restoredTab);
        } else if (urlTab === "standards") {
          setActiveTab("standards");
        } else {
          setActiveTab("home");
        }
      }
    } catch (err: any) {
      setBootError(err?.message || "Could not connect to LakeModel AI backend.");
    } finally {
      setBootLoaded(true);
    }
  }, []);

  // Initial load: fetch repository list, settings & verified user identity (and restore URL screen on refresh)
  useEffect(() => {
    bootstrapStudio();
  }, [bootstrapStudio]);

  // Keep browser URL synchronized with current screen (model, tab, view mode, layer & inspector)
  // so refreshing the page or sharing the link returns to the exact same screen.
  useEffect(() => {
    const isBlockedByAuth = Boolean(
      currentUser && currentUser.auth_gate_enabled !== false && !currentUser.authenticated
    );
    if (!bootLoaded || isBlockedByAuth || typeof window === "undefined") return;

    const params = new URLSearchParams();
    if (activeProject?.id) {
      params.set("model", activeProject.id);
    }
    if (activeTab !== "home") {
      params.set("tab", activeTab);
    }
    if (activeProject?.id && activeTab === "erd") {
      if (viewMode !== "physical") params.set("view", viewMode);
      if (layerFilter !== "ALL") params.set("layer", layerFilter);
      if (selectedEntity?.id) params.set("entity", selectedEntity.id);
    }
    const qs = params.toString();
    const nextUrl = qs ? `${window.location.pathname}?${qs}` : window.location.pathname;
    if (nextUrl !== `${window.location.pathname}${window.location.search}`) {
      window.history.replaceState(null, "", nextUrl);
    }
  }, [bootLoaded, currentUser, activeProject?.id, activeTab, viewMode, layerFilter, selectedEntity?.id]);

  const handleLogout = async () => {
    await api.logout().catch(() => {});
    setActiveProject(null);
    setSelectedEntity(null);
    setActiveTab("home");
    if (typeof window !== "undefined") {
      window.history.replaceState(null, "", window.location.pathname);
    }
    const me = await api.getMe().catch(() => null);
    setCurrentUser(me);
  };

  // Real-time SSE Sync + Multi-User Presence Heartbeat for the currently open model
  const activeProjectId = activeProject?.id ?? null;
  useEffect(() => {
    if (!activeProjectId) {
      setPeers([]);
      return;
    }
    const actorName = currentUser?.display_name || "Priya Nair";
    const sendBeat = () => {
      api
        .heartbeatPresence(activeProjectId, {
          client_id: clientId,
          user_name: actorName,
          role: currentUser?.role || "Principal Architect",
          source: "studio",
        })
        .then((res) => {
          if (Array.isArray(res?.peers)) setPeers(res.peers);
        })
        .catch(() => {});
    };
    sendBeat();
    const timer = setInterval(sendBeat, 20000);

    let es: EventSource | null = null;
    try {
      es = new EventSource(api.eventsUrl(activeProjectId));
      const handleModelSync = (e: MessageEvent) => {
        try {
          const evt = JSON.parse(e.data);
          if (evt?.summary) {
            setLiveToast({ summary: evt.summary, source: evt.source || "studio" });
            setTimeout(() => setLiveToast(null), 5000);
          }
          loadProjectById(activeProjectId, false).catch(() => {});
        } catch {}
      };
      es.addEventListener("connected", (e: MessageEvent) => {
        try {
          const evt = JSON.parse(e.data);
          if (Array.isArray(evt?.payload?.peers)) setPeers(evt.payload.peers);
        } catch {}
      });
      es.addEventListener("presence", (e: MessageEvent) => {
        try {
          const evt = JSON.parse(e.data);
          if (Array.isArray(evt?.payload?.peers)) setPeers(evt.payload.peers);
        } catch {}
      });
      es.addEventListener("model_updated", handleModelSync);
      es.addEventListener("lock_changed", handleModelSync);
      es.addEventListener("status_changed", handleModelSync);
    } catch {}

    return () => {
      clearInterval(timer);
      if (es) es.close();
      api.leavePresence(activeProjectId, clientId).catch(() => {});
    };
  }, [activeProjectId, clientId, currentUser, loadProjectById]);

  const handleToggleLock = async () => {
    if (!activeProject || lockBusy) return;
    setLockBusy(true);
    const actor = currentUser?.email || currentUser?.display_name || "Priya Nair";
    try {
      if (activeProject.locked_by) {
        await api.unlockModel(activeProject.id, actor, true);
      } else {
        await api.lockModel(activeProject.id, { actor_name: actor, force: false });
      }
      await loadProjectById(activeProject.id, false);
    } catch (e: any) {
      setLiveToast({ summary: e.message || "Lock action failed", source: "system" });
      setTimeout(() => setLiveToast(null), 5000);
    } finally {
      setLockBusy(false);
    }
  };

  const closeActiveModel = () => {
    setActiveProject(null);
    setLintReport(null);
    setSelectedEntity(null);
    setChatOpen(false);
    setActiveTab("home");
  };

  const handleCreateProject = async () => {
    if (!newProjName.trim()) return;
    const created = await api.createProject({
      name: newProjName.trim(),
      domain: newProjDomain.trim() || "enterprise",
      target_platform: newProjPlatform,
      description: `${newProjPlatform.toUpperCase()} Medallion Data Model for ${newProjName.trim()}.`,
    });
    setNewProjName("");
    setShowNewProj(false);
    await loadProjectById(created.id, true);
  };

  const handleDeleteProject = async (id: string, name: string) => {
    if (!confirm(`Delete model "${name}" from the repository? This cannot be undone.`)) return;
    await api.deleteProject(id);
    if (activeProject?.id === id) {
      closeActiveModel();
    }
    const projs = await api.listProjects();
    setProjects(projs);
  };

  const handleSaveLayout = useCallback(
    async (positions: Record<string, { x: number; y: number }>) => {
      if (!activeProject) return;
      await api.saveLayout(activeProject.id, positions).catch(() => {});
    },
    [activeProject]
  );

  const handleApplyPlan = async (msgIdx: number, operations: any[]) => {
    if (!activeProject || !operations.length) return;
    setApplyingPlanIdx(msgIdx);
    try {
      const appliedRes = await api.coArchitectApply(activeProject.id, operations);
      await loadProjectById(activeProject.id, false);
      setChatHistory((prev) =>
        prev.map((item, idx) =>
          idx === msgIdx
            ? { ...item, applied: true, appliedLog: appliedRes.applied_log }
            : item
        )
      );
    } catch (e: any) {
      setChatHistory((h) => [
        ...h,
        { role: "assistant", text: `Could not apply changes: ${e.message || "Apply failed"}` },
      ]);
    } finally {
      setApplyingPlanIdx(null);
    }
  };

  const handleSendChat = async () => {
    if (!chatInput.trim() || !activeProject || chatLoading) return;
    const prompt = chatInput.trim();
    setChatInput("");
    setChatHistory((h) => [...h, { role: "user", text: prompt }]);
    setChatLoading(true);
    try {
      if (chatMode === "ask") {
        const res = await api.coArchitectChat(activeProject.id, prompt);
        setChatHistory((h) => [
          ...h,
          { role: "assistant", text: res.reply, engine: res.engine_used },
        ]);
      } else {
        const plan = await api.coArchitectPlan(activeProject.id, prompt);
        if (autoApplyEdits && plan.operations.length > 0 && activeProject.status !== "APPROVED") {
          const appliedRes = await api.coArchitectApply(activeProject.id, plan.operations);
          await loadProjectById(activeProject.id, false);
          setChatHistory((h) => [
            ...h,
            {
              role: "assistant",
              text: plan.assistant_message,
              engine: plan.engine_used,
              warning: plan.warning,
              operations: plan.operations,
              preview: plan.preview,
              applied: true,
              appliedLog: appliedRes.applied_log,
            },
          ]);
        } else {
          setChatHistory((h) => [
            ...h,
            {
              role: "assistant",
              text: plan.assistant_message,
              engine: plan.engine_used,
              warning: plan.warning,
              operations: plan.operations,
              preview: plan.preview,
              applied: false,
            },
          ]);
        }
      }
    } catch (e: any) {
      setChatHistory((h) => [
        ...h,
        { role: "assistant", text: `Error: ${e.message || "Could not reach Co-Architect"}` },
      ]);
    } finally {
      setChatLoading(false);
    }
  };

  const filteredProjects = useMemo(() => {
    if (!repoSearch.trim()) return projects;
    const q = repoSearch.toLowerCase();
    return projects.filter(
      (p) =>
        p.name.toLowerCase().includes(q) ||
        p.domain.toLowerCase().includes(q) ||
        p.description.toLowerCase().includes(q)
    );
  }, [projects, repoSearch]);

  if (!bootLoaded) {
    return (
      <div className="flex h-screen items-center justify-center bg-[#090d16] text-slate-300">
        <div className="text-center space-y-3">
          <div className="mx-auto h-10 w-10 rounded-xl bg-indigo-600/20 border border-indigo-500/40 flex items-center justify-center">
            <Layers className="h-5 w-5 text-indigo-400 animate-pulse" />
          </div>
          <div className="text-sm font-semibold">Loading LakeModel AI Studio...</div>
          <div className="text-xs text-slate-500">Connecting to Centralized Lakehouse Repository</div>
        </div>
      </div>
    );
  }

  // Open-Source Registration & Email/Phone OTP Login Gate (evaluated before requiring loaded settings)
  if (!bootError && currentUser && currentUser.auth_gate_enabled !== false && !currentUser.authenticated) {
    return <AuthGate authInfo={currentUser} onAuthenticated={bootstrapStudio} />;
  }

  if (bootError || !settings) {
    return (
      <div className="flex h-screen items-center justify-center bg-[#090d16] text-slate-200 p-6">
        <div className="max-w-md w-full rounded-2xl border border-rose-500/40 bg-[#0d1424] p-6 text-center space-y-4 shadow-2xl">
          <div className="mx-auto h-10 w-10 rounded-xl bg-rose-500/15 border border-rose-500/40 flex items-center justify-center text-rose-300">
            <Layers className="h-5 w-5" />
          </div>
          <div>
            <div className="text-sm font-bold text-white">Unable to Reach LakeModel AI Backend</div>
            <div className="text-xs text-rose-200/85 mt-1">{bootError || "Backend API unavailable."}</div>
            <div className="text-[11px] text-slate-400 mt-2">
              Make sure the FastAPI backend is running on port 8000, then click Retry.
            </div>
          </div>
          <button
            onClick={() => {
              setBootLoaded(false);
              bootstrapStudio();
            }}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500"
          >
            Retry Connection
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-[#090d16] text-slate-100">
      {/* Top Enterprise Header Bar */}
      <header className="flex h-14 shrink-0 items-center justify-between border-b border-slate-800 bg-[#0d1424] px-4">
        <div className="flex items-center gap-3">
          <button
            onClick={closeActiveModel}
            className="flex items-center gap-2 text-left hover:opacity-90 transition"
            title="Return to Model Repository Home"
          >
            <LakeModelLogo className="h-9 w-9 shrink-0 shadow-lg shadow-indigo-500/25 rounded-[9px]" />
            <div>
              <div className="text-sm font-bold tracking-tight text-white leading-none">
                LakeModel <span className="text-indigo-400">AI</span>
              </div>
              <div className="text-[10px] text-slate-400">Multi-Platform AI Data Modeler</div>
            </div>
          </button>

          <div className="h-6 w-px bg-slate-800 mx-1" />

          {/* Active Model Context Indicator OR Repository Home Pill */}
          {activeProject ? (
            <div className="flex items-center gap-2">
              <button
                onClick={closeActiveModel}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-300 hover:border-indigo-400 hover:text-white"
                title="Close active model and return to Repository"
              >
                <Home className="h-3.5 w-3.5" /> Repository
              </button>
              <div className="flex items-center gap-2 rounded-lg border border-indigo-500/40 bg-indigo-950/40 px-3 py-1.5 text-xs">
                <span className="text-[10px] uppercase tracking-wider text-indigo-300 font-semibold">
                  Open Model:
                </span>
                <span className="font-bold text-white max-w-[200px] truncate">
                  {activeProject.name}
                </span>
                <button
                  onClick={() => setShowRetargetModal(true)}
                  className="inline-flex items-center gap-1 rounded-md border border-sky-400/40 bg-sky-500/15 px-1.5 py-0.5 font-mono text-[10px] font-bold uppercase text-sky-200 hover:bg-sky-500/30 transition"
                  title="Target Physical Platform (click to audit native datatypes or retarget/clone to another platform)"
                >
                  <ArrowRightLeft className="h-2.5 w-2.5" />
                  {activeProject.target_platform || "databricks"}
                </button>
                <button
                  onClick={() => setShowApprovalModal(true)}
                  className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold transition ${
                    activeProject.status === "APPROVED"
                      ? "bg-emerald-500/20 border border-emerald-400/40 text-emerald-300 hover:bg-emerald-500/30"
                      : activeProject.status === "IN_REVIEW"
                      ? "bg-sky-500/20 border border-sky-400/40 text-sky-200 hover:bg-sky-500/30"
                      : "bg-amber-500/20 border border-amber-400/40 text-amber-200 hover:bg-amber-500/30"
                  }`}
                  title="Click to submit for peer review or approve model"
                >
                  {activeProject.status === "APPROVED" ? (
                    <CheckCircle2 className="h-3 w-3" />
                  ) : (
                    <Clock className="h-3 w-3" />
                  )}
                  {activeProject.status} · Review
                </button>
              </div>
              <span className="hidden xl:inline-flex items-center gap-1 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-0.5 text-[10.5px] font-semibold text-emerald-300">
                <ShieldCheck className="h-3 w-3" /> {lintReport?.overall_score ?? 100}% Standards
              </span>
              <span
                className="hidden 2xl:inline-flex items-center gap-1.5 rounded-full border border-sky-500/30 bg-sky-500/10 px-2.5 py-0.5 text-[10.5px] font-medium text-sky-200"
                title={`Live SSE Collaboration Active · Revision r${activeProject.revision ?? 1} · Active peers: ${peers.map((p) => p.user_name).join(", ") || "You"}`}
              >
                <Radio className="h-3 w-3 text-emerald-400 animate-pulse" />
                <Users className="h-3 w-3 text-sky-300" />
                {Math.max(1, peers.length)} · r{activeProject.revision ?? 1}
              </span>
              {activeProject.status !== "APPROVED" && (
                <button
                  onClick={handleToggleLock}
                  disabled={lockBusy}
                  className={`hidden xl:inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[10.5px] font-semibold transition ${
                    activeProject.locked_by
                      ? "border-amber-400/50 bg-amber-500/15 text-amber-200 hover:bg-amber-500/25"
                      : "border-slate-700 bg-slate-900 text-slate-300 hover:border-indigo-400"
                  }`}
                  title={
                    activeProject.locked_by
                      ? `Checked out by ${activeProject.locked_by} — click to release lock`
                      : "Check out (lock) this model for exclusive editing (Erwin Model Mart style)"
                  }
                >
                  {activeProject.locked_by ? (
                    <>
                      <Lock className="h-3 w-3 text-amber-300" />
                      {activeProject.locked_by}
                    </>
                  ) : (
                    <>
                      <Unlock className="h-3 w-3 text-slate-400" />
                      Check Out
                    </>
                  )}
                </button>
              )}
            </div>
          ) : (
            <div className="flex items-center gap-2 text-xs text-slate-400">
              <span className="rounded-full border border-slate-700 bg-slate-900 px-2.5 py-1 text-[11px] text-slate-300">
                No Model Open · {projects.length} in Repository
              </span>
              <button
                onClick={() => setShowNewProj(true)}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:border-indigo-400"
              >
                <Plus className="h-3.5 w-3.5" /> New Blank Model
              </button>
            </div>
          )}
        </div>

        {/* Right Executive Actions */}
        <div className="flex items-center gap-2">
          <button
            onClick={() => setShowAiModal(true)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-indigo-600 to-violet-600 px-3 py-1.5 text-xs font-semibold text-white shadow-md shadow-indigo-900/40 hover:from-indigo-500 hover:to-violet-500 transition"
          >
            <Sparkles className="h-3.5 w-3.5" />
            AI Medallion Modeler
          </button>

          <button
            onClick={() => setShowErwinModal(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-emerald-400 hover:text-white"
          >
            <Upload className="h-3.5 w-3.5 text-emerald-400" />
            Import Erwin XML
          </button>

          {activeProject && (
            <>
              <button
                onClick={() => setShowCompareModal(true)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-2.5 py-1.5 text-xs font-semibold text-indigo-200 hover:bg-indigo-500/25"
                title="Erwin Complete Compare: Diff versions, generate multi-platform ALTER TABLE migrations & check live catalog drift"
              >
                <GitCompare className="h-3.5 w-3.5 text-indigo-300" />
                Compare &amp; Diff
              </button>

              <button
                onClick={() => setShowDbxModal(true)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-orange-500/40 bg-orange-500/15 px-3 py-1.5 text-xs font-semibold text-orange-200 hover:bg-orange-500/25"
              >
                <Database className="h-3.5 w-3.5 text-orange-400" />
                DDL &amp; Deploy
              </button>

              <a
                href={api.excelS2tUrl(activeProject.id)}
                className="hidden lg:inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:border-emerald-400"
                title="Download Excel Source-to-Target ETL Specification"
              >
                <FileSpreadsheet className="h-3.5 w-3.5 text-emerald-400" />
                Excel S2T
              </a>

              <a
                href={api.wordArchUrl(activeProject.id)}
                className="hidden lg:inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:border-sky-400"
                title="Download Word Architecture Document with Diagrams"
              >
                <FileText className="h-3.5 w-3.5 text-sky-400" />
                Word Doc
              </a>

              {activeProject.status === "APPROVED" ? (
                <Link
                  href={`/portal/${activeProject.published_slug}`}
                  target="_blank"
                  className="hidden xl:inline-flex items-center gap-1 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-1.5 text-xs font-medium text-emerald-200 hover:border-emerald-400"
                  title="Open Published Read-Only Business User Portal"
                >
                  <ExternalLink className="h-3.5 w-3.5 text-emerald-400" />
                  Business Portal
                </Link>
              ) : (
                <button
                  onClick={() => setShowApprovalModal(true)}
                  className="hidden xl:inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-400 hover:border-amber-400 hover:text-amber-200"
                  title="Model must be peer-reviewed & APPROVED before publishing Business Portal"
                >
                  <Lock className="h-3.5 w-3.5 text-amber-400" />
                  Publish (Review)
                </button>
              )}
            </>
          )}

          <button
            onClick={() => {
              setGuideInitialTab("manual");
              setShowGuideModal(true);
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/10 px-2.5 py-1.5 text-xs font-medium text-indigo-200 hover:border-indigo-400 hover:bg-indigo-500/20"
            title="Open Beta Tester User Manual & Checklist"
          >
            <BookOpen className="h-3.5 w-3.5 text-indigo-300" />
            <span className="hidden sm:inline">User Guide</span>
          </button>

          <button
            onClick={() => setShowSettingsModal(true)}
            className="rounded-lg border border-slate-700 bg-slate-900 p-1.5 text-slate-300 hover:border-indigo-400 hover:text-white"
            title="BYO-LLM, Platform Connections & MCP Server Settings"
          >
            <Settings className="h-4 w-4" />
          </button>

          {currentUser?.authenticated && (
            <div className="flex items-center gap-1.5 rounded-lg border border-slate-700/80 bg-slate-900/90 pl-2 pr-1 py-1 text-[11px]">
              <span className="flex h-5 w-5 items-center justify-center rounded-full bg-indigo-600/40 border border-indigo-400/50 text-[10px] font-bold text-indigo-200">
                {(currentUser.display_name || "U")
                  .split(" ")
                  .map((p) => p[0])
                  .join("")
                  .slice(0, 2)
                  .toUpperCase()}
              </span>
              <span
                className="hidden 2xl:inline max-w-[120px] truncate font-medium text-slate-200"
                title={`${currentUser.display_name} (${currentUser.email || currentUser.phone || currentUser.mode}) · ${currentUser.role}`}
              >
                {currentUser.display_name}
              </span>
              {currentUser.mode === "otp_session" && (
                <button
                  onClick={handleLogout}
                  className="rounded-md p-1 text-slate-400 hover:bg-rose-500/20 hover:text-rose-300 transition"
                  title="Sign Out"
                >
                  <LogOut className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          )}
        </div>
      </header>

      {/* Secondary Workspace Toolbar */}
      <div className="flex h-11 shrink-0 items-center justify-between border-b border-slate-800/80 bg-[#0b1120] px-4 text-xs">
        <div className="flex items-center gap-1">
          <button
            onClick={() => setActiveTab("home")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
              activeTab === "home"
                ? "bg-indigo-600/20 text-indigo-300 border border-indigo-500/40"
                : "text-slate-400 hover:bg-slate-800/60 hover:text-slate-200"
            }`}
          >
            <FolderOpen className="h-3.5 w-3.5" /> Model Repository ({projects.length})
          </button>

          {activeProject && (
            <>
              <button
                onClick={() => setActiveTab("erd")}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
                  activeTab === "erd"
                    ? "bg-indigo-600/20 text-indigo-300 border border-indigo-500/40"
                    : "text-slate-400 hover:bg-slate-800/60 hover:text-slate-200"
                }`}
              >
                <Layers className="h-3.5 w-3.5" /> Interactive Medallion ERD
              </button>
              <button
                onClick={() => setActiveTab("lineage")}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
                  activeTab === "lineage"
                    ? "bg-indigo-600/20 text-indigo-300 border border-indigo-500/40"
                    : "text-slate-400 hover:bg-slate-800/60 hover:text-slate-200"
                }`}
              >
                <GitFork className="h-3.5 w-3.5" /> S2T ETL Matrix ({activeProject.mappings.length})
              </button>
            </>
          )}

          <button
            onClick={() => setActiveTab("standards")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
              activeTab === "standards"
                ? "bg-indigo-600/20 text-indigo-300 border border-indigo-500/40"
                : "text-slate-400 hover:bg-slate-800/60 hover:text-slate-200"
            }`}
          >
            <ShieldCheck className="h-3.5 w-3.5" /> Standards &amp; Modeling Rules ({settings.standards_version})
          </button>
        </div>

        {/* ERD Controls (only when a model is open on the ERD tab) */}
        {activeTab === "erd" && activeProject && (
          <div className="flex items-center gap-2">
            <button
              onClick={() => setShowAddTableModal(true)}
              className="inline-flex items-center gap-1 rounded-lg bg-emerald-600/20 border border-emerald-500/40 px-2.5 py-1 text-[11px] font-semibold text-emerald-200 hover:bg-emerald-600/30"
              title="Manually add a new Bronze, Silver, or Gold table"
            >
              <Table2 className="h-3 w-3" /> + Add Table
            </button>

            <button
              onClick={() => setShowRelsModal(true)}
              className="inline-flex items-center gap-1 rounded-lg border border-sky-500/40 bg-sky-500/15 px-2.5 py-1 text-[11px] font-semibold text-sky-200 hover:bg-sky-500/25"
              title="Add or remove PK/FK relationships manually"
            >
              <Link2 className="h-3 w-3" /> PK/FK Links ({activeProject.relationships.length})
            </button>

            <div className="h-4 w-px bg-slate-800" />

            <div className="flex items-center rounded-lg border border-slate-800 bg-slate-900/90 p-0.5 text-[11px]">
              {[
                ["ALL", "All Layers"],
                ["BRONZE", "Bronze"],
                ["SILVER", "Silver"],
                ["GOLD", "Gold + Metrics"],
              ].map(([k, lbl]) => (
                <button
                  key={k}
                  onClick={() => setLayerFilter(k)}
                  className={`rounded-md px-2.5 py-1 font-medium transition ${
                    layerFilter === k
                      ? "bg-slate-700 text-white"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {lbl}
                </button>
              ))}
            </div>

            <div className="flex items-center rounded-lg border border-slate-800 bg-slate-900/90 p-0.5 text-[11px]">
              <button
                onClick={() => setViewMode("physical")}
                className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-medium ${
                  viewMode === "physical"
                    ? "bg-indigo-600 text-white"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                <Eye className="h-3 w-3" /> Physical
              </button>
              <button
                onClick={() => setViewMode("logical")}
                className={`rounded-md px-2.5 py-1 font-medium ${
                  viewMode === "logical"
                    ? "bg-indigo-600 text-white"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                Logical
              </button>
            </div>

            <button
              onClick={() => setShowLineageEdges((v) => !v)}
              className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium ${
                showLineageEdges
                  ? "border-indigo-500/50 bg-indigo-500/15 text-indigo-300"
                  : "border-slate-700 bg-slate-900 text-slate-400"
              }`}
            >
              <GitFork className="h-3 w-3" /> S2T Lines
            </button>

            <button
              onClick={() => setChatOpen((v) => !v)}
              className="inline-flex items-center gap-1 rounded-lg border border-violet-500/40 bg-violet-500/15 px-2.5 py-1 text-[11px] font-medium text-violet-200 hover:bg-violet-500/25"
            >
              <MessageSquare className="h-3 w-3" /> Co-Architect
            </button>
          </div>
        )}
      </div>

      {/* Main Content Area */}
      <main className="relative flex flex-1 overflow-hidden">
        {/* REPOSITORY HOME / CLEAN WORKSPACE HUB */}
        {activeTab === "home" && (
          <div className="flex-1 overflow-y-auto p-6 md:p-8">
            <div className="mx-auto max-w-6xl space-y-8">
              {/* Welcome Hero */}
              <div className="flex flex-wrap items-end justify-between gap-4 border-b border-slate-800/80 pb-6">
                <div>
                  <div className="inline-flex items-center gap-2 rounded-full border border-indigo-500/30 bg-indigo-500/10 px-3 py-1 text-[11px] font-semibold text-indigo-300 mb-2">
                    <Layers className="h-3.5 w-3.5" /> {settings.organization_name} · Centralized Multi-Platform Model Repository
                  </div>
                  <h1 className="text-2xl font-bold text-white tracking-tight">
                    Start a New Data Model or Open an Existing One
                  </h1>
                  <p className="text-xs text-slate-400 mt-1 max-w-2xl">
                    No model is opened automatically so you never accidentally modify another architect&apos;s work. Choose an action below or deliberately open a model from the enterprise repository.
                  </p>
                  <div className="flex flex-wrap items-center gap-2 mt-3">
                    <button
                      onClick={() => {
                        setGuideInitialTab("manual");
                        setShowGuideModal(true);
                      }}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-3 py-1.5 text-xs font-semibold text-indigo-200 hover:bg-indigo-500/25 transition"
                    >
                      <BookOpen className="h-3.5 w-3.5" /> Read User Manual
                    </button>
                    <button
                      onClick={() => {
                        setGuideInitialTab("checklist");
                        setShowGuideModal(true);
                      }}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-1.5 text-xs font-semibold text-emerald-200 hover:bg-emerald-500/20 transition"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" /> Beta Test Checklist
                    </button>
                  </div>
                </div>
                <div className="text-right text-[11px] text-slate-400">
                  <div>
                    Active Standards: <strong className="text-emerald-300">{settings.standards_version}</strong>
                  </div>
                  <div>
                    AI Engine:{" "}
                    <strong className="text-indigo-300 font-mono">
                      {settings.llm_provider === "demo"
                        ? "Smart Demo Mode"
                        : `${settings.llm_provider}:${settings.llm_model}`}
                    </strong>
                  </div>
                </div>
              </div>

              {/* 4 Primary Action Cards */}
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                <button
                  onClick={() => setShowAiModal(true)}
                  className="group rounded-2xl border border-indigo-500/40 bg-gradient-to-b from-indigo-950/60 to-[#0d1424] p-5 text-left hover:border-indigo-400 transition shadow-lg"
                >
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600/25 border border-indigo-400/40 text-indigo-300 mb-3">
                    <Sparkles className="h-5 w-5" />
                  </div>
                  <div className="text-sm font-bold text-white group-hover:text-indigo-200">
                    AI Medallion Modeler
                  </div>
                  <p className="text-[11.5px] text-slate-400 mt-1 leading-relaxed">
                    Paste JSON, XML, or Parquet + business scenario to auto-generate Bronze Raw/Hydrate, Silver &amp; Gold models.
                  </p>
                </button>

                <button
                  onClick={() => setShowNewProj(true)}
                  className="group rounded-2xl border border-slate-800 bg-[#0d1424] p-5 text-left hover:border-sky-400/60 transition"
                >
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-sky-500/15 border border-sky-400/30 text-sky-300 mb-3">
                    <Plus className="h-5 w-5" />
                  </div>
                  <div className="text-sm font-bold text-white group-hover:text-sky-200">
                    Create Blank Model
                  </div>
                  <p className="text-[11.5px] text-slate-400 mt-1 leading-relaxed">
                    Start an empty Medallion workspace canvas for Databricks, Snowflake, BigQuery, Iceberg, or PostgreSQL.
                  </p>
                </button>

                <button
                  onClick={() => setShowErwinModal(true)}
                  className="group rounded-2xl border border-slate-800 bg-[#0d1424] p-5 text-left hover:border-emerald-400/60 transition"
                >
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-500/15 border border-emerald-400/30 text-emerald-300 mb-3">
                    <Upload className="h-5 w-5" />
                  </div>
                  <div className="text-sm font-bold text-white group-hover:text-emerald-200">
                    Import Erwin XML
                  </div>
                  <p className="text-[11.5px] text-slate-400 mt-1 leading-relaxed">
                    Migrate legacy Erwin Data Modeler XML models (Logical + Physical + PK/FKs) into a governed multi-platform cloud model.
                  </p>
                </button>

                <button
                  onClick={() => setActiveTab("standards")}
                  className="group rounded-2xl border border-slate-800 bg-[#0d1424] p-5 text-left hover:border-amber-400/60 transition"
                >
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-amber-500/15 border border-amber-400/30 text-amber-300 mb-3">
                    <ShieldCheck className="h-5 w-5" />
                  </div>
                  <div className="text-sm font-bold text-white group-hover:text-amber-200">
                    Standards &amp; Modeling Rules
                  </div>
                  <p className="text-[11.5px] text-slate-400 mt-1 leading-relaxed">
                    Manage global casing, abbreviations, Medallion rules, AI guardrails &amp; 2-architect peer approval reviews.
                  </p>
                </button>
              </div>

              {/* Centralized Model Repository Table/Grid */}
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-base font-bold text-white flex items-center gap-2">
                      <FolderOpen className="h-4 w-4 text-indigo-400" />
                      Enterprise Model Repository ({filteredProjects.length})
                    </h2>
                    <p className="text-xs text-slate-400">
                      Click <strong>Open Model</strong> on any workspace to inspect its ERD, S2T Matrix, multi-platform DDL, or CI/CD export packs.
                    </p>
                  </div>
                  <div className="relative w-72">
                    <Search className="absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-500" />
                    <input
                      value={repoSearch}
                      onChange={(e) => setRepoSearch(e.target.value)}
                      placeholder="Search models by name or domain..."
                      className="w-full rounded-lg border border-slate-800 bg-[#0d1424] pl-9 pr-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
                    />
                  </div>
                </div>

                {filteredProjects.length === 0 ? (
                  <div className="rounded-2xl border border-dashed border-slate-800 bg-[#0d1424]/50 p-10 text-center text-xs text-slate-400">
                    No models found. Click <strong>AI Medallion Modeler</strong>, <strong>Create Blank Model</strong>, or <strong>Import Erwin XML</strong> above to create your first model.
                  </div>
                ) : (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    {filteredProjects.map((p) => {
                      const isCurrentlyOpen = activeProject?.id === p.id;
                      return (
                        <div
                          key={p.id}
                          className={`rounded-2xl border p-5 flex flex-col justify-between gap-4 transition ${
                            isCurrentlyOpen
                              ? "border-indigo-400 bg-indigo-950/25"
                              : "border-slate-800 bg-[#0d1424] hover:border-slate-700"
                          }`}
                        >
                          <div className="space-y-2">
                            <div className="flex items-start justify-between gap-2">
                              <div>
                                <div className="flex items-center gap-2">
                                  <h3 className="text-sm font-bold text-white">{p.name}</h3>
                                  {isCurrentlyOpen && (
                                    <span className="rounded-full bg-indigo-500/20 border border-indigo-400/40 px-2 py-0.5 text-[10px] font-semibold text-indigo-200">
                                      Open
                                    </span>
                                  )}
                                </div>
                                <div className="flex flex-wrap items-center gap-2 mt-1 text-[11px] text-slate-400">
                                  <span className="rounded bg-indigo-500/15 border border-indigo-400/30 px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase text-indigo-300">
                                    {p.target_platform || "databricks"}
                                  </span>
                                  <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-sky-300">
                                    {p.domain}
                                  </span>
                                  <span>{p.version_tag}</span>
                                  <span>·</span>
                                  <span
                                    className={
                                      p.status === "APPROVED" ? "text-emerald-400" : "text-amber-300"
                                    }
                                  >
                                    {p.status}
                                  </span>
                                  <span>·</span>
                                  <span>by {p.created_by}</span>
                                </div>
                              </div>
                              <button
                                onClick={() => handleDeleteProject(p.id, p.name)}
                                className="rounded-lg p-1.5 text-slate-600 hover:bg-rose-950/50 hover:text-rose-400"
                                title="Delete model"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            </div>
                            <p className="text-xs text-slate-400 line-clamp-2 leading-relaxed">
                              {p.description || "Multi-platform Medallion data model workspace."}
                            </p>
                          </div>

                          <div className="flex items-center justify-between border-t border-slate-800/80 pt-3 text-xs">
                            <div className="flex items-center gap-3 text-[11px] text-slate-400">
                              <span>
                                <strong className="text-white">{p.entity_count}</strong> tables
                              </span>
                              <span>
                                <strong className="text-white">{p.mapping_count}</strong> S2T rules
                              </span>
                              <span>
                                <strong className="text-white">{p.metric_view_count}</strong> metrics
                              </span>
                              <span className="hidden sm:inline-flex items-center gap-1 text-slate-500">
                                <Clock className="h-3 w-3" />{" "}
                                {new Date(p.updated_at).toLocaleDateString()}
                              </span>
                            </div>

                            <div className="flex items-center gap-2">
                              {p.status === "APPROVED" ? (
                                <Link
                                  href={`/portal/${p.published_slug}`}
                                  target="_blank"
                                  className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/40 px-2.5 py-1.5 text-[11px] text-emerald-300 hover:border-emerald-400"
                                >
                                  <ExternalLink className="h-3 w-3" /> Portal
                                </Link>
                              ) : (
                                <span
                                  className="inline-flex items-center gap-1 rounded-lg border border-slate-800 px-2.5 py-1.5 text-[11px] text-slate-500"
                                  title="Requires peer architect approval to publish"
                                >
                                  <Lock className="h-3 w-3" /> Unpublished
                                </span>
                              )}
                              <button
                                onClick={() => loadProjectById(p.id, true)}
                                className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500"
                              >
                                Open Model <ArrowRight className="h-3.5 w-3.5" />
                              </button>
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {/* INTERACTIVE MEDALLION ERD (when a model is open) */}
        {activeTab === "erd" && activeProject && (
          <>
            <div className="flex-1 h-full">
              {activeProject.entities.length === 0 ? (
                <div className="flex h-full flex-col items-center justify-center text-center p-6 space-y-4">
                  <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-indigo-500/15 border border-indigo-500/30 text-indigo-300">
                    <Layers className="h-7 w-7" />
                  </div>
                  <div>
                    <h3 className="text-base font-bold text-white">
                      &quot;{activeProject.name}&quot; is a Blank Canvas
                    </h3>
                    <p className="text-xs text-slate-400 mt-1 max-w-md">
                      Populate this model using the AI Medallion Modeler, import an Erwin XML or SQL DDL file, or open DDL &amp; Reverse-Engineer.
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center justify-center gap-2.5">
                    <button
                      onClick={() => setShowAddTableModal(true)}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500"
                    >
                      <Table2 className="h-3.5 w-3.5" /> + Add Table Manually
                    </button>
                    <button
                      onClick={() => setShowAiModal(true)}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500"
                    >
                      <Sparkles className="h-3.5 w-3.5" /> Launch AI Medallion Modeler
                    </button>
                    <button
                      onClick={() => setShowErwinModal(true)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-4 py-2 text-xs font-medium text-slate-200 hover:border-emerald-400"
                    >
                      <Upload className="h-3.5 w-3.5 text-emerald-400" /> Import Erwin XML
                    </button>
                    <button
                      onClick={() => setShowDbxModal(true)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-4 py-2 text-xs font-medium text-slate-200 hover:border-orange-400"
                    >
                      <Database className="h-3.5 w-3.5 text-orange-400" /> DDL &amp; Reverse-Engineer
                    </button>
                  </div>
                </div>
              ) : (
                <ErdCanvas
                  project={activeProject}
                  viewMode={viewMode}
                  layerFilter={layerFilter}
                  showLineageEdges={showLineageEdges}
                  lintReport={lintReport}
                  onSelectEntity={(ent) => {
                    setSelectedEntity(ent);
                    if (!ent || ent.id !== selectedEntity?.id) {
                      setSelectedColumnName(null);
                    }
                  }}
                  onSelectColumn={(ent, colName) => {
                    setSelectedEntity(ent);
                    setSelectedColumnName(colName);
                  }}
                  onSaveLayout={handleSaveLayout}
                />
              )}
            </div>
            {selectedEntity && (
              <InspectorPanel
                project={activeProject}
                entity={selectedEntity}
                focusedColumnName={selectedColumnName}
                lintReport={lintReport}
                onClose={() => {
                  setSelectedEntity(null);
                  setSelectedColumnName(null);
                }}
                onUpdated={() => loadProjectById(activeProject.id, false)}
              />
            )}
          </>
        )}

        {activeTab === "lineage" && activeProject && <LineageMatrixView project={activeProject} />}

        {activeTab === "standards" && (
          <NamingStandardsPanel
            project={activeProject}
            settings={settings}
            lintReport={lintReport}
            currentUser={currentUser}
            onRefreshed={refreshMetadata}
          />
        )}

        {/* Floating AI Co-Architect Surgical Editor & Chat */}
        {chatOpen && activeProject && (
          <div className="absolute bottom-4 right-4 z-30 flex h-[540px] w-[440px] max-w-[92vw] flex-col rounded-2xl border border-violet-500/50 bg-[#0d1424]/95 shadow-2xl backdrop-blur-md overflow-hidden">
            <div className="border-b border-slate-800 bg-violet-950/60 px-4 py-2.5 space-y-2">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <span className="inline-flex items-center gap-1.5 text-xs font-bold text-violet-100">
                    <Sparkles className="h-3.5 w-3.5 text-violet-300" /> AI Co-Architect
                  </span>
                  <span className="rounded bg-violet-500/20 border border-violet-400/30 px-1.5 py-0.5 text-[9.5px] font-mono text-violet-200 max-w-[190px] truncate">
                    {settings.llm_provider === "demo"
                      ? "Smart Demo"
                      : `${settings.llm_provider}:${settings.llm_model}`}
                  </span>
                </div>
                <button onClick={() => setChatOpen(false)} className="text-slate-400 hover:text-white">
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>

              <div className="flex items-center justify-between gap-2 text-[11px]">
                <div className="flex items-center rounded-lg border border-violet-500/30 bg-slate-950/80 p-0.5">
                  <button
                    type="button"
                    onClick={() => setChatMode("edit")}
                    className={`rounded-md px-2.5 py-1 font-semibold transition ${
                      chatMode === "edit"
                        ? "bg-violet-600 text-white"
                        : "text-slate-400 hover:text-white"
                    }`}
                  >
                    Edit Model (Surgical)
                  </button>
                  <button
                    type="button"
                    onClick={() => setChatMode("ask")}
                    className={`rounded-md px-2.5 py-1 font-semibold transition ${
                      chatMode === "ask"
                        ? "bg-violet-600 text-white"
                        : "text-slate-400 hover:text-white"
                    }`}
                  >
                    Ask Only
                  </button>
                </div>

                {chatMode === "edit" && (
                  <label className="inline-flex items-center gap-1.5 text-[10.5px] text-slate-300 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={autoApplyEdits}
                      onChange={(e) => setAutoApplyEdits(e.target.checked)}
                      className="accent-violet-500"
                    />
                    Auto-Apply
                  </label>
                )}
              </div>
            </div>

            {activeProject.status === "APPROVED" && chatMode === "edit" && (
              <div className="bg-amber-950/50 border-b border-amber-500/30 px-3 py-1.5 text-[10.5px] text-amber-200 flex items-center justify-between gap-2">
                <span>Model is APPROVED (locked). Re-open as Draft to apply edits.</span>
                <button
                  onClick={() => setShowApprovalModal(true)}
                  className="underline font-semibold shrink-0"
                >
                  Re-open
                </button>
              </div>
            )}

            <div className="flex-1 overflow-y-auto p-3 space-y-2.5 text-xs">
              {chatHistory.map((m, i) => (
                <div
                  key={i}
                  className={`rounded-xl px-3 py-2.5 leading-relaxed whitespace-pre-wrap ${
                    m.role === "user"
                      ? "ml-10 bg-indigo-600 text-white"
                      : "mr-3 border border-slate-800 bg-slate-900 text-slate-200 space-y-2"
                  }`}
                >
                  <div>{m.text}</div>

                  {m.warning && (
                    <div className="rounded border border-amber-500/40 bg-amber-950/40 px-2 py-1 text-[10.5px] text-amber-200">
                      {m.warning}
                    </div>
                  )}

                  {m.preview && m.preview.length > 0 && (
                    <div className="rounded-lg border border-slate-700/80 bg-slate-950/90 p-2.5 space-y-2">
                      <div className="text-[10px] font-bold uppercase tracking-wider text-violet-300">
                        Surgical Change Plan ({m.preview.length} ops)
                      </div>
                      <div className="space-y-1">
                        {m.preview.map((p, pIdx) => (
                          <div key={pIdx} className="flex items-start gap-1.5 text-[11px]">
                            <span
                              className={`shrink-0 rounded px-1 py-0.5 text-[9px] font-bold ${
                                p.action === "ADD"
                                  ? "bg-emerald-500/20 text-emerald-300"
                                  : p.action === "REMOVE"
                                  ? "bg-rose-500/20 text-rose-300"
                                  : "bg-amber-500/20 text-amber-300"
                              }`}
                            >
                              {p.action}
                            </span>
                            <span className="font-mono text-[10.5px] text-slate-200 break-words">
                              {p.summary}
                            </span>
                          </div>
                        ))}
                      </div>

                      {m.applied ? (
                        <div className="flex items-center gap-1.5 pt-1 text-[11px] font-semibold text-emerald-400">
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          Applied {m.appliedLog?.length ?? m.preview.length} change(s) to live canvas!
                        </div>
                      ) : (
                        <div className="flex items-center gap-2 pt-1">
                          <button
                            type="button"
                            disabled={applyingPlanIdx === i || activeProject.status === "APPROVED"}
                            onClick={() => handleApplyPlan(i, m.operations || [])}
                            className="inline-flex items-center gap-1 rounded-md bg-emerald-600 px-3 py-1 text-[11px] font-semibold text-white hover:bg-emerald-500 disabled:opacity-40"
                          >
                            {applyingPlanIdx === i ? "Applying..." : `Apply ${m.preview.length} Change(s)`}
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              setChatHistory((prev) =>
                                prev.map((item, idx) =>
                                  idx === i ? { ...item, preview: [], operations: [] } : item
                                )
                              )
                            }
                            className="rounded-md border border-slate-700 px-2.5 py-1 text-[11px] text-slate-400 hover:text-white"
                          >
                            Discard
                          </button>
                        </div>
                      )}
                    </div>
                  )}

                  {m.engine && (
                    <div className="text-[9.5px] font-mono text-violet-300/70">via {m.engine}</div>
                  )}
                </div>
              ))}
              {chatLoading && (
                <div className="mr-4 rounded-xl border border-slate-800 bg-slate-900 px-3 py-2 text-slate-400 italic">
                  {chatMode === "edit"
                    ? "Co-Architect is planning surgical model changes..."
                    : "Analyzing active Medallion model..."}
                </div>
              )}
            </div>

            {/* Quick feedback suggestions */}
            {chatMode === "edit" && (
              <div className="flex flex-wrap gap-1 border-t border-slate-800/70 bg-slate-950/40 px-3 py-1.5">
                {[
                  "Add column settlement_ts (TIMESTAMP) to ",
                  "Remove all Gold tables",
                  "Add new Silver table pymt_audit",
                ].map((chip) => (
                  <button
                    key={chip}
                    type="button"
                    onClick={() => setChatInput(chip)}
                    className="rounded border border-slate-800 bg-slate-900 px-2 py-0.5 text-[10px] text-slate-400 hover:border-violet-500/50 hover:text-violet-200"
                  >
                    {chip}
                  </button>
                ))}
              </div>
            )}

            <div className="flex items-center gap-1.5 border-t border-slate-800 p-2.5 bg-slate-950/60">
              <input
                value={chatInput}
                onChange={(e) => setChatInput(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && handleSendChat()}
                placeholder={
                  chatMode === "edit"
                    ? "e.g., Remove table cust and add settlement_ts (TIMESTAMP)..."
                    : "Ask about SCD2, Bronze, Metric Views..."
                }
                className="flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white focus:border-violet-400 focus:outline-none"
              />
              <button
                onClick={handleSendChat}
                disabled={chatLoading}
                className="rounded-lg bg-violet-600 p-2 text-white hover:bg-violet-500 disabled:opacity-50"
              >
                <Send className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}
      </main>

      {/* Modals */}
      {showAiModal && (
        <AiArchitectModal
          activeProject={activeProject}
          activeProjectId={activeProject?.id ?? null}
          activeProjectName={activeProject?.name ?? null}
          onClose={() => setShowAiModal(false)}
          onGenerated={(targetProjectId) => loadProjectById(targetProjectId, true)}
        />
      )}
      {showErwinModal && (
        <ErwinImportModal
          activeProjectId={activeProject?.id ?? null}
          activeProjectName={activeProject?.name ?? null}
          onClose={() => setShowErwinModal(false)}
          onImported={(targetProjectId) => loadProjectById(targetProjectId, true)}
        />
      )}
      {showDbxModal && activeProject && (
        <DatabricksModal
          projectId={activeProject.id}
          projectStatus={activeProject.status}
          targetPlatform={activeProject.target_platform || "databricks"}
          onClose={() => setShowDbxModal(false)}
          onOpenApproval={() => setShowApprovalModal(true)}
          onReverseEngineered={() => loadProjectById(activeProject.id, true)}
        />
      )}
      {showRetargetModal && activeProject && (
        <RetargetPlatformModal
          project={activeProject}
          onClose={() => setShowRetargetModal(false)}
          onCompleted={(nextId) => loadProjectById(nextId, true)}
        />
      )}
      {showCompareModal && activeProject && (
        <CompleteCompareModal
          project={activeProject}
          onClose={() => setShowCompareModal(false)}
          onRestored={() => loadProjectById(activeProject.id, false)}
        />
      )}

      {/* Live Multi-User / MCP Real-Time Sync Toast */}
      {liveToast && (
        <div className="fixed bottom-5 left-1/2 -translate-x-1/2 z-50 flex items-center gap-2.5 rounded-xl border border-emerald-400/50 bg-slate-950/95 px-4 py-2.5 text-xs text-emerald-100 shadow-2xl backdrop-blur">
          <Radio className="h-4 w-4 text-emerald-400 animate-pulse shrink-0" />
          <span>
            <strong className="uppercase text-emerald-300 text-[10px] mr-1.5">[{liveToast.source}]</strong>
            {liveToast.summary}
          </span>
          <button onClick={() => setLiveToast(null)} className="text-slate-400 hover:text-white ml-1">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}
      {showApprovalModal && activeProject && (
        <ModelApprovalModal
          project={activeProject}
          currentUser={currentUser}
          onClose={() => setShowApprovalModal(false)}
          onStatusChanged={() => loadProjectById(activeProject.id, false)}
        />
      )}
      {showAddTableModal && activeProject && (
        <AddTableModal
          project={activeProject}
          onClose={() => setShowAddTableModal(false)}
          onCreated={async (created) => {
            await loadProjectById(activeProject.id, true);
            setSelectedEntity(created);
          }}
        />
      )}
      {showRelsModal && activeProject && (
        <RelationshipsModal
          project={activeProject}
          onClose={() => setShowRelsModal(false)}
          onUpdated={() => loadProjectById(activeProject.id, false)}
        />
      )}
      {showSettingsModal && (
        <SettingsModal
          settings={settings}
          onClose={() => setShowSettingsModal(false)}
          onSaved={(u) => setSettings(u)}
        />
      )}
      {showGuideModal && (
        <UserGuideModal
          initialTab={guideInitialTab}
          onClose={() => setShowGuideModal(false)}
        />
      )}

      {/* New Blank Model Modal */}
      {showNewProj && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-2xl border border-slate-700 bg-[#0d1424] p-6 space-y-4">
            <h3 className="text-base font-bold text-white">Create New Blank Data Model</h3>
            <div className="space-y-3 text-xs">
              <div>
                <label className="block text-slate-400 mb-1">Model Name</label>
                <input
                  value={newProjName}
                  onChange={(e) => setNewProjName(e.target.value)}
                  placeholder="e.g., Supply Chain Telemetry Lakehouse"
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Business Domain / Schema</label>
                <input
                  value={newProjDomain}
                  onChange={(e) => setNewProjDomain(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-white"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Target Physical Platform (Strict Native Datatypes)</label>
                <select
                  value={newProjPlatform}
                  onChange={(e) => setNewProjPlatform(e.target.value)}
                  className="w-full rounded-lg border border-sky-500/40 bg-slate-900 px-3 py-2 text-xs font-semibold text-sky-200"
                >
                  <option value="databricks">Databricks Unity Catalog (Delta Lake)</option>
                  <option value="snowflake">Snowflake Data Cloud</option>
                  <option value="bigquery">Google BigQuery</option>
                  <option value="iceberg">Apache Iceberg (Spark / Trino)</option>
                  <option value="postgres">PostgreSQL</option>
                </select>
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button
                onClick={() => setShowNewProj(false)}
                className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300"
              >
                Cancel
              </button>
              <button
                onClick={handleCreateProject}
                className="rounded-lg bg-indigo-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500"
              >
                Create Blank Model
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
