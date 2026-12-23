"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  X,
  BookOpen,
  CheckSquare,
  Sparkles,
  Layers,
  ShieldCheck,
  Cpu,
  GitBranch,
  ExternalLink,
  FileSpreadsheet,
  KeyRound,
  ArrowRightLeft,
  Sliders,
} from "lucide-react";

interface GuideSection {
  id: string;
  title: string;
  badge: string;
  icon: React.ReactNode;
  summary: string;
  steps: string[];
  proTip?: string;
}

const GUIDE_SECTIONS: GuideSection[] = [
  {
    id: "auth-otp",
    title: "1. Account Registration, Email/Phone OTP & Multi-User Access",
    badge: "Auth & OTP",
    icon: <KeyRound className="h-4 w-4 text-emerald-400" />,
    summary:
      "LakeModel AI uses passwordless 6-digit OTP sign-in via Email or Phone Number (plus automatic enterprise SSO support for Cloudflare Access & Databricks OBO) so every architect has a verified identity for audit trails and peer review.",
    steps: [
      "Create Account: On the welcome screen, choose 'Create Account', enter your Full Name, Email Address or Phone Number, optional Organization, and Role, then click 'Send 6-Digit Verification Code (OTP)'.",
      "Local Open-Source Preview vs. Live SMTP/SMS: When running locally without external mail/SMS credentials configured, LakeModel AI automatically displays your 6-digit code on screen (with an 'Auto-Fill Code' button) and logs it to the backend terminal. For production self-hosting, add SMTP or Twilio settings in `backend/.env` (see `.env.example`).",
      "Sign In & Sign Out: Returning users select 'Sign In (OTP)', enter their registered email or phone, verify the 6-digit code, and stay signed in via a secure 14-day HttpOnly session cookie. Use the Sign Out button in the top-right user badge anytime to switch accounts.",
      "Why Identity Is Verified Server-Side: Your signed-in account automatically becomes the Owner on new models, appears in Live SSE Presence & Checkout Locks, and is strictly enforced during Peer Review and 2-Architect Standards Quorum so nobody can spoof another architect's approval.",
    ],
    proTip:
      "Testing peer approval with teammates? Each person simply registers their own email/phone! Testing solo? Open a Private/Incognito browser window to sign in as a second peer architect side-by-side and watch live SSE updates appear in real time.",
  },
  {
    id: "quickstart",
    title: "2. Quick Start, Repository Safety & Impact Analysis",
    badge: "Start Here",
    icon: <Layers className="h-4 w-4 text-indigo-400" />,
    summary:
      "LakeModel AI intentionally starts on the Repository Home with no model open so you never accidentally overwrite another architect's work.",
    steps: [
      "Browse saved models on the Repository Home and click 'Open Model' on 'Enterprise Retail Event Hub Lakehouse' (pre-seeded & APPROVED) for an instant guided walkthrough.",
      "Use 'New Blank Model', 'AI Medallion Modeler', or 'Import Erwin XML' to start a brand-new DRAFT model safely—choosing your Target Physical Platform (Databricks, Snowflake, BigQuery, Iceberg, or PostgreSQL).",
      "Toggle Business (Logical) vs. Physical views, switch between Crow's Foot (IE) and Arrows, search any table/column with Ctrl+K, drag tables freely, or click 'Auto-Layout (ELK)' to snap into clean Medallion columns.",
      "Column-Level Impact Analysis: Click any column row directly inside a table card on the ERD to highlight every upstream and downstream impacted table, column, and Metric View across Bronze → Silver → Gold.",
    ],
    proTip:
      "Click a table header to open the right-hand Inspector, where you can edit columns with native platform datatype autocomplete, toggle PK/FK/PII/NOT NULL, set Liquid Clustering keys, or run 'Auto-Document'.",
  },
  {
    id: "ai-medallion",
    title: "3. AI Medallion Modeler (JSON & XML Streams)",
    badge: "Streaming AI",
    icon: <Sparkles className="h-4 w-4 text-violet-400" />,
    summary:
      "Turn semi-structured Event Hub JSON or XML payloads plus plain-English requirements into Bronze Raw (VARIANT/JSON), Bronze Hydrate (source-faithful), Silver Relational, Gold Kimball Star Schema, S2T mappings, and Semantic Metric Views.",
    steps: [
      "Click 'AI Medallion Modeler' in the top bar. If a model is already open, explicitly pick 'Create Brand-New Model' (safe default), 'Append to Open Model', or 'Replace Open Model' and select your Target Physical Platform.",
      "Pick 'Event Hub / File JSON' or 'Event Hub / File XML'—upload a file, paste your payload, or click the 'Event Hub JSON' / 'Shipment XML' Quick Sample buttons.",
      "Choose which Medallion layers to build using the checkboxes—or type natural-language exclusions like 'DO NOT generate Gold or metric views' (checkboxes uncheck automatically!).",
      "Click 'Generate Medallion Model', review the created table chips, and click 'View on Canvas →'.",
    ],
    proTip:
      "Bronze Raw uses clean underscore-free metadata columns (raw_payload, ingest_ts, record_hash) and Bronze Hydrate preserves exact source field names.",
  },
  {
    id: "direct-bronze",
    title: "4. Structured Sources → Direct Bronze (SQL, CSV & Excel Specs)",
    badge: "Direct Bronze",
    icon: <FileSpreadsheet className="h-4 w-4 text-orange-400" />,
    summary:
      "Upload or paste SQL Table Scripts (.sql), Sample CSV files (.csv), Source Specification Spreadsheets (.xlsx/.csv), or Parquet files to create clean 'BRONZE' tables directly—skipping Bronze Raw and Hydrate staging completely.",
    steps: [
      "Open 'AI Medallion Modeler' and choose a structured format: SQL Table Script (.sql), Sample CSV Data (.csv), Source Spec Spreadsheet (.xlsx/.csv), or Parquet (.parquet). Notice Bronze Raw automatically hides and switches to 'Bronze (Direct — Source Names)'.",
      "SQL Table Script (.sql): Upload or paste single- or multi-table CREATE TABLE DDL (SQL Server, Oracle, Postgres, MySQL, Snowflake, or Databricks). Preserves PKs, FKs, NOT NULL, and comments while converting types to your model's target physical platform.",
      "Sample CSV (.csv): Upload or paste a CSV with headers + sample rows. Auto-detects delimiter (comma, tab, pipe, semicolon) and infers platform-native types and nullability.",
      "Source Spec Spreadsheet (.xlsx / .csv): Upload an Excel workbook or paste a CSV data dictionary with flexible headers (Table Name, Column Name, Data Type, Length/Precision, Scale, Nullable/Required, PK, FK, PII, Description).",
      "Progressive Promotion Later (No Redoing!): If you only built Bronze first, reopen 'AI Medallion Modeler' anytime and switch to 'Promote Existing Model Layers' to generate Silver from Bronze (or Gold + Metric Views later from Silver)—leaving upstream tables untouched with S2T mappings wired automatically.",
    ],
    proTip:
      "Direct Bronze tables show a clean 'BRONZE' badge (no 'Raw' or 'Hydrate' label), obey your Global Casing & Bronze separator rule, and can be promoted selectively table-by-table into Silver and Gold anytime!",
  },
  {
    id: "co-architect",
    title: "5. AI Co-Architect (Surgical Model Editor)",
    badge: "Iterative AI",
    icon: <Sparkles className="h-4 w-4 text-fuchsia-400" />,
    summary:
      "Instead of regenerating an entire model from scratch, talk to AI Co-Architect like a senior data modeler to surgically add, modify, or remove tables, columns, data types, PII flags, and PK/FK links.",
    steps: [
      "Open any DRAFT or IN_REVIEW model and click 'Co-Architect' in the workspace toolbar.",
      "Keep mode on 'Edit Model (Surgical)' and type plain-English feedback, e.g.: 'Add column settlement_ts (TIMESTAMP_NTZ NOT NULL) to orders, add a Silver table loyalty_ledger, and remove all Gold tables.'",
      "Inspect the Preview Checklist (automatically checked against corporate Naming Standards AND your model's strict Target Platform datatypes) and click 'Apply Change(s)'—or toggle 'Auto-Apply'.",
      "Switch to 'Ask Only' mode anytime for read-only architectural Q&A (SCD2, Liquid Clustering, Genie Metric Views).",
    ],
    proTip:
      "APPROVED models are locked against accidental edits. Click 'APPROVED · Review → Create New Draft Revision' first to iterate safely.",
  },
  {
    id: "standards",
    title: "6. Corporate Standards & 2-Architect Quorum",
    badge: "Governance",
    icon: <ShieldCheck className="h-4 w-4 text-emerald-400" />,
    summary:
      "Enforce consistent enterprise naming in Silver & Gold while keeping Bronze source-faithful—protected by a strict 2+ distinct peer architect approval quorum.",
    steps: [
      "Open the 'Standards & Modeling Rules' tab (works with a model open or directly from Repository Home).",
      "Customize Global Identifier Styling (lowercase/UPPERCASE, Bronze vs. Silver/Gold word separators), Glossary Abbreviations, Class-Word Suffixes, and Custom AI Guardrails.",
      "Click 'Submit for Approval'—active corporate standards do NOT change until 2 distinct peer architects approve the Change Request.",
      "How to Complete 2-Architect Quorum Approval (Verified OTP Accounts): Because LakeModel AI enforces real server-side separation of duties, the proposer cannot approve their own Change Request. Have 2 other registered architects sign in with their own accounts (or test using 2 Private/Incognito windows or Sign Out → register/sign in as 2 peer accounts) and click 'Approve (1/2)' and 'Approve (2/2)' on the Approval Queue.",
      "Solo Single-Window Demo Mode (Optional): If you want to demonstrate the 2-architect quorum from one browser window without registering extra accounts, set `DEMO_PERSONA_SWITCHER=true` in `backend/.env` and restart the backend—the 'Acting Architect' persona dropdown will then appear in the top-right bar.",
    ],
    proTip:
      "Inside any open model, click 'Auto-Standardize' to deterministically bring all Silver & Gold names and platform datatypes to 100% compliance.",
  },
  {
    id: "model-approval",
    title: "7. Model Peer Review & Approval Gate (Step-by-Step)",
    badge: "1-Peer Gate",
    icon: <GitBranch className="h-4 w-4 text-sky-400" />,
    summary:
      "Every new model starts as DRAFT and must be approved by a different peer architect (separation of duties enforced server-side) before DDL Deploy, CI/CD Export, and Business Portal publishing unlock.",
    steps: [
      "Step 1 — Submit as Model Owner: Open your DRAFT model, click the status pill ('DRAFT · Review') in the top header bar, review the readiness summary (tables, PK/FKs, S2T rules, Naming Compliance %, and strict platform datatype validity), add notes, and click 'Submit for Peer Review' (DRAFT → IN_REVIEW).",
      "Step 2 — Why You Cannot Self-Approve: When signed in with a verified Email/Phone OTP account (or SSO), the backend strictly enforces your real logged-in session identity (`Signed in as: Your Name [VERIFIED]`). The model owner is always blocked from approving their own model (HTTP 403).",
      "Step 3 — Approve as a Peer Architect (Real Multi-User / Team Test): Have a colleague sign into LakeModel AI with their own Email/Phone OTP account—OR if testing alone, open an Incognito/Private browser window (or click Sign Out), register a second architect account (e.g., `peer@company.com`), open the same `IN_REVIEW` model, click 'IN_REVIEW · Review', and click 'Approve Model for Deploy & Publish' (or 'Request Changes').",
      "Step 4 — Solo Demo Alternative: To test peer approval from a single window without switching accounts, add `DEMO_PERSONA_SWITCHER=true` to `backend/.env` and restart the backend. The 'Acting As' dropdown will unlock so you can switch to another architect persona locally.",
      "Step 5 — Unlocked Deliverables: As soon as the peer approves, an immutable version snapshot is captured automatically and DDL Deploy, CI/CD Pack download, and the Business User Portal unlock immediately (and update live via SSE in the owner's browser!).",
    ],
    proTip:
      "Need to revise an APPROVED model later? Open the Review modal and click 'Create New Draft Revision' to bump v1.0.0 → v1.1.0 cleanly without breaking the approved baseline snapshot.",
  },
  {
    id: "platforms-ddl",
    title: "8. Multi-Platform Datatypes, Retarget/Clone, Complete Compare & Exports",
    badge: "Multi-Platform",
    icon: <ArrowRightLeft className="h-4 w-4 text-orange-400" />,
    summary:
      "Model strictly for Databricks, Snowflake, Google BigQuery, Apache Iceberg, or PostgreSQL—with write-time datatype validation, 1-click Erwin-style Retarget/Clone Platform, Complete Compare ALTER TABLE diffs, and modern stack exports.",
    steps: [
      "Strict Platform Datatypes: Every model has a target physical platform badge (e.g., `DATABRICKS`, `SNOWFLAKE`, `BIGQUERY`) next to the model name in the top bar. Invalid foreign datatypes (like `TIMESTAMP_NTZ` in BigQuery or `INT64` in Databricks) are blocked at write time, Co-Architect time, MCP time, and Peer Approval time—with exact native suggestions (`DATETIME`, `BIGINT`).",
      "Retarget / Clone Platform (Erwin-Style): Click the platform badge next to the open model name to audit native datatype health, preview exact column-by-column datatype conversions (`BIGINT → NUMBER(38,0)`, `VARIANT → JSONB`), and either Clone to a new platform-specific model (safe on APPROVED models) or Convert a DRAFT model in-place.",
      "Complete Compare & UC Drift: Click 'Compare & Diff' in the top bar to save immutable snapshots, visually diff versions with BREAKING change alerts, generate Databricks/Snowflake/BigQuery/Postgres ALTER TABLE migration SQL, rollback a DRAFT, or scan live Unity Catalog drift.",
      "DDL, Stack Exports & Docs: Click 'DDL & Deploy' for sqlglot-verified multi-platform SQL + DBML, ODCS v3 YAML, dbt `schema.yml`, Mermaid ERD, and Lakeflow DLT pipelines. Use 'Import Erwin XML', 'Excel S2T', 'Word Doc', and 'Business Portal' directly from the top bar.",
    ],
  },
  {
    id: "config-setup",
    title: "9. Configuration & Setup Guide (Smart Demo Mode, BYO-LLM & Platform Connections)",
    badge: "Setup Guide",
    icon: <Sliders className="h-4 w-4 text-sky-400" />,
    summary:
      "Understand what Smart Demo Mode does, when to connect a BYO-LLM key (and when you don't need one at all), and how all 5 supported data platforms connect for modeling, DDL, and deployment.",
    steps: [
      "What Is Smart Demo Mode? The default built-in deterministic rules & schema-inference engine. It requires NO API key and costs $0 in tokens—ideal for testing Bronze/Silver/Gold Medallion generation, Co-Architect surgical edits, and metadata enrichment immediately.",
      "When You DO Want a BYO-LLM Provider: Configure a key under Settings (⚙) → 'BYO-LLM AI Provider' when you want frontier-model reasoning inside the Web Studio UI (complex domain modeling narratives in AI Medallion Modeler, open-ended Co-Architect edits, or richer 1-click Auto-Document descriptions).",
      "When BYO-LLM Is NOT Needed: (1) Whenever you drive LakeModel AI from ChatGPT Desktop, Codex, Claude Code, VS Code Copilot, Cursor, or Antigravity via MCP—your external AI client uses its OWN LLM and calls LakeModel AI's deterministic tools at zero backend cost. (2) All deterministic core features—Bronze JSON/XML/CSV/SQL/Parquet parsing, Erwin XML import, strict datatype validation, Retarget/Clone, Complete Compare, multi-platform DDL, dbt/DBML/ODCS exports, Excel S2T, and Word Docs—never consume LLM tokens.",
      "BYO-LLM Provider Setup Fields: Open Settings (⚙) → 'BYO-LLM AI Provider', pick a provider, fill the fields below, click 'Test LLM Connection' to verify, then click 'Save Settings':\n• OpenRouter (easiest multi-model option): Pick a 1-click preset (e.g., `deepseek/deepseek-chat`, `google/gemini-2.5-flash`, `anthropic/claude-sonnet-4`), paste your OpenRouter API Key (Base URL auto-fills `https://openrouter.ai/api/v1`).\n• OpenAI: Set Model (`gpt-4.1` or `gpt-4o`) + OpenAI API Key.\n• Anthropic: Set Model (`claude-sonnet-4-20250514`) + Anthropic API Key.\n• Google Gemini: Set Model (`gemini-2.5-flash`) + Google AI Studio API Key.\n• Azure AI Foundry: Enter your Deployment Name, API Key, Foundry Base Endpoint URL (`https://<resource>.openai.azure.com`), and Azure API Version.\n• Databricks Foundation Models: Enter your serving model name (e.g., `databricks-meta-llama-3-3-70b-instruct`), Workspace URL, and PAT/OAuth token.\n• Custom OpenAI-Compatible (Ollama / vLLM / LiteLLM): Enter Model Name, Base URL (e.g., `http://localhost:11434/v1`), and optional API key.",
      "Platform Connections (All 5 Engines): Open Settings (⚙) → 'Platform Connections':\n• Databricks Unity Catalog: Leave in 'Dev Sandbox Simulator' for safe demos, or switch to 'Live Databricks Workspace' and enter Workspace URL + SQL Warehouse ID + scoped PAT/OAuth Token to unlock live Dev DDL execution, live Unity Catalog reverse-engineering, and live catalog drift detection.\n• Snowflake, Google BigQuery, Apache Iceberg & PostgreSQL: Require ZERO live credentials—strict native physical datatypes, 1-click Retarget/Clone, Complete Compare `ALTER TABLE` migrations, `sqlglot`-verified DDL, CI/CD Zip Packs, and `.sql` (`GET_DDL` / `pg_dump -s`) reverse-engineering work immediately out of the box.",
    ],
    proTip:
      "Fastest zero-cost power workflow: Keep Web Studio on Smart Demo Mode (no backend API key required) and connect ChatGPT Desktop, Claude Code, or Cursor to the MCP Server—your AI client supplies the intelligence while LakeModel AI enforces naming standards, strict platform types, and live ERD rendering.",
  },
  {
    id: "mcp-llm",
    title: "10. ChatGPT & IDE Integration (16-Tool MCP Server)",
    badge: "IDE & MCP",
    icon: <Cpu className="h-4 w-4 text-cyan-400" />,
    summary:
      "Connect ChatGPT Desktop, Codex, Claude Code, VS Code / GitHub Copilot, Cursor, or Antigravity to LakeModel AI's 16 governed MCP tools—speak naturally in plain English with zero backend LLM cost while watching the Studio ERD update live via SSE.",
    steps: [
      "Open Settings (⚙) → 'MCP Server (ChatGPT / Claude / IDEs)' after signing in to copy your authenticated configs: Claude Code, Antigravity, Cursor, and VS Code Copilot authenticate via `Authorization: Bearer <token>` on `/api/mcp`, while ChatGPT Desktop uses the private tokenized URL (`/api/mcp/c/<token>`). Use 'Rotate MCP Token' anytime to revoke an exposed token immediately.",
      "Conversational Modeling (Zero Jargon): Simply attach a JSON/XML/CSV/SQL file in ChatGPT or your IDE and say 'Build a new Snowflake (or Databricks) Bronze, Silver, and Gold model following our company naming standards.' Your AI client reads your active standards, designs the model using its own LLM, and updates LakeModel AI live over SSE.",
      "Multi-Platform Retargeting via MCP: Ask your AI client 'Clone this model to Snowflake and generate Snowflake DDL'—it invokes `retarget_model_platform` and `generate_ddl` automatically with full datatype validation.",
      "Server-Side Guardrails: MCP strictly enforces Corporate Naming Standards, Target Platform native datatypes (blocking invalid types with exact suggestions), and APPROVED model locks—and requires human peer architects in Studio to approve models or run live deployments.",
    ],
  },
];

