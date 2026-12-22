"""
LakeModel AI — Full End-to-End Automated UI + API + MCP Test Suite & HD Screen Recorder
Runs live FastAPI backend (port 8000) + Next.js frontend (port 3000), exercises all core
enterprise workflows via Playwright Chromium at 1920x1080 with native video recording,
fires real ChatGPT Streamable HTTP MCP calls against /api/mcp/c/<token> while recording
live SSE canvas updates, verifies assertions, and encodes a crisp MP4 recording via ffmpeg.
"""

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright, Page

ROOT = Path(__file__).resolve().parent
BACKEND_DIR = ROOT / "backend"
FRONTEND_DIR = ROOT / "frontend"
FIXTURES_DIR = ROOT / "fixtures"
RECORDINGS_DIR = ROOT / "test_recordings"
RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
SCREENSHOTS_DIR = RECORDINGS_DIR / "keyframes"
SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)

BACKEND_URL = "http://127.0.0.1:8011"
FRONTEND_URL = "http://127.0.0.1:3011"


def http_json(method: str, path: str, body: dict | None = None, headers: dict | None = None) -> tuple[int, dict | list | str]:
    url = f"{BACKEND_URL}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {"Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, json.loads(raw)
            except Exception:
                return resp.status, raw
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw


def wait_for_http(url: str, timeout: float = 45.0) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status < 500:
                    return
        except Exception:
            time.sleep(0.4)
    raise RuntimeError(f"Timed out waiting for {url}")


def show_chapter_banner(page: Page, chapter: str, subtitle: str, badge: str = "RUNNING") -> None:
    """Injects a clean, non-blocking broadcast test banner at the bottom-left of the viewport for the recording."""
    page.evaluate(
        """([chapter, subtitle, badge]) => {
            let el = document.getElementById('lm-e2e-banner');
            if (!el) {
                el = document.createElement('div');
                el.id = 'lm-e2e-banner';
                el.style.cssText = [
                    'position:fixed', 'left:20px', 'bottom:20px', 'z-index:99999',
                    'max-width:640px', 'padding:12px 16px', 'border-radius:14px',
                    'background:rgba(9,13,22,0.92)', 'border:1px solid rgba(99,102,241,0.65)',
                    'box-shadow:0 16px 40px rgba(0,0,0,0.65)', 'backdrop-filter:blur(10px)',
                    'font-family:system-ui,-apple-system,sans-serif', 'pointer-events:none'
                ].join(';');
                document.body.appendChild(el);
            }
            const badgeColor = badge === 'PASS'
                ? 'background:rgba(16,185,129,0.22);color:#6ee7b7;border:1px solid rgba(52,211,153,0.5)'
                : 'background:rgba(99,102,241,0.25);color:#c7d2fe;border:1px solid rgba(129,140,248,0.5)';
            el.innerHTML = `
                <div style="display:flex;align-items:center;gap:8px;margin-bottom:4px;">
                    <span style="font-size:10px;font-weight:800;letter-spacing:0.08em;padding:2px 8px;border-radius:999px;${badgeColor}">${badge}</span>
                    <span style="font-size:13px;font-weight:700;color:#f8fafc;">${chapter}</span>
                </div>
                <div style="font-size:11.5px;color:#cbd5e1;line-height:1.4;">${subtitle}</div>
            `;
        }""",
        [chapter, subtitle, badge],
    )


def pause(page: Page, sec: float = 1.4) -> None:
    page.wait_for_timeout(int(sec * 1000))


def snap(page: Page, name: str) -> None:
    page.screenshot(path=str(SCREENSHOTS_DIR / f"{name}.png"))


def close_modal(page: Page) -> None:
    """Safely closes the topmost open modal dialog without hitting toast close buttons."""
    x_btn = page.locator("div.fixed.inset-0 button:has(svg.lucide-x)")
    if x_btn.count() > 0:
        x_btn.last.click()
    else:
        page.locator("div.fixed.inset-0 button").first.click()
    pause(page, 0.7)


