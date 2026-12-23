"use client";

import React, { useEffect, useState } from "react";
import { X, Cpu, Database, Plug, Save, CheckCircle2, Copy, Zap, AlertCircle, Loader2, RefreshCw } from "lucide-react";
import { WorkspaceSettings } from "@/lib/types";
import { api } from "@/lib/api";

interface SettingsModalProps {
  settings: WorkspaceSettings;
  onClose: () => void;
  onSaved: (updated: WorkspaceSettings) => void;
}

const PROVIDER_DEFAULTS: Record<string, { model: string; baseUrl: string }> = {
  demo: { model: "gpt-4.1", baseUrl: "" },
  openrouter: { model: "deepseek/deepseek-chat", baseUrl: "https://openrouter.ai/api/v1" },
  openai: { model: "gpt-4.1", baseUrl: "https://api.openai.com/v1" },
  anthropic: { model: "claude-sonnet-4-20250514", baseUrl: "https://api.anthropic.com" },
  gemini: { model: "gemini-2.5-flash", baseUrl: "" },
  azure_foundry: { model: "gpt-4.1", baseUrl: "" },
  databricks: { model: "databricks-meta-llama-3-3-70b-instruct", baseUrl: "" },
  custom: { model: "deepseek-chat", baseUrl: "" },
};

const OPENROUTER_PRESETS = [
  { id: "deepseek/deepseek-chat", label: "DeepSeek V3 (Ultra-Cheap)" },
  { id: "deepseek/deepseek-r1", label: "DeepSeek R1 (Reasoning)" },
  { id: "google/gemini-2.5-flash", label: "Gemini 2.5 Flash" },
  { id: "anthropic/claude-sonnet-4", label: "Claude Sonnet 4" },
  { id: "meta-llama/llama-3.3-70b-instruct", label: "Llama 3.3 70B" },
];

