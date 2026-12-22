# LakeModel AI — Open-Source Multi-Platform Agentic Data Modeler

[![License: MIT](https://img.shields.io/badge/License-MIT-indigo.svg)](./LICENSE)

An open-source, AI-native, multi-user enterprise data modeling studio — built as a modern replacement for Erwin Data Modeler & Model Mart for **Databricks Unity Catalog, Snowflake, Google BigQuery, Apache Iceberg, and PostgreSQL**, with a built-in **16-tool governed MCP Server** for ChatGPT Desktop, Codex, Claude Code, VS Code Copilot, Cursor, and Antigravity.

## Highlights

- **Strict Multi-Platform Physical Modeling:** Model natively for **Databricks Delta Lake**, **Snowflake**, **Google BigQuery**, **Apache Iceberg**, or **PostgreSQL**. Invalid foreign datatypes (e.g., `TIMESTAMP_NTZ` in BigQuery or `INT64` in Databricks) are blocked at edit time, Co-Architect time, MCP time, and Peer Approval time with exact native suggestions — plus 1-click Erwin-style **Retarget / Clone Platform**.
- **AI Medallion Architect (JSON, XML, SQL, CSV, Excel Spec, Parquet):** Generate **Bronze Raw (VARIANT)**, **Bronze Hydrate** (or Direct Bronze for structured sources), **Silver Relational** (corporate standards + PK/FKs), **Gold Kimball Star Schema (SCD2 Dims + Facts)**, **S2T Mappings**, and **Unity Catalog Metric Views** — plus **Progressive Layer Promotion** (Bronze → Silver → Gold).
- **AI Co-Architect Surgical Editor:** Modify live models conversationally with a preview checklist checked against corporate Naming Standards and target-platform datatypes.
- **Erwin-Grade Visual Modeling & Complete Compare:** Interactive React Flow ERD with **Crow's Foot (IE)** notation, ELK auto-layout, Logical/Physical toggle, Subject Area filtering, `Ctrl+K` quick jump, **Column-Level Impact Analysis**, **Version Snapshots & Rollback**, **Complete Compare `ALTER TABLE` Migrations**, **Live Unity Catalog Drift**, and **Erwin XML Import**.
- **Enterprise Governance & Live Multi-User Collaboration:**
  - **Passwordless Email & Phone OTP Registration / Sign-In** (zero-setup local preview mode + pluggable SMTP email & Twilio/webhook SMS, plus Cloudflare Access / Databricks OBO SSO).
  - **Real-Time SSE Canvas Sync**, Live Presence, Optimistic Concurrency (`409`), and **Erwin Model Mart Checkout Locks (`423`)**.
  - **1-Peer Model Approval Gate** & **2-Architect Standards Quorum** with server-side anti-spoofing separation of duties.
- **16-Tool Governed MCP Server (IDE-First, Zero Server LLM Cost):** Connect ChatGPT Desktop, Codex, Claude Code, VS Code, Cursor, or Antigravity via Streamable HTTP (`/api/mcp` and private token route `/api/mcp/c/<token>`).
- **Modern Data Stack Exports:** Multi-platform DDL (`sqlglot`-verified), **DBML**, **ODCS v3 Data Contracts (YAML)**, **dbt `schema.yml`**, **Mermaid ERD**, **Lakeflow DLT Pipelines**, **Excel S2T (`.xlsx`)**, **Word Architecture Doc (`.docx`)**, CI/CD DAB ZIP packs, and **Business User Portal**.

---

## Quickstart (Local Development)

### 1. Start the Backend (FastAPI + SQLite by default)
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1  |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### 2. Start the Frontend (Next.js 15 + React Flow)
```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:3000** — register with any email address or phone number using the zero-setup Local Open-Source OTP Preview and start modeling immediately.

### 3. Production Deployment (Vercel Frontend + AWS EC2 Backend)
See **[deploy/DEPLOYMENT.md](./deploy/DEPLOYMENT.md)** for step-by-step instructions, `systemd`, `Caddyfile`, `vercel.json`, and `aws_ec2_setup.sh`.

### 4. Docker Compose (PostgreSQL + Backend + Frontend)
```bash
docker compose up --build
```

## License
Released under the [MIT License](./LICENSE).