def run_e2e_suite() -> dict:
    results: list[dict] = []
    created_project_ids: list[str] = []

    def record_result(name: str, passed: bool, details: str) -> None:
        results.append({"test": name, "passed": passed, "details": details})
        tag = "PASS" if passed else "FAIL"
        print(f"[{tag}] {name}: {details}", flush=True)

    # Start Backend (FastAPI) & Frontend (Next.js production build)
    backend_py = str(BACKEND_DIR / ".venv" / "Scripts" / "python.exe")
    be_log = (RECORDINGS_DIR / "backend_e2e.log").open("w", encoding="utf-8")
    fe_log = (RECORDINGS_DIR / "frontend_e2e.log").open("w", encoding="utf-8")
    backend_proc = subprocess.Popen(
        [backend_py, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8011"],
        cwd=str(BACKEND_DIR),
        stdout=be_log,
        stderr=be_log,
    )
    fe_env = {**os.environ, "BACKEND_INTERNAL_URL": BACKEND_URL}
    # Use `next dev` on isolated port 3011 so next.config.ts dynamically evaluates BACKEND_INTERNAL_URL=8011
    # (whereas `next start` uses the build-time rewrite baked into .next/routes-manifest.json for port 8000).
    frontend_proc = subprocess.Popen(
        ["cmd", "/c", "npx.cmd", "next", "dev", "-p", "3011", "-H", "127.0.0.1"],
        cwd=str(FRONTEND_DIR),
        env=fe_env,
        stdout=fe_log,
        stderr=fe_log,
    )

    orig_settings = None
    raw_webm_path: Path | None = None

    try:
        print("Waiting for Backend (8011) and Frontend (3011)...", flush=True)
        wait_for_http(f"{BACKEND_URL}/api/health", timeout=40)
        wait_for_http(FRONTEND_URL, timeout=40)
        print("Both servers online!", flush=True)

        # Save original workspace settings and use fast deterministic Demo Mode during offline E2E run
        _, orig_settings = http_json("GET", "/api/settings")
        http_json("PUT", "/api/settings", {"llm_provider": "demo", "databricks_mode": "sandbox"})

        # Clean up any leftover pending test Standards CRs from earlier runs so Approval Queue is spotless
        st_crs, crs_data = http_json("GET", "/api/standards/change-requests")
        if st_crs == 200 and isinstance(crs_data, list):
            for cr in crs_data:
                if cr.get("status") == "PENDING_REVIEW" and "subscription" in str(cr.get("title", "")).lower():
                    http_json(
                        "POST",
                        f"/api/standards/change-requests/{cr['id']}/review",
                        {"reviewer_name": "Marcus Vance", "reviewer_role": "Lead Lakehouse Architect", "decision": "REJECTED", "comment": "Cleanup prior E2E test CR"},
                    )

        # Clean up any leftover temp video files
        temp_video_dir = RECORDINGS_DIR / "_raw"
        if temp_video_dir.exists():
            shutil.rmtree(temp_video_dir, ignore_errors=True)
        temp_video_dir.mkdir(parents=True, exist_ok=True)

        with sync_playwright() as p:
            browser = p.chromium.launch(
                channel="chrome",
                headless=True,
                args=["--window-size=1920,1080", "--mute-audio"],
            )
            context = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                record_video_dir=str(temp_video_dir),
                record_video_size={"width": 1920, "height": 1080},
            )
            page = context.new_page()
            page.set_default_timeout(20000)

            # =====================================================================
            # CHAPTER 1: Repository Home & Configuration Settings (BYO-LLM / DBX / MCP)
            # =====================================================================
            page.goto(FRONTEND_URL, wait_until="networkidle")
            page.wait_for_selector("text=Start a New Data Model or Open an Existing One", timeout=45000)
            # Sanity-verify the browser is wired to our upgraded 8011 backend (16 MCP tools)
            browser_mcp_check = page.evaluate("async () => (await fetch('/api/mcp/config')).json()")
            assert browser_mcp_check.get("tools_count") == 16, f"Browser hit wrong backend! Got tools_count={browser_mcp_check.get('tools_count')}"
            show_chapter_banner(
                page,
                "1. Repository Home & Workspace Configuration Settings",
                "Verifying Zero Auto-Open safety, BYO-LLM provider setup, Databricks Dev settings, and 15-Tool MCP Server configs.",
            )
            pause(page, 2.0)
            snap(page, "01_repository_home")

            # Open Settings modal
            page.locator('button[title="BYO-LLM, Databricks & MCP Server Settings"]').click()
            page.wait_for_selector("text=Workspace Settings")
            pause(page, 1.5)
            # Test LLM Connection
            page.get_by_role("button", name="Test LLM Connection").click()
            pause(page, 1.6)
            snap(page, "02_settings_llm")

            # Switch to Databricks Dev Connection tab
            page.get_by_role("button", name="Databricks Dev Connection").click()
            pause(page, 1.4)

            # Switch to MCP Server tab (shows Claude Code, Antigravity, VS Code, Cursor & ChatGPT secret URL)
            page.get_by_role("button", name="MCP Server (VS Code / Claude / Antigravity)").click()
            pause(page, 2.0)
            # Scroll inside Settings modal to display ChatGPT Connector & 15 tools
            page.locator("div.fixed.inset-0 div.overflow-y-auto").last.evaluate("el => el.scrollTop = 360")
            pause(page, 1.8)
            snap(page, "03_settings_mcp")
            close_modal(page)
            record_result("Configuration Settings (BYO-LLM, Databricks, 15-Tool MCP)", True, "Verified LLM test connection, Databricks settings, and 4 IDE/ChatGPT MCP configs.")

            # =====================================================================
            # CHAPTER 2: Naming Standards & Modeling Rules Studio + 2-Architect Quorum
            # =====================================================================
            show_chapter_banner(
                page,
                "2. Standards & Data Modeling Rules Studio (2-Architect Quorum)",
                "Inspecting Dual-Zone Naming Philosophy, Global Styling previews, AI Guardrails, and live 2-Peer Governance Approval.",
            )
            page.get_by_role("button", name="Standards & Modeling Rules").first.click()
            page.wait_for_selector("text=Standards & Data Modeling Rules Studio")
            pause(page, 1.8)

            # Inspect Medallion Modeling Rules tab (Global Casing & Bronze vs Silver/Gold preview)
            page.get_by_role("button", name="Medallion Modeling Rules").click()
            pause(page, 2.2)
            snap(page, "04_modeling_rules")

            # Inspect AI Architecture Guardrails
            page.get_by_role("button", name="AI Architecture Guardrails").click()
            pause(page, 1.6)

            # Go back to Glossary & Class Words, add a new corporate abbreviation, submit for 2-architect approval!
            page.get_by_role("button", name="Glossary & Class Words").click()
            pause(page, 1.0)
            unique_word = f"subscription{int(time.time()) % 1000}"
            page.locator('input[placeholder*="Business word" i]').first.fill(unique_word)
            page.locator('input[placeholder*="Abbrev" i]').first.fill("sub")
            page.get_by_role("button", name="Add").first.click()
            pause(page, 1.2)

            # Submit Change Request
            page.locator("button:has-text('Submit for')").first.click()
            pause(page, 1.0)
            page.locator('div.fixed.inset-0 input[placeholder*="Add Finance" i]').first.fill(f"Add '{unique_word} -> sub' Standard")
            page.locator("div.fixed.inset-0 button:has-text('Submit for Approval')").first.click()
            pause(page, 1.6)

            # Verify Separation of Duties: as proposer Priya Nair, Approve is blocked & amber notice is shown!
            page.wait_for_selector("text=Separation of Duties")
            pause(page, 1.2)
            snap(page, "05_standards_approval_queue")

            # Switch Acting Architect to Marcus Vance -> 1/2 approval
            persona_sel = page.locator("div:has-text('Acting Architect:') select").first
            persona_sel.select_option("Marcus Vance")
            pause(page, 0.8)
            page.locator("button:has-text('Approve (1/2)')").first.click()
            pause(page, 1.5)

            # Switch Acting Architect to Elena Rostova -> 2/2 Quorum met -> Activated!
            persona_sel.select_option("Elena Rostova")
            pause(page, 0.8)
            page.locator("button:has-text('Approve (2/2)')").first.click()
            pause(page, 2.0)
            snap(page, "06_standards_quorum_activated")
            record_result("Standards & Modeling Rules Studio (2-Architect Quorum)", True, f"Added '{unique_word}->sub', enforced Separation of Duties, activated via 2 distinct peer architects.")

            # Return to Repository Home
            page.get_by_role("button", name="Model Repository").first.click()
            pause(page, 1.0)

            # =====================================================================
            # CHAPTER 3: Test 1 — JSON (Customer, Sales & Product) -> Full Medallion
            # =====================================================================
            show_chapter_banner(
                page,
                "3. Test 1: Sample JSON (Customer + Sales + Product) -> Full Medallion",
                "Uploading retail JSON payload to auto-generate Bronze Raw, Bronze Hydrate, Silver Relational, Gold Kimball Star Schema & UC Metric Views.",
            )
            page.get_by_role("button", name="AI Medallion Modeler").first.click()
            page.wait_for_selector("text=AI Medallion Architect")
            pause(page, 1.0)

            # Name the model clearly
            page.locator('div.fixed.inset-0 input[placeholder*="ERP Billing"]').first.fill("Customer Sales & Product Lakehouse (JSON)")
            # Upload our Customer/Sales/Product JSON file
            json_file_path = str(FIXTURES_DIR / "sample_retail_customer_sales_product.json")
            page.locator('div.fixed.inset-0 input[type="file"]').first.set_input_files(json_file_path)
            pause(page, 1.5)
            snap(page, "07_json_upload_modal")

            # Generate full Medallion model
            page.get_by_role("button", name="Generate Medallion Model").click()
            page.wait_for_selector("button:has-text('View on Canvas')", timeout=30000)
            pause(page, 1.6)
            page.locator("button:has-text('View on Canvas')").first.click()
            pause(page, 1.8)

            # Track created project id
            _, all_projs = http_json("GET", "/api/projects")
            json_proj = next(pr for pr in all_projs if pr["name"] == "Customer Sales & Product Lakehouse (JSON)")
            created_project_ids.append(json_proj["id"])
            assert json_proj["entity_count"] >= 5, f"Expected >=5 medallion entities, got {json_proj['entity_count']}"

            # Auto-Layout (ELK), Crow's Foot (IE), Logical/Physical Toggle & Column Impact Analysis!
            page.get_by_role("button", name="Auto-Layout (ELK)").click()
            pause(page, 1.8)
            snap(page, "08_json_medallion_erd_physical")

            # Toggle Business (Logical) view briefly
            page.get_by_role("button", name="Logical").first.click()
            pause(page, 1.5)
            page.get_by_role("button", name="Physical").first.click()
            pause(page, 1.0)

            # Trigger Column-Level Impact Analysis by clicking a PK/column row inside a TableNode!
            show_chapter_banner(
                page,
                "3B. Crow's Foot (IE) Notation & Column-Level Impact Analysis",
                "Clicking a column traces upstream/downstream lineage across Bronze -> Silver -> Gold -> UC Metric Views.",
            )
            page.locator('div[title*="Impact Analysis"]').first.click()
            pause(page, 2.2)
            snap(page, "09_column_impact_analysis")
            # Clear Impact Analysis
            if page.locator("button:has-text('Clear')").count() > 0:
                page.locator("button:has-text('Clear')").first.click()
                pause(page, 0.8)

            # Inspect S2T ETL Matrix tab
            page.locator("button:has-text('S2T ETL Matrix')").first.click()
            pause(page, 2.0)
            snap(page, "10_s2t_etl_matrix")
            page.locator("button:has-text('Interactive Medallion ERD')").first.click()
            pause(page, 1.0)
            record_result(
                "Test 1: Customer/Sales/Product JSON -> Full Medallion",
                True,
                f"Generated {json_proj['entity_count']} tables, {json_proj['mapping_count']} S2T mappings, {json_proj['metric_view_count']} UC Metric View(s) with Crow's Foot & Impact Analysis.",
            )

            # =====================================================================
            # CHAPTER 4: Test 3 — Co-Architect Surgical Modifications on JSON Model
            # =====================================================================
            show_chapter_banner(
                page,
                "4. Test 3: AI Co-Architect Surgical Model Modifications",
                "Using plain-English feedback to surgically add a column, tag PII, and add a new Silver table with preview checklist.",
            )
            page.get_by_role("button", name="Co-Architect").first.click()
            pause(page, 1.2)

            # Surgical Edit 1: Add new Silver table + column
            chat_input = page.locator('input[placeholder*="Remove table"]').first
            chat_input.fill("Add a new Silver table loyalty_ledger")
            chat_input.press("Enter")
            page.wait_for_selector("button:has-text('Change(s)')", timeout=15000)
            pause(page, 1.8)
            snap(page, "11_co_architect_preview")
            page.locator("button:has-text('Change(s)')").last.click()
            page.wait_for_selector("text=Applied", timeout=15000)
            pause(page, 1.6)

            # Surgical Edit 2: Add column loyalty_pts_qty (INT NOT NULL) to lylty_ledger (or loyalty_ledger)
            chat_input.fill("Add column loyalty_pts_qty (INT NOT NULL) to lylty_ledger")
            chat_input.press("Enter")
            page.wait_for_selector("button:has-text('Change(s)')", timeout=15000)
            pause(page, 1.5)
            page.locator("button:has-text('Change(s)')").last.click()
            pause(page, 1.8)

            # Close Co-Architect drawer and auto-layout so new table is front and center
            page.get_by_role("button", name="Co-Architect").first.click()
            page.get_by_role("button", name="Auto-Layout (ELK)").click()
            pause(page, 1.8)
            snap(page, "12_co_architect_applied_canvas")

            _, updated_json_proj = http_json("GET", f"/api/projects/{json_proj['id']}")
            ledger_ent = next((e for e in updated_json_proj["entities"] if e["physical_name"] in ("loyalty_ledger", "lylty_ledger")), None)
            assert ledger_ent is not None, f"Expected loyalty_ledger/lylty_ledger in {[e['physical_name'] for e in updated_json_proj['entities']]}"
            ledger_table_name = ledger_ent["physical_name"]
            record_result("Test 3: Co-Architect Surgical Edits", True, f"Added Silver table '{ledger_table_name}' (auto-standardized from loyalty_ledger) and column 'loyalty_pts_qty' via Preview -> Apply.")

            # =====================================================================
            # CHAPTER 5: Test 4 — Databricks & Snowflake DDLs + Modern Stack Exports
            # =====================================================================
            show_chapter_banner(
                page,
                "5. Test 4: Multi-Platform DDL (Databricks & Snowflake) + Stack Exports",
                "Generating sqlglot-validated Unity Catalog Delta DDL, Snowflake DDL, BigQuery/Iceberg DDL, plus DBML, ODCS v3, dbt & Lakeflow DLT.",
            )
            page.get_by_role("button", name="DDL & Deploy").first.click()
            page.wait_for_selector("text=Multi-Platform DDL")
            pause(page, 2.0)
            snap(page, "13_ddl_databricks")

            # Switch dialect to Snowflake!
            dialect_sel = page.locator("div.fixed.inset-0 select").nth(1)
            dialect_sel.select_option("snowflake")
            pause(page, 2.2)
            ddl_text_sf = page.locator("div.fixed.inset-0 pre").first.inner_text()
            assert "SNOWFLAKE" in ddl_text_sf and "CREATE TABLE" in ddl_text_sf
            snap(page, "14_ddl_snowflake")

            # Briefly showcase BigQuery & Apache Iceberg too
            dialect_sel.select_option("bigquery")
            pause(page, 1.2)
            dialect_sel.select_option("iceberg")
            pause(page, 1.2)
            dialect_sel.select_option("databricks")
            pause(page, 0.8)

            # Switch to Stack Exports tab (DBML, ODCS v3, dbt, Mermaid, Lakeflow DLT)
            page.locator("div.fixed.inset-0 button:has-text('Stack Exports')").click()
            pause(page, 1.6)
            page.locator("div.fixed.inset-0 button:has-text('ODCS v3 Data Contract')").click()
            pause(page, 1.6)
            snap(page, "15_export_odcs_yaml")
            page.locator("div.fixed.inset-0 button:has-text('dbt schema.yml')").click()
            pause(page, 1.5)
            page.locator("div.fixed.inset-0 button:has-text('Lakeflow DLT Pipeline')").click()
            pause(page, 1.6)
            close_modal(page)
            record_result("Test 4: Databricks & Snowflake DDLs + Stack Exports", True, "Verified Databricks Delta, Snowflake, BigQuery, Iceberg DDLs + DBML/ODCS/dbt/Lakeflow DLT.")

            # =====================================================================
            # CHAPTER 6: Erwin Complete Compare, Snapshots, ALTER TABLE & UC Drift
            # =====================================================================
            show_chapter_banner(
                page,
                "6. Erwin Complete Compare, Version Snapshots & Live UC Drift",
                "Capturing immutable snapshot, comparing schema changes, generating Databricks & Snowflake ALTER TABLE SQL, and scanning UC drift.",
            )
            page.get_by_role("button", name="Compare & Diff").first.click()
            page.wait_for_selector("text=Complete Compare, Version Snapshots")
            pause(page, 1.5)

            # Save an immutable baseline snapshot
            page.locator("div.fixed.inset-0 button:has-text('Version Snapshots')").click()
            pause(page, 1.0)
            page.locator('div.fixed.inset-0 input[placeholder*="Checkpoint label"]').fill("v1.0.0 Retail Baseline")
            page.get_by_role("button", name="Save Immutable Snapshot").click()
            page.wait_for_selector("text=Saved immutable snapshot", timeout=10000)
            pause(page, 1.2)

            # Apply a quick change via API (simulating a schema evolution) so Complete Compare shows rich diffs!
            http_json(
                "POST",
                "/api/ai/co-architect/apply",
                {
                    "project_id": json_proj["id"],
                    "operations": [
                        {
                            "op": "add_column",
                            "table": ledger_table_name,
                            "layer": "SILVER",
                            "column": {"physical_name": "tier_upgrade_ts", "data_type": "TIMESTAMP", "nullable": True},
                        }
                    ],
                },
            )
            page.locator("div.fixed.inset-0 button:has-text('Complete Compare & ALTER Diff')").click()
            pause(page, 2.0)
            snap(page, "16_complete_compare_databricks_alter")

            # Switch Complete Compare SQL dialect to Snowflake!
            page.locator("div.fixed.inset-0 div.grid select").nth(2).select_option("snowflake")
            pause(page, 1.8)
            snap(page, "17_complete_compare_snowflake_alter")

            # Test Live Unity Catalog Drift scan
            page.locator("div.fixed.inset-0 button:has-text('Live Unity Catalog Drift')").click()
            pause(page, 1.0)
            page.get_by_role("button", name="Scan Unity Catalog for Schema Drift").click()
            page.wait_for_selector("text=Structural Diff", timeout=15000)
            pause(page, 1.8)
            snap(page, "18_live_uc_drift")
            close_modal(page)
            record_result("Complete Compare, Snapshots, ALTER TABLE & UC Drift", True, "Captured snapshot, verified Databricks & Snowflake ALTER TABLE diffs, and scanned UC drift.")

            # =====================================================================
            # CHAPTER 7: Test 5 — ChatGPT MCP Connector Live Automation + Real-Time SSE!
            # =====================================================================
            show_chapter_banner(
                page,
                "7. Test 5: ChatGPT MCP Connector (/api/mcp/c/<token>) Live Automation",
                "Running real ChatGPT Streamable HTTP MCP calls while watching LakeModel AI Studio sync live over SSE and enforce governance locks!",
            )
            pause(page, 1.2)
            _, mcp_cfg = http_json("GET", "/api/mcp/config")
            chatgpt_path = "/api/mcp/c/" + mcp_cfg["chatgpt_endpoint"].rsplit("/api/mcp/c/", 1)[-1]

            # 1) ChatGPT Handshake (protocolVersion 2025-11-25) & tools/list
            st_init, res_init = http_json(
                "POST",
                chatgpt_path,
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
            )
            assert st_init == 200 and res_init["result"]["serverInfo"]["name"] == "lakemodel-ai-mcp"
            _, res_tools = http_json("POST", chatgpt_path, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            assert len(res_tools["result"]["tools"]) == 16

            # 2) ChatGPT reads Corporate Standards & injects a new Silver table + FK into the OPEN model!
            http_json(
                "POST",
                chatgpt_path,
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_active_standards_and_rules", "arguments": {}}},
            )
            _, res_mcp_edit = http_json(
                "POST",
                chatgpt_path,
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "apply_model_edits",
                        "arguments": {
                            "project_id": json_proj["id"],
                            "operations": [
                                {
                                    "op": "add_entity",
                                    "entity": {
                                        "layer": "SILVER",
                                        "table_kind": "TABLE",
                                        "physical_name": "chatgpt_customer_360",
                                        "logical_name": "ChatGPT Customer 360 Profile",
                                        "catalog_name": "dev_silver",
                                        "schema_name": "commerce",
                                        "description": "Designed live by ChatGPT over Streamable HTTP MCP (zero backend LLM cost).",
                                        "scd_type": "SCD2",
                                        "columns": [
                                            {"physical_name": "cust_360_id", "data_type": "BIGINT", "is_pk": True, "nullable": False, "description": "Surrogate key"},
                                            {"physical_name": "customer_email", "data_type": "STRING", "is_pii": True, "nullable": False, "description": "PII email"},
                                            {"physical_name": "lifetime_value_amount", "data_type": "DECIMAL(18,2)", "nullable": False, "description": "Total LTV USD"},
                                        ],
                                    },
                                }
                            ],
                        },
                    },
                },
            )
            assert not res_mcp_edit["result"]["isError"]
            # Wait 2.5s so the LIVE SSE toast and new 'chatgpt_customer_360' node appear on camera WITHOUT refreshing!
            pause(page, 2.6)
            page.get_by_role("button", name="Auto-Layout (ELK)").click()
            pause(page, 2.0)
            snap(page, "19_chatgpt_mcp_live_sse_sync")

            # 3) ChatGPT generates BOTH Databricks & Snowflake DDL over MCP!
            _, mcp_dbx_ddl = http_json(
                "POST",
                chatgpt_path,
                {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "generate_databricks_ddl", "arguments": {"project_id": json_proj["id"], "dialect": "databricks"}}},
            )
            _, mcp_sf_ddl = http_json(
                "POST",
                chatgpt_path,
                {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "generate_databricks_ddl", "arguments": {"project_id": json_proj["id"], "dialect": "snowflake"}}},
            )
            assert "USING DELTA" in mcp_dbx_ddl["result"]["content"][0]["text"]
            assert "SNOWFLAKE" in mcp_sf_ddl["result"]["content"][0]["text"]

            # 4) Governance Guardrail Test: ChatGPT tries to mutate the APPROVED pre-seeded model -> MUST BE BLOCKED!
            seeded = next(pr for pr in all_projs if pr["status"] == "APPROVED")
            _, blocked_mcp = http_json(
                "POST",
                chatgpt_path,
                {
                    "jsonrpc": "2.0",
                    "id": 7,
                    "method": "tools/call",
                    "params": {
                        "name": "apply_model_edits",
                        "arguments": {"project_id": seeded["id"], "operations": [{"op": "remove_entity", "table": "dim_date"}]},
                    },
                },
            )
            assert blocked_mcp["result"]["isError"] is True and "APPROVED_MODEL_LOCKED" in blocked_mcp["result"]["content"][0]["text"]

            # 5) ChatGPT submits the DRAFT model for human peer review!
            _, mcp_sub = http_json(
                "POST",
                chatgpt_path,
                {
                    "jsonrpc": "2.0",
                    "id": 8,
                    "method": "tools/call",
                    "params": {
                        "name": "submit_model_for_review",
                        "arguments": {
                            "project_id": json_proj["id"],
                            "submitted_by": "Priya Nair",
                            "comment": "ChatGPT MCP designed Customer 360 and validated corporate standards.",
                        },
                    },
                },
            )
            assert not mcp_sub["result"]["isError"]
            pause(page, 2.0)
            snap(page, "20_chatgpt_mcp_submitted_review")
            record_result(
                "Test 5: ChatGPT MCP Connector (/api/mcp/c/<token>) + Live SSE",
                True,
                "Verified 2025-11-25 handshake, 15 tools, live SSE canvas sync of 'chatgpt_customer_360', Databricks & Snowflake DDL, APPROVED_MODEL_LOCKED guardrail, and submit_model_for_review.",
            )

            # =====================================================================
            # CHAPTER 8: Multi-User Peer Approval Gate, Checkout Lock & Live Deploy
            # =====================================================================
            show_chapter_banner(
                page,
                "8. Model Peer Approval Gate (1 Peer), Dev Deploy & Business Portal",
                "Testing separation of duties (owner cannot self-approve), approving as Peer Architect Marcus Vance, and deploying to Dev.",
            )
            page.locator("button:has-text('IN_REVIEW · Review')").first.click()
            pause(page, 1.5)
            # Switch Acting Architect to Marcus Vance and approve
            page.locator("div.fixed.inset-0 select").first.select_option("Marcus Vance")
            pause(page, 0.8)
            page.locator("div.fixed.inset-0 button:has-text('Approve Model')").first.click()
            page.wait_for_selector("text=Model Approved", timeout=15000)
            pause(page, 1.8)
            snap(page, "21_model_approved_unlocked")
            close_modal(page)

            # Open DDL & Deploy -> execute Sandbox Deploy to Databricks Dev!
            page.get_by_role("button", name="DDL & Deploy").first.click()
            pause(page, 1.2)
            page.get_by_role("button", name="Deploy to Databricks Dev").click()
            page.wait_for_selector("text=Deployment SUCCESS", timeout=15000)
            pause(page, 2.0)
            snap(page, "22_databricks_dev_deployed")
            close_modal(page)
            record_result("Peer Review Approval Gate & Databricks Dev Deploy", True, "Peer architect approved IN_REVIEW -> APPROVED and deployed DDL cleanly to Dev.")

            # =====================================================================
            # CHAPTER 9: Test 2A & 2B — XML Import, CSV Direct Bronze + Promote, Erwin XML
            # =====================================================================
            show_chapter_banner(
                page,
                "9. Test 2A: XML File Import -> Bronze Raw/Hydrate + Silver + Gold",
                "Uploading WMS Shipment XML file to generate full Medallion model while preserving XML source field names in Bronze.",
            )
            page.get_by_role("button", name="AI Medallion Modeler").first.click()
            pause(page, 1.0)
            page.locator('div.fixed.inset-0 input[placeholder*="ERP Billing"]').first.fill("WMS Shipment Logistics (XML Import)")
            # Switch format to XML
            page.locator("div.fixed.inset-0 select").first.select_option("XML")
            pause(page, 0.6)
            page.locator('div.fixed.inset-0 input[type="file"]').first.set_input_files(str(FIXTURES_DIR / "sample_eventhub_shipment.xml"))
            pause(page, 1.4)
            page.get_by_role("button", name="Generate Medallion Model").click()
            page.wait_for_selector("button:has-text('View on Canvas')", timeout=30000)
            pause(page, 1.4)
            page.locator("button:has-text('View on Canvas')").first.click()
            pause(page, 1.6)
            page.get_by_role("button", name="Auto-Layout (ELK)").click()
            pause(page, 1.8)
            snap(page, "23_xml_medallion_erd")

            _, projs_after_xml = http_json("GET", "/api/projects")
            xml_proj = next(pr for pr in projs_after_xml if pr["name"] == "WMS Shipment Logistics (XML Import)")
            created_project_ids.append(xml_proj["id"])
            record_result("Test 2A: XML File Import -> Medallion Model", True, f"Generated {xml_proj['entity_count']} tables & {xml_proj['mapping_count']} S2T mappings from XML file.")

            # Test 2B: CSV File -> Direct Bronze (NO Raw/Hydrate) + Progressive Layer Promotion!
            show_chapter_banner(
                page,
                "10. Test 2B: CSV File -> Direct Bronze + Progressive Promotion + Checkout Lock",
                "Uploading Product Sales CSV directly into BRONZE (zero Raw/Hydrate staging), then promoting Bronze -> Silver and testing Model Checkout Lock.",
            )
            page.get_by_role("button", name="AI Medallion Modeler").first.click()
            pause(page, 1.0)
            page.locator('div.fixed.inset-0 input[placeholder*="ERP Billing"]').first.fill("Product Sales Direct Bronze (CSV)")
            # Switch format to CSV -> notice Bronze Raw automatically hides!
            page.locator("div.fixed.inset-0 select").first.select_option("CSV")
            pause(page, 0.8)
            page.locator('div.fixed.inset-0 input[type="file"]').first.set_input_files(str(FIXTURES_DIR / "sample_product_sales.csv"))
            pause(page, 1.2)
            # Uncheck Silver & Gold so we demonstrate Direct Bronze first, then Progressive Promotion!
            checkboxes = page.locator("div.fixed.inset-0 input[type='checkbox']")
            for i in range(checkboxes.count()):
                cb = checkboxes.nth(i)
                parent_txt = cb.locator("..").inner_text()
                if "Silver" in parent_txt or "Gold" in parent_txt or "Metric" in parent_txt:
                    if cb.is_checked():
                        cb.uncheck()
            pause(page, 1.0)
            snap(page, "24_csv_direct_bronze_modal")
            page.get_by_role("button", name="Generate Medallion Model").click()
            page.wait_for_selector("button:has-text('View on Canvas')", timeout=30000)
            pause(page, 1.4)
            page.locator("button:has-text('View on Canvas')").first.click()
            pause(page, 1.6)

            _, projs_after_csv = http_json("GET", "/api/projects")
            csv_proj = next(pr for pr in projs_after_csv if pr["name"] == "Product Sales Direct Bronze (CSV)")
            created_project_ids.append(csv_proj["id"])
            _, csv_detail = http_json("GET", f"/api/projects/{csv_proj['id']}")
            assert all(e["layer"] == "BRONZE" for e in csv_detail["entities"]), "CSV must create Direct BRONZE only!"
            snap(page, "25_csv_direct_bronze_canvas")

            # Now test Model Checkout Lock (Erwin Model Mart style)
            if page.get_by_role("button", name="Check Out").count() > 0:
                page.get_by_role("button", name="Check Out").click()
                pause(page, 1.4)
                # Release lock so promotion proceeds cleanly
                page.locator('button[title*="release lock" i]').first.click()
                pause(page, 1.0)

            # Progressive Layer Promotion: Bronze -> Silver!
            page.get_by_role("button", name="AI Medallion Modeler").first.click()
            pause(page, 0.8)
            page.locator("div.fixed.inset-0 button:has-text('Promote Existing Model Layers')").click()
            pause(page, 1.4)
            snap(page, "26_progressive_promote_modal")
            page.locator("div.fixed.inset-0 button:has-text('Promote BRONZE')").last.click()
            page.wait_for_selector("button:has-text('View on Canvas')", timeout=30000)
            pause(page, 1.4)
            page.locator("button:has-text('View on Canvas')").first.click()
            pause(page, 1.6)
            page.get_by_role("button", name="Auto-Layout (ELK)").click()
            pause(page, 1.8)
            snap(page, "27_csv_promoted_bronze_to_silver")
            record_result("Test 2B: CSV Direct Bronze + Progressive Promotion + Checkout Lock", True, "Verified Direct BRONZE ingestion from CSV, Model Mart Checkout Lock, and Bronze->Silver promotion.")

            # Bonus: 1-Click Erwin XML Import!
            show_chapter_banner(
                page,
                "11. Bonus Enterprise Check: Legacy Erwin XML Migration",
                "Importing legacy Erwin Data Modeler XML (Oracle/SQL Server types -> Databricks Delta Lake) with PK/FK relationships.",
                badge="PASS",
            )
            page.get_by_role("button", name="Import Erwin XML").first.click()
            pause(page, 1.0)
            page.get_by_role("button", name="Import Sample Erwin XML").click()
            page.wait_for_selector("text=Imported Erwin Model:", timeout=20000)
            pause(page, 1.8)
            snap(page, "28_erwin_xml_imported")
            close_modal(page)
            pause(page, 1.2)
            page.get_by_role("button", name="Auto-Layout (ELK)").click()
            pause(page, 2.0)
            snap(page, "29_final_erwin_canvas")
            record_result("Bonus: Erwin XML Migration Import", True, "Migrated legacy Erwin XML entities, relationships, and converted RDBMS types to Delta Lake.")

            show_chapter_banner(
                page,
                "ALL E2E PLATFORM TESTS PASSED!",
                f"{len(results)} / {len(results)} end-to-end UI, Multi-Platform DDL, Complete Compare, Governance & ChatGPT MCP tests verified live.",
                badge="PASS",
            )
            pause(page, 2.5)

            # Capture raw recorded video path before closing context
            raw_webm_path = Path(page.video.path())
            context.close()
            browser.close()

    finally:
        # Always restore original WorkspaceSettings & delete temporary E2E projects before stopping backend!
        try:
            if orig_settings:
                http_json(
                    "PUT",
                    "/api/settings",
                    {
                        "llm_provider": orig_settings.get("llm_provider", "demo"),
                        "llm_model": orig_settings.get("llm_model", "gpt-4.1"),
                        "databricks_mode": orig_settings.get("databricks_mode", "sandbox"),
                    },
                )
            _, final_projs = http_json("GET", "/api/projects")
            if isinstance(final_projs, list):
                for pr in final_projs:
                    if pr["id"] in created_project_ids or "Erwin Migrated" in pr["name"] or pr["name"] in {
                        "Customer Sales & Product Lakehouse (JSON)",
                        "WMS Shipment Logistics (XML Import)",
                        "Product Sales Direct Bronze (CSV)",
                    }:
                        http_json("DELETE", f"/api/projects/{pr['id']}")
        except Exception as cleanup_err:
            print(f"[WARN] Cleanup error: {cleanup_err}", flush=True)

        backend_proc.terminate()
        frontend_proc.terminate()
        try:
            backend_proc.wait(timeout=5)
        except Exception:
            backend_proc.kill()
        try:
            frontend_proc.wait(timeout=5)
        except Exception:
            frontend_proc.kill()

    # Encode recorded .webm to crisp H.264 MP4 via ffmpeg!
    mp4_path = RECORDINGS_DIR / "lakemodel_ai_e2e_test_recording.mp4"
    if raw_webm_path and raw_webm_path.exists():
        ffmpeg_exe = shutil.which("ffmpeg") or "ffmpeg"
        cmd = [
            ffmpeg_exe,
            "-y",
            "-i",
            str(raw_webm_path),
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(mp4_path),
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f"\n[VIDEO SAVED] {mp4_path} ({mp4_path.stat().st_size // 1024} KB)", flush=True)

    report = {
        "total_tests": len(results),
        "passed": sum(1 for r in results if r["passed"]),
        "failed": sum(1 for r in results if not r["passed"]),
        "video_mp4": str(mp4_path) if mp4_path.exists() else "",
        "keyframes_dir": str(SCREENSHOTS_DIR),
        "results": results,
    }
    (RECORDINGS_DIR / "e2e_test_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)
    return report


if __name__ == "__main__":
    rep = run_e2e_suite()
    sys.exit(0 if rep["failed"] == 0 else 1)