export function SettingsModal({ settings, onClose, onSaved }: SettingsModalProps) {
  const [tab, setTab] = useState<"llm" | "databricks" | "mcp">("llm");
  const [orgName, setOrgName] = useState(settings.organization_name);
  const [llmProvider, setLlmProvider] = useState(settings.llm_provider);
  const [llmModel, setLlmModel] = useState(settings.llm_model);
  const [llmApiKey, setLlmApiKey] = useState("");
  const [llmBaseUrl, setLlmBaseUrl] = useState(settings.llm_base_url);
  const [llmApiVersion, setLlmApiVersion] = useState(settings.llm_api_version);

  const [dbxMode, setDbxMode] = useState(settings.databricks_mode);
  const [dbxHost, setDbxHost] = useState(settings.databricks_host);
  const [dbxWarehouse, setDbxWarehouse] = useState(settings.databricks_warehouse_id);
  const [dbxToken, setDbxToken] = useState("");
  const [dbxEnv, setDbxEnv] = useState(settings.databricks_default_env);

  const [mcpConfig, setMcpConfig] = useState<any | null>(null);
  const [rotatingToken, setRotatingToken] = useState(false);
  const [rotateNotice, setRotateNotice] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState(false);
  const [copied, setCopied] = useState<string | null>(null);
  const [testingLlm, setTestingLlm] = useState(false);
  const [testResult, setTestResult] = useState<{
    ok: boolean;
    message: string;
    latency_ms: number;
  } | null>(null);

  const handleTestLlm = async () => {
    setTestingLlm(true);
    setTestResult(null);
    try {
      const res = await api.testLlmConnection({
        llm_provider: llmProvider,
        llm_model: llmModel,
        llm_api_key: llmApiKey || undefined,
        llm_base_url: llmBaseUrl,
        llm_api_version: llmApiVersion,
      });
      setTestResult(res);
    } catch (e: any) {
      setTestResult({ ok: false, message: e.message || "Test failed", latency_ms: 0 });
    } finally {
      setTestingLlm(false);
    }
  };

  const handleRotateMcpToken = async () => {
    if (
      !confirm(
        "Rotate the MCP connector token? The old token and old ChatGPT/IDE connector configs will stop working immediately."
      )
    ) {
      return;
    }
    setRotatingToken(true);
    setRotateNotice(null);
    try {
      const updated = await api.rotateMcpToken();
      setMcpConfig(updated);
      setRotateNotice(
        "MCP token rotated successfully. The previous token is now invalid — copy the updated snippet below into your IDE / ChatGPT."
      );
    } catch (e: any) {
      setRotateNotice(e.message || "Failed to rotate MCP token.");
    } finally {
      setRotatingToken(false);
    }
  };

  useEffect(() => {
    api.getMcpConfig().then(setMcpConfig).catch(() => {});
  }, []);

  const handleSave = async () => {
    setSaving(true);
    setSavedNotice(false);
    try {
      const updated = await api.updateSettings({
        organization_name: orgName,
        llm_provider: llmProvider,
        llm_model: llmModel,
        llm_api_key: llmApiKey || undefined,
        llm_base_url: llmBaseUrl,
        llm_api_version: llmApiVersion,
        databricks_mode: dbxMode,
        databricks_host: dbxHost,
        databricks_warehouse_id: dbxWarehouse,
        databricks_token: dbxToken || undefined,
        databricks_default_env: dbxEnv,
      });
      onSaved(updated);
      setSavedNotice(true);
    } finally {
      setSaving(false);
    }
  };

  const copyText = (key: string, val: string) => {
    navigator.clipboard.writeText(val);
    setCopied(key);
    setTimeout(() => setCopied(null), 1800);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="w-full max-w-3xl rounded-2xl border border-slate-700 bg-[#0d1424] shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
        <div className="flex items-center justify-between border-b border-slate-800 px-6 py-4 bg-slate-900">
          <div>
            <h2 className="text-base font-bold text-white">
              Workspace Settings — BYO-LLM, Platform Connections &amp; MCP Server
            </h2>
            <p className="text-xs text-slate-400">
              Configure Smart Demo Mode or BYO-LLM providers, multi-platform deployment connections, and ChatGPT / IDE MCP integration.
            </p>
          </div>
          <button onClick={onClose} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex border-b border-slate-800 px-6 bg-slate-950/50 gap-1">
          {[
            ["llm", "BYO-LLM AI Provider", Cpu],
            ["databricks", "Platform Connections", Database],
            ["mcp", "MCP Server (ChatGPT / Claude / IDEs)", Plug],
          ].map(([key, label, Icon]: any) => (
            <button
              key={key}
              onClick={() => setTab(key)}
              className={`inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                tab === key
                  ? "border-indigo-400 text-indigo-300"
                  : "border-transparent text-slate-400 hover:text-slate-200"
              }`}
            >
              <Icon className="h-3.5 w-3.5" /> {label}
            </button>
          ))}
        </div>

        <div className="flex-1 overflow-y-auto p-6 space-y-4 text-xs">
          {tab === "llm" && (
            <div className="space-y-4">
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">Organization / Tenant Name</label>
                <input
                  value={orgName}
                  onChange={(e) => setOrgName(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] text-slate-400 mb-1">LLM Provider</label>
                  <select
                    value={llmProvider}
                    onChange={(e) => {
                      const next = e.target.value;
                      setLlmProvider(next);
                      const def = PROVIDER_DEFAULTS[next];
                      if (def) {
                        setLlmModel(def.model);
                        if (def.baseUrl || next === "openrouter" || next === "demo") {
                          setLlmBaseUrl(def.baseUrl);
                        }
                      }
                    }}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white"
                  >
                    <option value="demo">Smart Demo Mode (Deterministic — No Key Required)</option>
                    <option value="openrouter">OpenRouter (DeepSeek, Gemini, Claude, Llama)</option>
                    <option value="openai">OpenAI (GPT-4.1 / GPT-4o)</option>
                    <option value="anthropic">Anthropic (Claude Sonnet / Opus)</option>
                    <option value="gemini">Google Gemini</option>
                    <option value="azure_foundry">Azure AI Foundry (Enterprise)</option>
                    <option value="databricks">Databricks Foundation Model Serving</option>
                    <option value="custom">Custom OpenAI-Compatible Endpoint</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[11px] text-slate-400 mb-1">Model / Deployment Name</label>
                  <input
                    value={llmModel}
                    onChange={(e) => setLlmModel(e.target.value)}
                    placeholder="deepseek/deepseek-chat or gpt-4.1"
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-xs text-white"
                  />
                </div>
              </div>

              {llmProvider === "openrouter" && (
                <div className="rounded-xl border border-emerald-500/30 bg-emerald-950/20 p-3 space-y-2">
                  <div className="text-[11px] font-semibold text-emerald-300">
                    OpenRouter Quick Model Presets (1-click select):
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {OPENROUTER_PRESETS.map((p) => (
                      <button
                        key={p.id}
                        type="button"
                        onClick={() => setLlmModel(p.id)}
                        className={`rounded-lg px-2.5 py-1 text-[11px] font-medium border transition ${
                          llmModel === p.id
                            ? "border-emerald-400 bg-emerald-600/30 text-white"
                            : "border-slate-700 bg-slate-900 text-slate-300 hover:border-emerald-500/60"
                        }`}
                      >
                        {p.label} <span className="font-mono text-[10px] opacity-70">({p.id})</span>
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {llmProvider !== "demo" && (
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-[11px] text-slate-400 mb-1">
                      API Key {settings.llm_api_key_set && <span className="text-emerald-400">(Saved)</span>}
                    </label>
                    <input
                      type="password"
                      value={llmApiKey}
                      onChange={(e) => setLlmApiKey(e.target.value)}
                      placeholder="Enter new key to update..."
                      className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-xs text-white"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] text-slate-400 mb-1">
                      Base Endpoint URL {llmProvider === "openrouter" ? "(Auto-set for OpenRouter)" : "(Required for Azure Foundry / Databricks / Custom)"}
                    </label>
                    <input
                      value={llmBaseUrl}
                      onChange={(e) => setLlmBaseUrl(e.target.value)}
                      placeholder={
                        llmProvider === "openrouter"
                          ? "https://openrouter.ai/api/v1"
                          : "https://my-foundry.openai.azure.com"
                      }
                      className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-xs text-white"
                    />
                  </div>
                  {llmProvider === "azure_foundry" && (
                    <div>
                      <label className="block text-[11px] text-slate-400 mb-1">Azure API Version</label>
                      <input
                        value={llmApiVersion}
                        onChange={(e) => setLlmApiVersion(e.target.value)}
                        className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-xs text-white"
                      />
                    </div>
                  )}
                </div>
              )}

              <div className="flex flex-wrap items-center gap-3 pt-1">
                <button
                  type="button"
                  onClick={handleTestLlm}
                  disabled={testingLlm}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-sky-500/40 bg-sky-500/15 px-3.5 py-2 text-xs font-semibold text-sky-200 hover:bg-sky-500/25 disabled:opacity-50"
                >
                  {testingLlm ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Zap className="h-3.5 w-3.5 text-sky-300" />
                  )}
                  {testingLlm ? "Testing Connection..." : "Test LLM Connection"}
                </button>
                {testingLlm && (
                  <span className="text-[11px] text-sky-300">
                    Probing {llmProvider} ({llmModel})...
                  </span>
                )}
              </div>

              {testResult && (
                <div
                  className={`flex items-start gap-2 rounded-lg border p-3 text-xs ${
                    testResult.ok
                      ? "border-emerald-500/40 bg-emerald-950/30 text-emerald-200"
                      : "border-rose-500/40 bg-rose-950/30 text-rose-200"
                  }`}
                >
                  {testResult.ok ? (
                    <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400 mt-0.5" />
                  ) : (
                    <AlertCircle className="h-4 w-4 shrink-0 text-rose-400 mt-0.5" />
                  )}
                  <span className="break-words">{testResult.message}</span>
                </div>
              )}

              <div className="rounded-xl border border-indigo-500/30 bg-indigo-950/25 p-3.5 text-[11.5px] text-indigo-200 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <strong>Smart Demo Mode vs. BYO-LLM — When Is an API Key Needed?</strong>
                  <span className="rounded-full bg-emerald-500/15 border border-emerald-400/30 px-2 py-0.5 text-[10px] text-emerald-300 font-semibold">
                    Zero Key Required for MCP &amp; Core Modeling
                  </span>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-[11px] text-slate-300">
                  <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5 space-y-1">
                    <div className="font-semibold text-indigo-200">Uses This Web Studio Provider:</div>
                    <ul className="space-y-0.5 text-slate-300">
                      <li>• <strong>AI Medallion Modeler</strong> (Silver, Gold Kimball &amp; Metric Views)</li>
                      <li>• <strong>Co-Architect Chat &amp; Surgical Editor</strong> (in-browser prompts)</li>
                      <li>• <strong>AI Auto-Document &amp; PII Enrich</strong> (Inspector 1-click metadata)</li>
                    </ul>
                    <div className="text-[10px] text-slate-400 pt-1">
                      <strong>Smart Demo Mode</strong> runs a deterministic built-in engine (no key, zero cost). Add a BYO-LLM key when you want richer frontier-model reasoning inside the web UI.
                    </div>
                  </div>
                  <div className="rounded-lg border border-emerald-500/25 bg-emerald-950/15 p-2.5 space-y-1">
                    <div className="font-semibold text-emerald-300">No Backend LLM Key Needed For:</div>
                    <ul className="space-y-0.5 text-slate-300">
                      <li>• <strong>ChatGPT / Claude / Cursor / Antigravity MCP</strong> (uses your AI client&apos;s own LLM!)</li>
                      <li>• <strong>Bronze JSON / XML / CSV / SQL / Parquet</strong> schema parsing</li>
                      <li>• <strong>Erwin XML Import, Strict Platform Types &amp; Retarget/Clone</strong></li>
                      <li>• <strong>Complete Compare, Multi-Platform DDL, Excel S2T &amp; Word Docs</strong></li>
                    </ul>
                  </div>
                </div>
              </div>
            </div>
          )}

          {tab === "databricks" && (
            <div className="space-y-4">
              {/* Multi-Platform Support & Connection Matrix */}
              <div className="rounded-xl border border-slate-700/80 bg-slate-900/70 p-3.5 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <div className="font-semibold text-white text-xs">
                    Supported Data Platforms &amp; Connection Modes
                  </div>
                  <span className="rounded-full border border-sky-400/35 bg-sky-500/10 px-2 py-0.5 text-[10px] font-semibold text-sky-300">
                    5 Native Engines Supported
                  </span>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[11px]">
                  <div className="rounded-lg border border-orange-500/30 bg-orange-950/15 p-2.5 space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-orange-200">Databricks Unity Catalog</span>
                      <span className="rounded bg-emerald-500/20 px-1.5 py-0.5 text-[9.5px] font-semibold text-emerald-300">
                        Live API + DDL
                      </span>
                    </div>
                    <p className="text-[10.5px] text-slate-300 leading-relaxed">
                      Full native modeling, DDL/CI-CD packs, plus optional <strong>live SQL Warehouse execution</strong>, Unity Catalog reverse-engineering &amp; live schema drift (configure below).
                    </p>
                  </div>
                  <div className="rounded-lg border border-sky-500/30 bg-sky-950/15 p-2.5 space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-sky-200">Snowflake · BigQuery · Iceberg · PostgreSQL</span>
                      <span className="rounded bg-sky-500/20 px-1.5 py-0.5 text-[9.5px] font-semibold text-sky-200">
                        Credential-Free
                      </span>
                    </div>
                    <p className="text-[10.5px] text-slate-300 leading-relaxed">
                      No credentials required: strict native datatype enforcement, 1-click Retarget/Clone, Complete Compare <code>ALTER TABLE</code> diffs, <code>sqlglot</code>-verified DDL &amp; CI/CD packs, plus <code>.sql</code> (<code>GET_DDL</code>/<code>pg_dump</code>) import.
                    </p>
                  </div>
                </div>
              </div>

              {/* Optional Databricks Live Dev SQL Warehouse Connection */}
              <div className="rounded-xl border border-slate-800 bg-slate-950/50 p-4 space-y-3.5">
                <div className="text-xs font-semibold text-slate-200">
                  Databricks Dev SQL Warehouse Connection <span className="text-[11px] font-normal text-slate-400">(Optional — leave in Sandbox Simulator for zero-setup demos)</span>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-[11px] text-slate-400 mb-1">Default Execution Mode</label>
                    <select
                      value={dbxMode}
                      onChange={(e) => setDbxMode(e.target.value)}
                      className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white"
                    >
                      <option value="sandbox">Dev Sandbox Simulator (Safe for Demos)</option>
                      <option value="live">Live Databricks Workspace (SQL Warehouse API)</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-[11px] text-slate-400 mb-1">Default Target Environment</label>
                    <input
                      value={dbxEnv}
                      onChange={(e) => setDbxEnv(e.target.value)}
                      className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-xs text-white"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-[11px] text-slate-400 mb-1">Databricks Workspace URL</label>
                  <input
                    value={dbxHost}
                    onChange={(e) => setDbxHost(e.target.value)}
                    placeholder="https://adb-1234567890123456.7.azuredatabricks.net"
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-xs text-white"
                  />
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-[11px] text-slate-400 mb-1">SQL Warehouse ID</label>
                    <input
                      value={dbxWarehouse}
                      onChange={(e) => setDbxWarehouse(e.target.value)}
                      placeholder="e.g., 8a1b2c3d4e5f6789"
                      className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-xs text-white"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] text-slate-400 mb-1">
                      User PAT / OAuth Token {settings.databricks_token_set && <span className="text-emerald-400">(Saved)</span>}
                    </label>
                    <input
                      type="password"
                      value={dbxToken}
                      onChange={(e) => setDbxToken(e.target.value)}
                      placeholder="dapi..."
                      className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-xs text-white"
                    />
                  </div>
                </div>
                <p className="text-[11px] text-slate-400">
                  Direct Databricks execution uses the architect&apos;s scoped token so Unity Catalog RBAC is strictly enforced. QA, Pre-Prod &amp; Prod across all 5 platforms promote via exported CI/CD migration packs.
                </p>
              </div>
            </div>
          )}

          {tab === "mcp" && mcpConfig && (
            <div className="space-y-4">
              <div className="rounded-xl border border-emerald-500/30 bg-emerald-950/20 p-3.5 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-emerald-300 text-xs">
                    Live MCP Server Endpoint ({mcpConfig.protocol})
                  </span>
                  <div className="flex items-center gap-2">
                    {mcpConfig.server_version && (
                      <span className="rounded-full bg-emerald-500/15 border border-emerald-400/30 px-2 py-0.5 text-[10px] font-mono text-emerald-200">
                        v{mcpConfig.server_version}
                      </span>
                    )}
                    <button
                      type="button"
                      onClick={handleRotateMcpToken}
                      disabled={rotatingToken}
                      className="inline-flex items-center gap-1 rounded-lg border border-amber-400/40 bg-amber-500/15 px-2.5 py-1 text-[10.5px] font-semibold text-amber-200 hover:bg-amber-500/25 disabled:opacity-50"
                      title="Immediately revoke the current MCP token and generate a fresh one"
                    >
                      <RefreshCw className={`h-3 w-3 ${rotatingToken ? "animate-spin" : ""}`} />
                      {rotatingToken ? "Rotating..." : "Rotate MCP Token"}
                    </button>
                  </div>
                </div>
                <div className="flex items-center justify-between gap-2 rounded bg-slate-950 px-3 py-2 font-mono text-xs text-white">
                  <span>{mcpConfig.endpoint}</span>
                  <button
                    onClick={() => copyText("url", mcpConfig.endpoint)}
                    className="inline-flex items-center gap-1 text-[11px] text-indigo-300 hover:text-white"
                  >
                    <Copy className="h-3.5 w-3.5" /> {copied === "url" ? "Copied!" : "Copy"}
                  </button>
                </div>
                <p className="text-[10.5px] text-emerald-200/80">
                  Protected by <strong>Bearer token authentication</strong> on <code>/api/mcp</code> (included in the Claude Code, Antigravity, Cursor &amp; VS Code snippets below) and a private secret URL (<code>/api/mcp/c/&lt;token&gt;</code>) for ChatGPT Desktop. Keep your token private and rotate it anytime if exposed.
                </p>
                {rotateNotice && (
                  <div className="rounded-lg border border-amber-400/40 bg-amber-950/35 px-3 py-2 text-[11px] text-amber-100">
                    {rotateNotice}
                  </div>
                )}
              </div>

              {Array.isArray(mcpConfig.guardrails) && mcpConfig.guardrails.length > 0 && (
                <div className="rounded-xl border border-amber-500/35 bg-amber-950/20 p-3.5 space-y-1.5">
                  <div className="font-semibold text-amber-200 text-xs">
                    Server-Side Governance Guardrails (Strictly Enforced for All IDEs)
                  </div>
                  <ul className="space-y-1 text-[11px] text-amber-100/85">
                    {mcpConfig.guardrails.map((g: string, i: number) => (
                      <li key={i}>• {g}</li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <span className="font-semibold text-slate-200">Claude Code / Antigravity MCP Config</span>
                    <button
                      onClick={() =>
                        copyText("claude", JSON.stringify(mcpConfig.snippets.claude_code_antigravity, null, 2))
                      }
                      className="text-[11px] text-indigo-300 hover:text-white"
                    >
                      {copied === "claude" ? "Copied!" : "Copy JSON"}
                    </button>
                  </div>
                  <pre className="rounded-lg border border-slate-800 bg-[#060911] p-3 font-mono text-[10.5px] text-sky-200 overflow-auto">
                    {JSON.stringify(mcpConfig.snippets.claude_code_antigravity, null, 2)}
                  </pre>
                </div>
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <span className="font-semibold text-slate-200">VS Code / GitHub Copilot (`mcp.json`)</span>
                    <button
                      onClick={() =>
                        copyText("vscode", JSON.stringify(mcpConfig.snippets.vscode_copilot, null, 2))
                      }
                      className="text-[11px] text-indigo-300 hover:text-white"
                    >
                      {copied === "vscode" ? "Copied!" : "Copy JSON"}
                    </button>
                  </div>
                  <pre className="rounded-lg border border-slate-800 bg-[#060911] p-3 font-mono text-[10.5px] text-sky-200 overflow-auto">
                    {JSON.stringify(mcpConfig.snippets.vscode_copilot, null, 2)}
                  </pre>
                </div>
                {mcpConfig.snippets.cursor && (
                  <div>
                    <div className="flex items-center justify-between mb-1">
                      <span className="font-semibold text-slate-200">Cursor (`.cursor/mcp.json`)</span>
                      <button
                        onClick={() =>
                          copyText("cursor", JSON.stringify(mcpConfig.snippets.cursor, null, 2))
                        }
                        className="text-[11px] text-indigo-300 hover:text-white"
                      >
                        {copied === "cursor" ? "Copied!" : "Copy JSON"}
                      </button>
                    </div>
                    <pre className="rounded-lg border border-slate-800 bg-[#060911] p-3 font-mono text-[10.5px] text-sky-200 overflow-auto">
                      {JSON.stringify(mcpConfig.snippets.cursor, null, 2)}
                    </pre>
                  </div>
                )}
                {mcpConfig.snippets.chatgpt_connector && (
                  <div>
                    <div className="flex items-center justify-between mb-1">
                      <span className="font-semibold text-slate-200">ChatGPT (Custom MCP Connector)</span>
                      <button
                        onClick={() =>
                          copyText("chatgpt", JSON.stringify(mcpConfig.snippets.chatgpt_connector, null, 2))
                        }
                        className="text-[11px] text-indigo-300 hover:text-white"
                      >
                        {copied === "chatgpt" ? "Copied!" : "Copy Info"}
                      </button>
                    </div>
                    <pre className="rounded-lg border border-slate-800 bg-[#060911] p-3 font-mono text-[10.5px] text-sky-200 overflow-auto whitespace-pre-wrap">
                      {JSON.stringify(mcpConfig.snippets.chatgpt_connector, null, 2)}
                    </pre>
                  </div>
                )}
              </div>

              <div>
                <div className="font-semibold text-slate-200 mb-1.5">
                  Exposed Governed MCP Tools ({mcpConfig.tools_count})
                </div>
                <div className="grid grid-cols-1 gap-1.5">
                  {mcpConfig.tools.map((t: any) => {
                    const cat = t.category || "read";
                    const badgeStyle =
                      cat === "co_architect"
                        ? "bg-violet-500/20 border-violet-400/30 text-violet-200"
                        : cat === "write_draft"
                        ? "bg-sky-500/20 border-sky-400/30 text-sky-200"
                        : cat === "governance"
                        ? "bg-amber-500/20 border-amber-400/30 text-amber-200"
                        : "bg-emerald-500/15 border-emerald-400/30 text-emerald-200";
                    const badgeLabel =
                      cat === "co_architect"
                        ? "CO-ARCHITECT"
                        : cat === "write_draft"
                        ? "DRAFT WRITE"
                        : cat === "governance"
                        ? "GOVERNANCE"
                        : "READ";
                    return (
                      <div key={t.name} className="rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-2">
                        <div className="flex items-center gap-2 mb-0.5">
                          <span className="font-mono font-semibold text-indigo-300">{t.name}</span>
                          <span className={`rounded border px-1.5 py-0.5 text-[9.5px] font-bold ${badgeStyle}`}>
                            {badgeLabel}
                          </span>
                        </div>
                        <div className="text-[11px] text-slate-400">{t.description}</div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          )}

          {savedNotice && (
            <div className="flex items-center gap-2 rounded-lg border border-emerald-500/40 bg-emerald-950/30 p-3 text-emerald-200">
              <CheckCircle2 className="h-4 w-4 text-emerald-400" />
              Settings saved successfully!
            </div>
          )}
        </div>

        <div className="flex items-center justify-between gap-3 border-t border-slate-800 px-6 py-3.5 bg-slate-950/60">
          <div className="min-w-0 flex-1 text-xs">
            {tab === "llm" && testResult && (
              <span
                className={`inline-flex items-center gap-1.5 truncate font-medium ${
                  testResult.ok ? "text-emerald-300" : "text-rose-300"
                }`}
              >
                {testResult.ok ? (
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                ) : (
                  <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                )}
                <span className="truncate">{testResult.message}</span>
              </span>
            )}
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-slate-700 px-4 py-2 text-xs font-medium text-slate-300 hover:bg-slate-800"
            >
              Close
            </button>
            {tab !== "mcp" && (
              <button
                type="button"
                onClick={handleSave}
                disabled={saving}
                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
              >
                <Save className="h-3.5 w-3.5" /> {saving ? "Saving..." : "Save Settings"}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
