# LakeModel AI — Beta Tester User Manual

Welcome to **LakeModel AI**, an AI-native SaaS data modeling platform purpose-built for **Databricks Unity Catalog & Medallion Architecture** (Bronze Raw → Bronze Hydrate → Silver Relational → Gold Kimball Star Schema & UC Metric Views), designed as a modern, governance-first replacement for legacy desktop tools like Erwin Data Modeler.

> **Interactive Version:** You can also open this manual anytime inside the app via **User Guide** in the top header bar, or directly at `/guide` (e.g., `https://escalert.app/guide`), complete with a clickable **Beta Test Checklist**.

---

## 1. Getting Started (5-Minute Quick Tour)

1. **Sign In (if accessing via `https://escalert.app`):**
   * Enter your invited email address on the Cloudflare Access screen and enter the 6-digit one-time PIN sent to your inbox.
2. **Start on the Repository Home (Zero Auto-Open Safety):**
   * LakeModel AI intentionally opens to the **Model Repository Home** with **no model open** so you never accidentally edit someone else's data model.
   * From here you can:
     * Click **Open Model** on the pre-seeded **`Enterprise Retail Event Hub Lakehouse`** reference model (already `APPROVED`) to explore a finished end-to-end lakehouse model.
     * Click **AI Medallion Modeler** to generate a brand-new model from a JSON/XML/Parquet payload or business scenario.
     * Click **Import Erwin XML** to migrate a legacy Erwin model.
     * Click **New Blank Model** to build tables manually from scratch.
     * Click **Corporate Standards** to review or propose enterprise naming & modeling rules.
3. **Return to Repository Anytime:**
   * Click **Repository** (or the **LakeModel AI** logo) in the top-left header to close the active model and switch projects safely.

---

## 2. Exploring a Model in the Studio

Once a model is open, use the workspace tabs across the top of the canvas:

* **Visual ERD Canvas:**
  * Drag tables freely (positions auto-save) or click **Auto-Layout (ELK)** for clean Medallion column alignment.
  * Toggle **Business (Logical)** vs. **Databricks (Physical)** view to switch between business-friendly names and Unity Catalog physical table/column names.
  * Filter by layer: **ALL**, **Bronze Raw**, **Bronze Hydrate**, **Silver**, or **Gold**.
  * Click any table card to open the right-hand **Table Inspector**, where you can edit columns, data types, PK/FK/PII/NOT NULL flags, Liquid Clustering keys, SCD Type, descriptions, or click **AI Enrich Docs & PII**.
  * Use **`+ Add Table`** and **`PK/FK Links`** in the canvas toolbar for manual precision edits.
* **S2T ETL Matrix:**
  * Full column-level Source-to-Target transformation lineage across `RAW → HYDRATE`, `BRONZE → SILVER`, and `SILVER → GOLD`, complete with SQL transformation rules and DQ checks.
* **UC Metric Views:**
  * Inspect Databricks Unity Catalog Metric Views (dimensions, measures, joins, filters) ready for AI/BI Genie and BI tools.
* **Standards & Governance:**
  * Review live Naming Compliance % for every table in your model, run **Auto-Standardize**, or inspect/propose corporate standards.

---

## 3. Generating Models with AI Medallion Modeler

Click **AI Medallion Modeler** (purple button in the top bar):

1. **Choose Target Model Safely:**
   * If a model is already open, LakeModel AI explicitly asks whether to:
     * **Create Brand-New Model** *(safe default—never touches the currently open model)*
     * **Append to Open Model**
     * **Replace Open Model**
2. **Semi-Structured Streams (JSON / XML → Bronze Raw + Bronze Hydrate):**
   * Select **Event Hub / File JSON** or **Event Hub / File XML**, paste a sample message (or click **Event Hub JSON** / **Shipment XML** under *Quick Samples*), and describe your scenario.
   * LakeModel AI creates `BRONZE_RAW` (VARIANT envelope with clean underscore-free metadata columns: `raw_payload`, `ingest_ts`, `record_hash`) and `BRONZE_HYDRATE` (parsed typed columns preserving exact source names), plus optional Silver, Gold, S2T mappings, and UC Metric Views.