const BETA_CHECKLIST = [
  {
    id: "t0",
    area: "Registration & Email/Phone OTP Login",
    task: "Register a new account with your email address or phone number, verify using the 6-digit OTP (Local Open-Source Preview or live SMTP/SMS), and confirm your name appears in the top-right user pill.",
  },
  {
    id: "t1",
    area: "Navigation, Crow's Foot & Impact Analysis",
    task: "Open the pre-seeded 'Enterprise Retail Event Hub Lakehouse' model, toggle Logical vs. Physical view, click any column row to trace Column-Level Impact Analysis across Bronze → Silver → Gold, and test Ctrl+K quick jump.",
  },
  {
    id: "t2",
    area: "AI Medallion Modeler (JSON / XML)",
    task: "Create a brand-new model using AI Medallion Modeler with a sample JSON/XML payload—and test typing 'DO NOT generate Gold or metric views' in the prompt.",
  },
  {
    id: "t2b",
    area: "Structured Sources & Progressive Promotion",
    task: "Create a Bronze-only model from 'SQL Table Script', 'Sample CSV', or 'Spreadsheet Spec' (confirm 'BRONZE' badge, zero Raw/Hydrate), then reopen AI Medallion Modeler → 'Promote Existing Model Layers' to generate Silver without touching Bronze.",
  },
  {
    id: "t3",
    area: "Co-Architect Surgical Editor",
    task: "Open Co-Architect on your DRAFT model and ask it in plain English to add a column, add a new Silver table, or remove a table—preview and apply.",
  },
  {
    id: "t4",
    area: "Strict Multi-Platform Datatypes & Retarget/Clone",
    task: "Click the platform pill (e.g., DATABRICKS) next to your open model name to preview datatype conversions and Clone to Snowflake or BigQuery—then try saving an invalid datatype (e.g., TIMESTAMP_NTZ in BigQuery) in the Inspector to verify strict 422 validation + suggestion.",
  },
  {
    id: "t5",
    area: "Complete Compare, Snapshots & Stack Exports",
    task: "Click 'Compare & Diff' to save a baseline snapshot, modify a table, inspect the ALTER TABLE migration SQL (Databricks & Snowflake), and check ODCS v3 / dbt / DBML / Lakeflow DLT under 'DDL & Deploy → Stack Exports'.",
  },
  {
    id: "t6",
    area: "Corporate Standards (2-Peer Quorum)",
    task: "Propose a glossary abbreviation or styling rule change in Standards & Modeling Rules, confirm self-approval is blocked, and approve using 2 distinct peer accounts (via Incognito tabs / colleagues, or DEMO_PERSONA_SWITCHER=true for solo demo).",
  },
  {
    id: "t7",
    area: "Model Peer Review Gate (Real 2-User Test)",
    task: "Confirm Deploy/CI-CD is locked on your DRAFT model → Submit for Peer Review → open an Incognito window (or ask a peer) to sign in as a different user → Approve to unlock Deploy & Business Portal and watch live SSE sync!",
  },
  {
    id: "t8",
    area: "Multi-Platform DDL, Dev Sandbox & Erwin XML",
    task: "Open 'DDL & Deploy' on an APPROVED model, compare Databricks vs. Snowflake DDL, run 'Deploy to Databricks Dev' (Sandbox Simulator), import the sample Erwin XML, and export Excel S2T (.xlsx) & Word Doc (.docx).",
  },
  {
    id: "t9",
    area: "ChatGPT / IDE MCP Automation",
    task: "Connect ChatGPT Desktop, Codex, Claude Code, or VS Code using Settings → MCP Server and ask conversationally (with a sample JSON/CSV) to build or edit a model while watching the ERD update live over SSE.",
  },
];