3. **Structured Sources → Direct Bronze (SQL Scripts, CSV, Excel Specs & Parquet):**
   * Structured tabular sources **do not need a Raw VARIANT table or Hydrate staging**. When you select any structured format, LakeModel AI automatically hides **Bronze Raw** and creates clean **`BRONZE`** tables directly:
     * **SQL Table Script (`.sql` upload or paste DDL):** Supports single- or multi-table `CREATE TABLE` scripts from **SQL Server (T-SQL), Oracle, PostgreSQL, MySQL, Snowflake, and Databricks**. Automatically preserves source table/column names, `NOT NULL`, `PRIMARY KEY` & `FOREIGN KEY` constraints, and comments while converting source data types to Databricks Delta Lake types (`NVARCHAR → STRING`, `DATETIME2 → TIMESTAMP`, `BIT → BOOLEAN`, `MONEY → DECIMAL(19,4)`, etc.).
     * **Sample CSV File (`.csv` upload or paste CSV):** Upload or paste a CSV with a header row + sample data rows. Auto-detects delimiter (`,`, tab, `|`, `;`) and infers unified Databricks Delta types (`INT`, `BIGINT`, `DECIMAL(18,2)`, `DOUBLE`, `DATE`, `TIMESTAMP`, `BOOLEAN`, `STRING`) and nullability across rows.
     * **Source Specification Spreadsheet (`.xlsx` or `.csv` data dictionary):** Upload an Excel workbook (`.xlsx`) or paste a CSV spec. Supports **multiple tables in one sheet** (via a `Table Name` column) or **multiple Excel tabs** (using each tab name as the table name). Flexible column headers recognized automatically:
       | Column Header (Flexible Aliases) | Purpose | Example |
       | :--- | :--- | :--- |
       | `Table Name` / `Table` / `Entity` / `File Name` | Groups rows into Bronze tables (optional if using separate Excel tabs) | `PolicyClaim` |
       | `Column Name` / `Field Name` / `Attribute` *(Required)* | Exact source column name | `ClaimAmount` |
       | `Data Type` / `Source Type` / `Type` | Source type auto-mapped to Databricks Delta | `DECIMAL`, `NVARCHAR`, `DATE` |
       | `Length` / `Precision` & `Scale` *(Optional)* | Combined with numeric/decimal types | `18`, `2` → `DECIMAL(18,2)` |
       | `Nullable` / `Required` / `Mandatory` *(Optional)* | `Yes`/`No` or `True`/`False` | `No` → `NOT NULL` |
       | `PK` / `Primary Key` & `FK` *(Optional)* | Marks Primary Key / Foreign Key columns | `Yes` |
       | `PII` / `Sensitive` *(Optional)* | Flags PII columns (also auto-detected for email/phone/SSN/etc.) | `Yes` |
       | `Description` / `Definition` / `Comments` *(Optional)* | Preserved as Unity Catalog column `COMMENT` | `Total claimed USD` |
     * **Parquet File (`.parquet` upload):** Reads the Arrow schema directly into a **`BRONZE`** table with Databricks Delta types.
   * **Quick Samples:** Click **SQL Table Script**, **Sample CSV**, or **Spreadsheet Spec** in the *Quick Samples* bar to try each Direct-to-Bronze workflow in one click.
4. **Control Which Layers Get Generated:**
   * Toggle checkboxes for **Bronze (Direct — Source Names)** *(or **Bronze Raw** + **Bronze Hydrate** for JSON/XML)*, **Silver Relational (Standards)**, **Gold Kimball Star Schema**, and **UC Metric Views**.
   * **Prompt Exclusions Work Automatically:** Typing phrases like *"DO NOT generate Gold or metric views"* automatically unchecks Gold & Metric Views and enforces the exclusion on the backend.
5. Click **Generate Medallion Model** → click **View on Canvas →** to inspect your new tables and S2T mappings.

### 3B. Progressive Layer Promotion (Build Bronze First → Add Silver or Gold Later!)

You do **not** have to generate every layer upfront or redo your Bronze layer when requirements evolve:

1. Open your existing `DRAFT` model (for example, one with **Bronze** tables you already built from a SQL script, CSV, Excel Spec, or JSON/XML).
2. Click **AI Medallion Modeler** in the top bar → switch to the **`Promote Existing Model Layers`** tab at the top of the modal.
3. Pick your promotion direction:
   * **Promote Bronze → Silver (or Silver + Gold):** Reads your existing `BRONZE` / `BRONZE_HYDRATE` tables on the canvas, generates standardized **Silver** tables (obeying corporate Naming Standards & Global Casing), PK/FK links, and **Bronze → Silver S2T column mappings**—leaving your existing Bronze tables 100% untouched.
   * **Promote Silver → Gold Kimball & Metric Views:** Reads your existing `SILVER` tables and builds Kimball Dimensions, Facts, **Silver → Gold S2T mappings**, and Unity Catalog Metric Views—leaving both Bronze and Silver untouched.
4. Use the table checkboxes to promote **all** tables or pick **specific tables**, add optional modeling instructions, and click **Promote**. *(Note: `APPROVED` models must first be reopened via **`APPROVED · Review → Create New Draft Revision`**.)*

---

## 4. Surgical Editing with AI Co-Architect

After generating or opening any **`DRAFT`** (or `IN_REVIEW`) model, click the **AI Co-Architect** button in the bottom-right corner:

* **Edit Model (Surgical) Mode (Default):**
  * Give plain-English feedback just like talking to a senior data modeler:
    * *"Add column `settlement_ts` (TIMESTAMP NOT NULL) to `pymt_event_notification`."*
    * *"Add a new Silver table `pymt_audit` and link it to `pymt_event_notification`."*
    * *"Remove column `legacy_flag` from `cust`."*
    * *"Remove all Gold tables."*
    * *"Mark `zip` as PII and change `fee_amt` to `DECIMAL(18,4)`."*
  * Co-Architect returns a **Preview Checklist** of every proposed atomic change (already validated against your corporate Naming Standards & Global Casing rules).
  * Click **Apply Changes** to update the live ERD canvas immediately (or turn on **Auto-Apply** if you want edits applied directly).
* **Ask Mode:**
  * Switch to **Ask** for read-only architectural Q&A (SCD Type 2 advice, Liquid Clustering choices, partitioning, Genie metric views).
* **Governance Protection:**
  * You cannot surgically mutate an **`APPROVED`** model directly—click **`APPROVED · Review → Create New Draft Revision`** first.

---

## 5. Corporate Standards & 2-Architect Quorum Governance

Open the **Standards & Governance** tab (works even with no model open):

* **Dual-Zone Naming Philosophy:**
  * **Bronze Raw & Bronze Hydrate** stay **source-faithful** (preserving exact source field names—only applying your Global Casing / Separator styling, with zero leading underscores).
  * **Silver & Gold** strictly enforce your corporate **Glossary Abbreviations**, **Class-Word Suffixes**, **Table Prefixes (`dim_`, `fact_`)**, and **3-Level Unity Catalog templates** (`{env}_silver`, `{env}_gold`).
* **2+ Architect Quorum for Standards Changes:**
  * Edit Global Styling (`lowercase` / `UPPERCASE`, Bronze vs. Silver/Gold word separators), Glossary terms, or Custom AI Guardrails and click **Submit Change Request for Review**.
  * Open **Pending Change Requests** to test the governance policy:
    * Proposers **cannot self-approve** (blocked).
    * Switch the **Acting Architect** persona to 2 distinct peer architects and approve → on the 2nd approval, the new corporate standards version activates automatically!

---

## 6. Model Peer Review & Approval Gate (1 Peer Architect)

Every new model starts as **`DRAFT`** and unpublished:

1. Click the status pill (**`DRAFT · Review`**) in the top header bar.
2. Check the pre-flight readiness summary (tables, PK/FKs, S2T mappings, Naming Compliance %) and click **Submit for Peer Review** (`DRAFT → IN_REVIEW`).
3. **Test Separation of Duties:**
   * As the owner, approving your own model is blocked (`403`).
   * Switch **Acting Architect** to a peer architect (e.g., *Marcus Vance*) and click **Approve Model for Deploy & Publish** (or **Request Changes** to return it to `DRAFT` with comments).