const CHECKLIST_STORAGE_KEY = "lakemodel_beta_checklist_v1";

interface UserGuideContentProps {
  initialTab?: "manual" | "checklist";
  isStandalonePage?: boolean;
  onClose?: () => void;
}

export function UserGuideContent({
  initialTab = "manual",
  isStandalonePage = false,
  onClose,
}: UserGuideContentProps) {
  const [tab, setTab] = useState<"manual" | "checklist">(initialTab);
  const [activeSection, setActiveSection] = useState<string>(GUIDE_SECTIONS[0].id);

  // Beta Checklist persisted locally in browser
  const [checkedIds, setCheckedIds] = useState<Record<string, boolean>>({});
  useEffect(() => {
    try {
      const saved = localStorage.getItem(CHECKLIST_STORAGE_KEY);
      if (saved) setCheckedIds(JSON.parse(saved));
    } catch {}
  }, []);

  const toggleCheck = (id: string) => {
    setCheckedIds((prev) => {
      const next = { ...prev, [id]: !prev[id] };
      try {
        localStorage.setItem(CHECKLIST_STORAGE_KEY, JSON.stringify(next));
      } catch {}
      return next;
    });
  };

  const completedCount = BETA_CHECKLIST.filter((c) => checkedIds[c.id]).length;

  return (
    <div className="flex flex-col h-full bg-[#0d1424] text-slate-100">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 px-6 py-4 bg-slate-900">
        <div className="flex items-center gap-2.5">
          <div className="rounded-lg bg-indigo-500/20 border border-indigo-400/40 p-2 text-indigo-300">
            <BookOpen className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-base font-bold text-white">
              LakeModel AI — Beta Tester User Manual
            </h2>
            <p className="text-xs text-slate-400">
              Step-by-step guide to every workflow plus a guided testing checklist.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {!isStandalonePage && (
            <Link
              href="/guide"
              target="_blank"
              className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-[11px] font-medium text-slate-300 hover:border-indigo-400 hover:text-white"
              title="Open shareable full-page manual"
            >
              <ExternalLink className="h-3 w-3 text-indigo-400" /> Full Page (`/guide`)
            </Link>
          )}
          {isStandalonePage && (
            <Link
              href="/"
              className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500"
            >
              Open Studio →
            </Link>
          )}
          {onClose && (
            <button
              onClick={onClose}
              className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>

      {/* Primary Tabs */}
      <div className="flex items-center gap-1 border-b border-slate-800 bg-slate-950/60 px-6 overflow-x-auto">
        <button
          onClick={() => setTab("manual")}
          className={`inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-semibold border-b-2 whitespace-nowrap transition ${
            tab === "manual"
              ? "border-indigo-400 text-indigo-200"
              : "border-transparent text-slate-400 hover:text-slate-200"
          }`}
        >
          <BookOpen className="h-3.5 w-3.5" /> User Manual ({GUIDE_SECTIONS.length} Guides)
        </button>
        <button
          onClick={() => setTab("checklist")}
          className={`inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-semibold border-b-2 whitespace-nowrap transition ${
            tab === "checklist"
              ? "border-emerald-400 text-emerald-200"
              : "border-transparent text-slate-400 hover:text-slate-200"
          }`}
        >
          <CheckSquare className="h-3.5 w-3.5" /> Beta Test Checklist ({completedCount}/{BETA_CHECKLIST.length})
        </button>
      </div>

      {/* Body */}
      <div className="flex-1 overflow-y-auto">
        {tab === "manual" && (
          <div className="grid grid-cols-1 lg:grid-cols-12 min-h-full">
            {/* Chapter Navigation */}
            <aside className="lg:col-span-4 border-b lg:border-b-0 lg:border-r border-slate-800 bg-slate-950/40 p-4 space-y-1.5">
              <div className="text-[10.5px] font-bold uppercase tracking-wider text-slate-500 px-2 pb-1">
                Chapters
              </div>
              {GUIDE_SECTIONS.map((s) => (
                <button
                  key={s.id}
                  onClick={() => setActiveSection(s.id)}
                  className={`w-full flex items-center justify-between gap-2 rounded-xl px-3 py-2.5 text-left text-xs transition border ${
                    activeSection === s.id
                      ? "border-indigo-500/50 bg-indigo-950/50 text-white font-semibold"
                      : "border-transparent text-slate-300 hover:bg-slate-900/70 hover:text-white"
                  }`}
                >
                  <span className="flex items-center gap-2 min-w-0">
                    {s.icon}
                    <span className="truncate">{s.title}</span>
                  </span>
                  <span className="shrink-0 rounded bg-slate-800 px-1.5 py-0.5 text-[9.5px] font-medium text-slate-300">
                    {s.badge}
                  </span>
                </button>
              ))}

              <div className="mt-4 rounded-xl border border-emerald-500/30 bg-emerald-950/20 p-3 text-[11px] text-emerald-200 space-y-1.5">
                <div className="font-semibold">Beta Testing Tip</div>
                <p className="text-emerald-200/80 leading-relaxed">
                  Use the <strong>Beta Test Checklist</strong> tab to explore each feature, and send any bugs, UX notes, or wishlist ideas directly by call or message!
                </p>
              </div>
            </aside>

            {/* Active Chapter Content */}
            <main className="lg:col-span-8 p-6 space-y-5">
              {(() => {
                const currentIdx = GUIDE_SECTIONS.findIndex((s) => s.id === activeSection);
                const sec = GUIDE_SECTIONS[currentIdx] || GUIDE_SECTIONS[0];
                const prev = GUIDE_SECTIONS[currentIdx - 1];
                const next = GUIDE_SECTIONS[currentIdx + 1];
                return (
                  <>
                    <div className="flex items-start justify-between gap-3">
                      <div className="space-y-1">
                        <span className="inline-flex items-center gap-1.5 rounded-full border border-indigo-400/30 bg-indigo-500/15 px-2.5 py-0.5 text-[10.5px] font-semibold text-indigo-200">
                          {sec.icon} {sec.badge}
                        </span>
                        <h3 className="text-lg font-bold text-white">{sec.title}</h3>
                      </div>
                    </div>

                    <p className="text-xs leading-relaxed text-slate-300 bg-slate-900/60 border border-slate-800 rounded-xl p-4">
                      {sec.summary}
                    </p>

                    <div className="space-y-2.5">
                      <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                        Step-by-Step Instructions
                      </div>
                      <ol className="space-y-2.5">
                        {sec.steps.map((step, i) => (
                          <li
                            key={i}
                            className="flex items-start gap-3 rounded-xl border border-slate-800/90 bg-slate-950/50 p-3.5 text-xs text-slate-200 leading-relaxed"
                          >
                            <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-indigo-600/30 border border-indigo-400/40 text-[10.5px] font-bold text-indigo-200 mt-0.5">
                              {i + 1}
                            </span>
                            <span className="whitespace-pre-line">{step}</span>
                          </li>
                        ))}
                      </ol>
                    </div>

                    {sec.proTip && (
                      <div className="rounded-xl border border-emerald-500/30 bg-emerald-950/25 p-3.5 text-xs text-emerald-200 leading-relaxed">
                        <strong className="text-emerald-300">Pro Tip: </strong>
                        {sec.proTip}
                      </div>
                    )}

                    <div className="flex items-center justify-between pt-3 border-t border-slate-800">
                      {prev ? (
                        <button
                          onClick={() => setActiveSection(prev.id)}
                          className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200 hover:border-indigo-400"
                        >
                          ← {prev.title}
                        </button>
                      ) : (
                        <span />
                      )}
                      {next ? (
                        <button
                          onClick={() => setActiveSection(next.id)}
                          className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500"
                        >
                          Next: {next.title} →
                        </button>
                      ) : (
                        <button
                          onClick={() => setTab("checklist")}
                          className="rounded-lg bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500"
                        >
                          Open Beta Test Checklist →
                        </button>
                      )}
                    </div>
                  </>
                );
              })()}
            </main>
          </div>
        )}

        {tab === "checklist" && (
          <div className="p-6 max-w-4xl mx-auto space-y-5">
            <div className="rounded-xl border border-emerald-500/30 bg-emerald-950/20 p-4 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-bold text-white">Guided Beta Testing Checklist</h3>
                  <p className="text-xs text-slate-300">
                    Check off each workflow as you test it (saved locally in your browser). Send any bugs, screenshots, or ideas directly via call or message!
                  </p>
                </div>
                <span className="shrink-0 rounded-full bg-emerald-500/20 border border-emerald-400/40 px-3 py-1 text-xs font-bold text-emerald-200">
                  {completedCount} / {BETA_CHECKLIST.length} Done
                </span>
              </div>
              <div className="h-2 w-full rounded-full bg-slate-900 overflow-hidden">
                <div
                  className="h-full bg-gradient-to-r from-emerald-500 to-sky-400 transition-all"
                  style={{ width: `${Math.round((completedCount / BETA_CHECKLIST.length) * 100)}%` }}
                />
              </div>
            </div>

            <div className="space-y-2">
              {BETA_CHECKLIST.map((item, idx) => {
                const done = Boolean(checkedIds[item.id]);
                return (
                  <label
                    key={item.id}
                    className={`flex items-start gap-3 rounded-xl border p-3.5 cursor-pointer transition ${
                      done
                        ? "border-emerald-500/40 bg-emerald-950/20 text-slate-300"
                        : "border-slate-800 bg-slate-900/60 hover:border-slate-700 text-slate-100"
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={done}
                      onChange={() => toggleCheck(item.id)}
                      className="mt-1 h-4 w-4 rounded border-slate-600 accent-emerald-500"
                    />
                    <div className="flex-1 text-xs space-y-0.5">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[10.5px] text-slate-400">#{idx + 1}</span>
                        <span className="font-semibold text-indigo-300">{item.area}</span>
                      </div>
                      <p className={done ? "line-through text-slate-400" : "text-slate-200 leading-relaxed"}>
                        {item.task}
                      </p>
                    </div>
                  </label>
                );
              })}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

interface UserGuideModalProps {
  initialTab?: "manual" | "checklist";
  onClose: () => void;
}

export function UserGuideModal({ initialTab = "manual", onClose }: UserGuideModalProps) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="w-full max-w-5xl h-[88vh] rounded-2xl border border-slate-700 bg-[#0d1424] shadow-2xl overflow-hidden flex flex-col">
        <UserGuideContent initialTab={initialTab} onClose={onClose} />
      </div>
    </div>
  );
}