4. **What Unlocks Upon `APPROVED`:**
   * **Databricks Dev Deploy** & **CI/CD Export Pack** unlock.
   * **Published Business User Portal** (`/portal/<slug>`) unlocks for business stakeholders.
   * The model becomes locked against accidental edits until someone clicks **Create New Draft Revision** (bumps version e.g. `v1.0.0 → v1.1.0`).

---

## 7. Erwin XML Migration, Databricks Table Scripts & Exports

* **Import Erwin XML:** Click **Import Erwin XML** in the header → upload an `.xml` file or click **Load Sample Erwin XML** to see automatic Oracle/SQL Server → Databricks Delta Lake type conversion, PK/FK import, and subject areas.
* **Generate Table Scripts (`Databricks Dev`):**
  * Click **Databricks Dev** in the top bar.
  * Select **Preview Env** (`dev`, `qa`, `preprod`, `prod`) to inspect `sqlglot`-validated Unity Catalog SQL DDL (`CREATE CATALOG/SCHEMA`, `CREATE TABLE ... USING DELTA`, `CLUSTER BY`, `PK/FK NOT ENFORCED RELY`, comments, tags, and Metric Views).
  * Once `APPROVED`, click **Download CI/CD Pack (DAB + SQL)** for a deployment `.zip` (with `databricks.yml` + environment `.sql` scripts) or click **Deploy to Databricks Dev** (safe built-in **Dev Sandbox Simulator** or your Live SQL Warehouse).
  * Switch to **Reverse Engineer Unity Catalog** to pull existing tables onto the canvas.
* **1-Click Enterprise Exports (Top Bar):**
  * **Excel S2T:** Downloads a multi-sheet `.xlsx` Source-to-Target ETL specification.
  * **Word Doc:** Downloads a `.docx` Architecture Document with embedded Medallion & ER diagrams.
  * **Business Portal:** Opens a clean, read-only portal (`/portal/<slug>`) for non-technical business users.

---

## 8. IDE Integration (MCP Server) & BYO-LLM Settings

Click **Settings (⚙)** in the top-right header:

* **BYO-LLM Provider:** Switch between built-in **Smart Demo Mode** (zero API key required) or connect **OpenRouter, OpenAI, Anthropic, Google Gemini, Azure AI Foundry, or Databricks Foundation Models**, with a **Test LLM Connection** button.
* **MCP Server (`/api/mcp`):** Copy ready-to-paste configs for **Claude Code, Antigravity, VS Code / GitHub Copilot, Cursor, and ChatGPT/Codex** exposing **13 governance-enforced tools** (`create_model`, `design_medallion_from_scenario`, `promote_model_layers`, `plan_model_edits`, `apply_model_edits`, `lint_naming_standards`, `auto_standardize_model`, `generate_databricks_ddl`, `submit_model_for_review`, etc.).
  * **IDE-First Zero-Backend-LLM Cost Policy:** Connected IDEs (Codex, Claude Code, Copilot, Cursor, Antigravity) use **their own built-in LLM** by default (`use_backend_llm=false`) to design tables, columns, relationships, S2T mappings, and UC Metric Views via `apply_model_edits`—so you don't burn OpenRouter/BYO-LLM credits from IDE sessions while LakeModel AI still deterministically enforces your corporate Naming Standards and keeps `APPROVED` models immutable.

---

## 9. Sharing Your Beta Feedback

Please test as many workflows as you can using the **Beta Test Checklist** inside **User Guide** (or `/guide`), and send your notes, bug findings, screenshots, or improvement ideas **directly via call or message**!

Things that are especially helpful to note:
* Any screen or button that felt confusing or unintuitive on first try.
* Quality of AI-generated Silver/Gold tables, column names, and Co-Architect surgical edits.
* Bugs, broken flows, or layout issues on desktop, tablet, or phone.
* Features from Erwin Data Modeler or Databricks you wish LakeModel AI had next.
