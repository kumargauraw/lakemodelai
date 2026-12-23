import io
import os
import tempfile
import zipfile

# Run smoke suite against an isolated temp SQLite DB with explicit local-dev test flags
_SMOKE_TMP_DIR = tempfile.TemporaryDirectory(prefix="lakemodel_smoke_")
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_SMOKE_TMP_DIR.name, 'smoke.db').replace(chr(92), '/')}"
os.environ["APP_ENV"] = "local"
os.environ["ALLOW_LOCAL_DEV_AUTH"] = "true"
os.environ["DEMO_PERSONA_SWITCHER"] = "true"
os.environ["SSO_TRUSTED_MODE"] = "off"
os.environ["OTP_ALLOW_DEV_PREVIEW"] = "true"

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from docx import Document

from app.database import engine
from app.main import app


def run_all_tests():
    with TestClient(app) as client:
        # 1. Health check
        r = client.get("/api/health")
        assert r.status_code == 200, r.text
        print("[PASS] Health check:", r.json())

        # 2. Pre-seeded Enterprise Retail Event Hub project
        projects = client.get("/api/projects").json()
        assert len(projects) >= 1, "Demo project was not seeded"
        seeded = next((p for p in projects if p["slug"] == "enterprise-retail-eventhub"), projects[0])
        proj_id = seeded["id"]
        proj = client.get(f"/api/projects/{proj_id}").json()
        assert len(proj["entities"]) >= 6, f"Expected >=6 Medallion entities, got {len(proj['entities'])}"
        assert len(proj["mappings"]) >= 10, f"Expected >=10 S2T mappings, got {len(proj['mappings'])}"
        assert len(proj["metric_views"]) >= 1, "Expected >=1 UC Metric View"
        print(
            f"[PASS] Seeded Project '{proj['name']}': "
            f"{len(proj['entities'])} entities, {len(proj['relationships'])} rels, "
            f"{len(proj['mappings'])} S2T mappings, {len(proj['metric_views'])} Metric Views"
        )

        # 3. Naming Standards Linter & Auto-Standardize
        lint = client.get(f"/api/ai/lint/{proj_id}").json()
        assert "overall_score" in lint
        std_res = client.post(f"/api/ai/auto-standardize/{proj_id}").json()
        assert "changes_applied" in std_res
        print(f"[PASS] Naming Linter (score={lint['overall_score']}%) & Auto-Standardize ({std_res['changes_applied']} updates)")

        # 4. Erwin XML Sample Import into a new project
        new_p = client.post(
            "/api/projects",
            json={"name": "Erwin Migration Test", "domain": "billing", "description": "Erwin XML test"},
        ).json()
        erwin_res = client.post(
            f"/api/imports/erwin-sample?project_id={new_p['id']}&target_layer=SILVER&schema_name=billing"
        )
        assert erwin_res.status_code == 200, erwin_res.text
        erwin_data = erwin_res.json()
        assert erwin_data["summary"]["entities_imported"] == 4
        assert erwin_data["summary"]["relationships_imported"] == 3
        print(f"[PASS] Erwin XML Import: {erwin_data['summary']}")

        # 5. AI Medallion Generation from XML Shipment Event Hub fixture
        samples = client.get("/api/ai/samples").json()
        xml_proj = client.post(
            "/api/projects",
            json={"name": "WMS XML Telemetry Test", "domain": "logistics", "description": "XML test"},
        ).json()
        ai_res = client.post(
            "/api/ai/generate-medallion",
            json={
                "project_id": xml_proj["id"],
                "scenario_description": "Streaming Event Hub XML shipment telemetry",
                "source_system": "WMS_EAST_HUB",
                "source_format": "XML",
                "sample_payload": samples["eventhub_shipment_xml"],
                "target_domain": "logistics",
                "include_bronze_raw": True,
                "include_bronze_hydrate": True,
                "include_silver": True,
                "include_gold": True,
                "include_metric_views": True,
            },
        )
        assert ai_res.status_code == 200, ai_res.text
        print(f"[PASS] AI Medallion XML Gen: {ai_res.json()['summary']}")

        # 6. Databricks DDL Preview, Dev Sandbox Deploy, Reverse Engineering & CI/CD ZIP
        ddl = client.get(f"/api/databricks/ddl/{proj_id}?target_env=dev").json()
        assert ddl["statements_count"] > 5 and "WITH METRICS" in ddl["full_script"]
        deploy = client.post(
            "/api/databricks/deploy",
            json={"project_id": proj_id, "target_env": "dev", "mode_override": "sandbox"},
        ).json()
        assert deploy["status"] == "SUCCESS"
        re_res = client.post(
            "/api/imports/databricks-reverse-engineer",
            json={"project_id": new_p["id"], "catalog_name": "dev_silver", "schema_name": "fulfillment", "layer": "SILVER"},
        ).json()
        assert re_res["summary"]["entities_created"] == 2
        cicd = client.get(f"/api/databricks/cicd-pack/{proj_id}")
        assert cicd.status_code == 200
        with zipfile.ZipFile(io.BytesIO(cicd.content)) as zf:
            assert "databricks.yml" in zf.namelist()
        print(f"[PASS] Databricks DDL ({ddl['statements_count']} stmts, {ddl['sqlglot_validated']} sqlglot-verified), Dev Deploy, Reverse-Eng & CI/CD ZIP")

        # 7. Excel S2T ETL Spec (.xlsx) Export Verification
        xlsx_resp = client.get(f"/api/exports/s2t-excel/{proj_id}")
        assert xlsx_resp.status_code == 200
        wb = load_workbook(io.BytesIO(xlsx_resp.content))
        assert "02_Bronze_Raw_to_Hydrate" in wb.sheetnames
        assert "03_Bronze_to_Silver" in wb.sheetnames
        assert "04_Silver_to_Gold" in wb.sheetnames
        print(f"[PASS] Excel S2T Export: sheets={wb.sheetnames}")

        # 8. Word Architecture Doc (.docx) Export Verification
        docx_resp = client.get(f"/api/exports/architecture-word/{proj_id}")
        assert docx_resp.status_code == 200
        doc = Document(io.BytesIO(docx_resp.content))
        assert len(doc.paragraphs) > 10 and len(doc.inline_shapes) >= 1
        print(f"[PASS] Word Architecture Doc Export: {len(doc.paragraphs)} paragraphs, {len(doc.inline_shapes)} embedded architecture diagram(s)")

        # 9. Published Business Portal & MCP JSON-RPC Endpoint
        portal = client.get(f"/api/exports/portal/{proj['published_slug']}")
        assert portal.status_code == 200
        mcp_cfg = client.get("/api/mcp/config").json()
        assert {"claude_code_antigravity", "vscode_copilot", "cursor", "chatgpt_connector"} <= set(mcp_cfg["snippets"].keys())
        mcp_headers = {
            "Authorization": mcp_cfg["snippets"]["claude_code_antigravity"]["mcpServers"]["lakemodel-ai"]["headers"]["Authorization"]
        }
        mcp_init = client.post("/api/mcp", headers=mcp_headers, json={"jsonrpc": "2.0", "id": 1, "method": "initialize"}).json()
        assert mcp_init["result"]["serverInfo"]["name"] == "lakemodel-ai-mcp"
        assert "GOVERNANCE GUARDRAILS" in mcp_init["result"]["instructions"]
        notif_resp = client.post("/api/mcp", headers=mcp_headers, json={"jsonrpc": "2.0", "method": "notifications/initialized"})
        assert notif_resp.status_code == 202
        mcp_list = client.post("/api/mcp", headers=mcp_headers, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}).json()
        tool_names = {t["name"] for t in mcp_list["result"]["tools"]}
        assert len(tool_names) == 16, tool_names
        # Separation of duties: MCP must never expose bypass tools for approval, live deploy, or standards writes
        assert "approve_model" not in tool_names and "deploy_to_databricks" not in tool_names
        # Verify private ChatGPT secret-token MCP route & Streamable HTTP behavior
        chatgpt_url = mcp_cfg["chatgpt_endpoint"]
        secret_path = "/api/mcp/c/" + chatgpt_url.rsplit("/api/mcp/c/", 1)[-1]
        assert client.post("/api/mcp/c/invalidtoken123", json={"jsonrpc": "2.0", "id": 9, "method": "ping"}).status_code == 401
        sec_init = client.post(
            secret_path,
            json={"jsonrpc": "2.0", "id": 10, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
        )
        assert sec_init.status_code == 200 and sec_init.headers.get("mcp-session-id")
        assert sec_init.json()["result"]["protocolVersion"] == "2025-11-25"
        assert client.post(secret_path, json={"jsonrpc": "2.0", "id": 11, "method": "prompts/list"}).status_code == 200
        assert client.get(secret_path).status_code == 405
        assert client.delete(secret_path).status_code == 204
        mcp_call = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list_models", "arguments": {}}},
        ).json()
        assert "Enterprise Retail Event Hub Lakehouse" in mcp_call["result"]["content"][0]["text"]
        print(f"[PASS] Published Portal + MCP JSON-RPC ({len(tool_names)} tools + 4 IDE configs verified)")

        # 10. Multi-Architect Standards Governance & 2-Architect Approval Workflow
        active_before = client.get("/api/standards/active").json()
        original_standards = active_before["standards"]
        unique_term = f"term_{len(original_standards['abbreviations'])}"
        proposed = {**original_standards, "abbreviations": {**original_standards["abbreviations"], unique_term: "trm"}}
        cr = client.post(
            "/api/standards/change-requests",
            json={
                "title": "Add Governance Glossary Term",
                "rationale": "Standardize column names across Silver/Gold",
                "proposed_by": "Priya Nair",
                "proposed_standards": proposed,
            },
        )
        assert cr.status_code == 200, cr.text
        cr_data = cr.json()
        cr_id = cr_data["id"]
        assert cr_data["status"] == "PENDING_REVIEW" and len(cr_data["diff_summary"]) == 1

        # Verify Active Published standards are NOT changed yet
        still_active = client.get("/api/standards/active").json()
        assert unique_term not in still_active["standards"]["abbreviations"]

        # Self-approval must be blocked (403)
        self_vote = client.post(
            f"/api/standards/change-requests/{cr_id}/review",
            json={"reviewer_name": "Priya Nair", "reviewer_role": "Principal Architect", "decision": "APPROVED", "comment": "Self"},
        )
        assert self_vote.status_code == 403

        # 1st peer approval (Marcus Vance) -> 1/2, still NOT activated
        vote1 = client.post(
            f"/api/standards/change-requests/{cr_id}/review",
            json={"reviewer_name": "Marcus Vance", "reviewer_role": "Lead Architect", "decision": "APPROVED", "comment": "Looks great"},
        ).json()
        assert vote1["activated"] is False and vote1["change_request"]["approved_count"] == 1

        # Duplicate vote by Marcus Vance must be blocked (409)
        dup_vote = client.post(
            f"/api/standards/change-requests/{cr_id}/review",
            json={"reviewer_name": "Marcus Vance", "reviewer_role": "Lead Architect", "decision": "APPROVED", "comment": "Again"},
        )
        assert dup_vote.status_code == 409

        # 2nd distinct peer approval (Elena Rostova) -> 2/2, AUTOMATICALLY ACTIVATED!
        vote2 = client.post(
            f"/api/standards/change-requests/{cr_id}/review",
            json={"reviewer_name": "Elena Rostova", "reviewer_role": "Enterprise Modeler", "decision": "APPROVED", "comment": "Approved for enterprise use"},
        ).json()
        assert vote2["activated"] is True and vote2["change_request"]["status"] == "APPROVED"

        active_after = client.get("/api/standards/active").json()
        assert active_after["standards"]["abbreviations"].get(unique_term) == "trm"
        print(f"[PASS] Multi-Architect Governance Workflow (Self-approval blocked, Duplicate blocked, 2/2 Quorum activated -> {active_after['version']})")

        # 11. BYO-LLM Wired Features: Co-Architect Chat, AI Entity Enrich & Test LLM Connection
        test_conn = client.post("/api/settings/test-llm", json={"llm_provider": "demo"}).json()
        assert test_conn["ok"] is True
        chat = client.post("/api/ai/co-architect", json={"project_id": proj_id, "prompt": "How should we handle SCD2 in Gold?"}).json()
        assert "reply" in chat and "engine_used" in chat
        first_ent_id = proj["entities"][0]["id"]
        enrich = client.post(f"/api/ai/enrich-entity/{proj_id}/{first_ent_id}").json()
        assert enrich["updated_columns"] > 0 and "engine_used" in enrich
        print(f"[PASS] BYO-LLM Wired Features (Test LLM ok, Co-Architect via '{chat['engine_used']}', Enriched {enrich['updated_columns']} cols)")

        # 12. Global Table & Field Styling Rules (lowercase/UPPERCASE + Bronze vs Silver/Gold underscores)
        from app.services.naming_engine import ensure_complete_standards, standardize_column_name
        base_std = ensure_complete_standards({})
        # Lowercase + Bronze no underscore + Silver/Gold underscore (full words)
        std_full = {
            **base_std,
            "modeling_rules": {
                **base_std["modeling_rules"],
                "identifier_styling": {
                    "global_case": "lowercase",
                    "bronze_word_separator": "none",
                    "silver_gold_word_separator": "underscore",
                    "apply_abbreviations_silver_gold": False,
                },
            },
        }
        assert standardize_column_name("productName", "BRONZE_HYDRATE", std_full)[0] == "productname"
        assert standardize_column_name("productName", "SILVER", std_full)[0] == "product_name"
        assert standardize_column_name("productName", "GOLD", std_full)[0] == "product_name"

        # UPPERCASE + Bronze no underscore + Silver/Gold underscore + abbreviations ON
        std_upper = {
            **base_std,
            "modeling_rules": {
                **base_std["modeling_rules"],
                "identifier_styling": {
                    "global_case": "UPPERCASE",
                    "bronze_word_separator": "none",
                    "silver_gold_word_separator": "underscore",
                    "apply_abbreviations_silver_gold": True,
                },
            },
        }
        assert standardize_column_name("productName", "BRONZE_HYDRATE", std_upper)[0] == "PRODUCTNAME"
        assert standardize_column_name("productName", "SILVER", std_upper)[0] == "PROD_NM"
        print("[PASS] Global Styling Rules verified (productName -> Bronze: productname/PRODUCTNAME, Silver/Gold: product_name/PROD_NM)")

        # 13. Model Peer Review & Approval Workflow (1 Peer Reviewer + Deploy/Publish Gate)
        # Draft project (new_p) must be blocked from Databricks deploy & CI/CD until peer-approved
        blocked_deploy = client.post(
            "/api/databricks/deploy",
            json={"project_id": new_p["id"], "target_env": "dev", "mode_override": "sandbox"},
        )
        assert blocked_deploy.status_code == 403
        blocked_cicd = client.get(f"/api/databricks/cicd-pack/{new_p['id']}")
        assert blocked_cicd.status_code == 403

        # Owner submits DRAFT -> IN_REVIEW
        sub = client.post(
            f"/api/projects/{new_p['id']}/submit-review",
            json={"submitted_by": "Priya Nair", "comment": "Ready for peer architecture review"},
        )
        assert sub.status_code == 200 and sub.json()["status"] == "IN_REVIEW"

        # Owner self-approval blocked (403)
        self_app = client.post(
            f"/api/projects/{new_p['id']}/review",
            json={"reviewer_name": "Priya Nair", "reviewer_role": "Owner", "decision": "APPROVED", "comment": "Self"},
        )
        assert self_app.status_code == 403

        # 1 Peer Architect approves -> APPROVED + Published + Deploy unlocked!
        peer_app = client.post(
            f"/api/projects/{new_p['id']}/review",
            json={"reviewer_name": "Marcus Vance", "reviewer_role": "Lead Architect", "decision": "APPROVED", "comment": "LGTM!"},
        )
        assert peer_app.status_code == 200 and peer_app.json()["status"] == "APPROVED" and peer_app.json()["is_published"] is True

        unlocked_deploy = client.post(
            "/api/databricks/deploy",
            json={"project_id": new_p["id"], "target_env": "dev", "mode_override": "sandbox"},
        )
        assert unlocked_deploy.status_code == 200 and unlocked_deploy.json()["status"] == "SUCCESS"
        print("[PASS] Model Peer Review & Approval Gate (DRAFT blocked 403, self-approve blocked 403, 1 Peer APPROVED -> Deploy & Portal unlocked)")

        # 14. Surgical Co-Architect Model Editing (Add Table, Add/Update/Remove Column, Remove Table)
        plan_res = client.post(
            "/api/ai/co-architect/plan",
            json={
                "project_id": xml_proj["id"],
                "prompt": "Add a new Silver table pymt_audit, add column settlement_ts (TIMESTAMP NOT NULL) to wms_east_hub_logistics, and remove all Gold tables",
            },
        )
        assert plan_res.status_code == 200, plan_res.text
        plan_data = plan_res.json()
        assert len(plan_data["operations"]) >= 3, plan_data
        apply_res = client.post(
            "/api/ai/co-architect/apply",
            json={"project_id": xml_proj["id"], "operations": plan_data["operations"]},
        )
        assert apply_res.status_code == 200, apply_res.text
        updated_ents = apply_res.json()["project"]["entities"]
        assert any(e["physical_name"] == "pymt_audit" for e in updated_ents)
        assert not any(e["layer"] == "GOLD" for e in updated_ents)
        silver_wms = next(e for e in updated_ents if e["layer"] == "SILVER" and e["physical_name"] == "wms_east_hub_logistics")
        assert any(c["physical_name"] == "settlement_ts" and c["data_type"] == "TIMESTAMP" for c in silver_wms["columns"])

        # Approved model (new_p) must reject direct surgical edits until reopened as Draft
        blocked_edit = client.post(
            "/api/ai/co-architect/apply",
            json={"project_id": new_p["id"], "operations": [{"op": "remove_entity", "table": "wh_invntry"}]},
        )
        assert blocked_edit.status_code == 403
        print(f"[PASS] Surgical Co-Architect Edits ({apply_res.json()['applied_count']} ops applied cleanly; APPROVED model protected 403)")

        # 15. MCP IDE Co-Architect & Governance Guardrails (Create, Medallion Exclusions, Surgical Edit, Review, APPROVED Lock)
        import json as _json

        def _mcp_call(name: str, arguments: dict, req_id: int = 100):
            resp = client.post(
                "/api/mcp",
                headers=mcp_headers,
                json={"jsonrpc": "2.0", "id": req_id, "method": "tools/call", "params": {"name": name, "arguments": arguments}},
            ).json()
            res = resp["result"]
            return res["isError"], _json.loads(res["content"][0]["text"])

        # 15a. Create brand-new DRAFT model via MCP
        err, created_mcp = _mcp_call(
            "create_model",
            {"name": "IDE Co-Architect Payment Draft", "domain": "payments", "created_by": "Priya Nair"},
            101,
        )
        assert not err and created_mcp["status"] == "DRAFT" and created_mcp["is_published"] is False
        mcp_pid = created_mcp["project_id"]

        # 15b. Run AI Medallion Modeler via MCP honoring prompt exclusions (NO Gold / NO Metric Views)
        err, med_mcp = _mcp_call(
            "design_medallion_from_scenario",
            {
                "project_id": mcp_pid,
                "scenario_description": "Streaming JSON payment notifications. Build Bronze Raw, Bronze Hydrate, and Silver only. DO NOT generate Gold or metric views.",
                "source_system": "PAY_HUB",
                "source_format": "JSON",
                "sample_payload": '{"paymentId":"P1","customerId":"C1","amount":42.5,"currency":"USD"}',
                "target_domain": "payments",
            },
            102,
        )
        assert not err, med_mcp
        assert "Zero Backend LLM Cost" in med_mcp["engine"]
        assert med_mcp["layers_generated"]["gold"] is False and med_mcp["layers_generated"]["metric_views"] is False

        # 15c. Plan + Apply surgical Co-Architect edits via MCP (including IDE-authored add_mapping & add_metric_view!)
        err, plan_mcp = _mcp_call(
            "plan_model_edits",
            {"project_id": mcp_pid, "prompt": "Add a new Silver table pymt_audit"},
            103,
        )
        assert not err and len(plan_mcp["operations"]) >= 1
        ide_ops = [
            *plan_mcp["operations"],
            {
                "op": "add_mapping",
                "mapping_stage": "BRONZE_TO_SILVER",
                "source_table": "pay_hub_payments",
                "source_column": "amount",
                "target_table": "pymt_audit",
                "target_column": "pymt_audit_id",
                "transformation_rule": "CAST(amount AS BIGINT)",
            },
            {
                "op": "add_metric_view",
                "metric_view": {
                    "physical_name": "mv_pymt_audit_kpis",
                    "logical_name": "Payment Audit KPIs",
                    "source_table": "pymt_audit",
                    "measures": [{"name": "audit_count", "expr": "COUNT(*)"}],
                },
            },
        ]
        err, apply_mcp = _mcp_call(
            "apply_model_edits",
            {"project_id": mcp_pid, "operations": ide_ops},
            104,
        )
        assert not err and apply_mcp["applied_count"] >= 2
        assert "Zero Backend LLM Cost" in apply_mcp["engine_used"]
        assert any(e["physical_name"] == "pymt_audit" for e in apply_mcp["entities_now"])

        # 15d. Auto-standardize & submit DRAFT -> IN_REVIEW via MCP (deploy still locked until human peer approves)
        err, std_mcp = _mcp_call("auto_standardize_model", {"project_id": mcp_pid}, 105)
        assert not err and std_mcp["compliance_score"] >= 80
        err, rev_mcp = _mcp_call(
            "submit_model_for_review",
            {"project_id": mcp_pid, "submitted_by": "Priya Nair", "comment": "Ready from Claude Code"},
            106,
        )
        assert not err and rev_mcp["status"] == "IN_REVIEW"
        err, gov_mcp = _mcp_call("get_model_governance_status", {"project_id": mcp_pid}, 107)
        assert not err and gov_mcp["deploy_unlocked"] is False

        # 15e. APPROVED model (new_p) MUST block all MCP write tools!
        for idx, (tool_n, tool_a) in enumerate(
            [
                ("design_medallion_from_scenario", {"project_id": new_p["id"], "scenario_description": "Overwrite attempt"}),
                ("apply_model_edits", {"project_id": new_p["id"], "operations": [{"op": "remove_entity", "table": "wh_invntry"}]}),
                ("auto_standardize_model", {"project_id": new_p["id"]}),
            ],
            start=110,
        ):
            is_err, err_body = _mcp_call(tool_n, tool_a, idx)
            assert is_err is True and err_body["error"] == "APPROVED_MODEL_LOCKED", (tool_n, err_body)

        print("[PASS] MCP IDE Co-Architect & Governance Guardrails (create, medallion exclusions, surgical edits, submit-review, APPROVED lock verified)")

        # 16. Structured Sources -> Direct Bronze (SQL DDL, Sample CSV, and Excel .xlsx Spec — zero BRONZE_RAW!)
        struct_proj = client.post(
            "/api/projects",
            json={"name": "Structured Direct Bronze Test", "domain": "billing", "description": "Direct Bronze test"},
        ).json()
        spid = struct_proj["id"]

        # 16a. Multi-table SQL DDL Script -> Direct BRONZE (no BRONZE_RAW, no BRONZE_HYDRATE)
        sql_res = client.post(
            "/api/ai/generate-medallion",
            json={
                "project_id": spid,
                "scenario_description": "Ingest ERP SQL tables directly into Bronze. DO NOT generate Gold or metric views.",
                "source_system": "ERP_SQL",
                "source_format": "SQL",
                "sample_payload": samples["sql_table_script"],
                "target_domain": "billing",
                "include_bronze_raw": False,
                "include_bronze_hydrate": True,
                "include_silver": False,
                "include_gold": False,
                "include_metric_views": False,
            },
        )
        assert sql_res.status_code == 200, sql_res.text
        sql_ents = sql_res.json()["project"]["entities"]
        assert len(sql_ents) == 2 and all(e["layer"] == "BRONZE" for e in sql_ents), [(e["layer"], e["physical_name"]) for e in sql_ents]
        assert all("Hydrat" not in e["logical_name"] for e in sql_ents)
        assert len(sql_res.json()["project"]["relationships"]) >= 1

        # 16b. Sample CSV -> Direct BRONZE
        csv_res = client.post(
            "/api/ai/generate-medallion",
            json={
                "project_id": spid,
                "scenario_description": "Vendor CSV direct into Bronze only.",
                "source_system": "VENDOR_AP",
                "source_format": "CSV",
                "sample_payload": samples["sample_csv_data"],
                "target_domain": "procurement",
                "include_bronze_raw": False,
                "include_bronze_hydrate": True,
                "include_silver": False,
                "include_gold": False,
                "include_metric_views": False,
                "replace_existing": True,
            },
        )
        assert csv_res.status_code == 200, csv_res.text
        csv_ents = csv_res.json()["project"]["entities"]
        assert len(csv_ents) == 1 and csv_ents[0]["layer"] == "BRONZE"
        csv_col_types = {c["physical_name"]: c["data_type"] for c in csv_ents[0]["columns"]}
        assert any(dt == "DATE" for dt in csv_col_types.values()) and any(dt == "BOOLEAN" for dt in csv_col_types.values())

        # 16c. Real .xlsx Source Specification Spreadsheet upload -> Direct BRONZE + Databricks DDL
        from openpyxl import Workbook
        wb_spec = Workbook()
        ws_spec = wb_spec.active
        ws_spec.title = "SourceSpec"
        ws_spec.append(["Table Name", "Column Name", "Data Type", "Length", "Scale", "Nullable", "PK", "PII", "Description"])
        ws_spec.append(["PolicyHolder", "PolicyHolderId", "BIGINT", None, None, "No", "Yes", "No", "Unique policy holder ID"])
        ws_spec.append(["PolicyHolder", "EmailAddress", "NVARCHAR", 160, None, "Yes", "No", "Yes", "Customer email"])
        ws_spec.append(["PolicyClaim", "ClaimId", "BIGINT", None, None, "No", "Yes", "No", "Unique claim ID"])
        ws_spec.append(["PolicyClaim", "ClaimAmount", "DECIMAL", 18, 2, "No", "No", "No", "Claimed amount"])
        xlsx_buf = io.BytesIO()
        wb_spec.save(xlsx_buf)
        xlsx_buf.seek(0)

        spec_res = client.post(
            "/api/ai/generate-from-file",
            data={
                "project_id": spid,
                "source_format": "EXCEL_SPEC",
                "source_system": "POLICY_ADMIN",
                "target_domain": "insurance",
                "scenario_description": "Insurance source spec spreadsheet into Bronze only.",
                "include_bronze_raw": "false",
                "include_bronze": "true",
                "include_silver": "false",
                "include_gold": "false",
                "include_metric_views": "false",
                "replace_existing": "true",
            },
            files={"file": ("policy_spec.xlsx", xlsx_buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert spec_res.status_code == 200, spec_res.text
        spec_ents = spec_res.json()["project"]["entities"]
        assert len(spec_ents) == 2 and all(e["layer"] == "BRONZE" for e in spec_ents)
        spec_ddl = client.get(f"/api/databricks/ddl/{spid}?target_env=dev").json()
        assert spec_ddl["statements_count"] >= 3 and "USING DELTA" in spec_ddl["full_script"]
        print("[PASS] Structured Sources -> Direct Bronze (SQL DDL, Sample CSV & .xlsx Spreadsheet Spec with zero Raw/Hydrate staging)")

        # 17. Progressive Layer Promotion (Existing Bronze -> Silver Only -> Gold + Metric Views, APPROVED Lock, and MCP)
        # Starting from the 2 Direct BRONZE tables in struct_proj (PolicyHolder + PolicyClaim), promote to SILVER ONLY!
        prom_silver = client.post(
            "/api/ai/promote-layers",
            json={
                "project_id": spid,
                "source_layer": "BRONZE",
                "include_silver": True,
                "include_gold": False,
                "include_metric_views": False,
                "scenario_description": "Promote PolicyHolder and PolicyClaim Bronze tables to Silver only.",
            },
        )
        assert prom_silver.status_code == 200, prom_silver.text
        ps_proj = prom_silver.json()["project"]
        bronze_after_s = [e for e in ps_proj["entities"] if e["layer"] == "BRONZE"]
        silver_after_s = [e for e in ps_proj["entities"] if e["layer"] == "SILVER"]
        gold_after_s = [e for e in ps_proj["entities"] if e["layer"] == "GOLD"]
        assert len(bronze_after_s) == 2, "Existing Bronze tables must remain untouched"
        assert len(silver_after_s) >= 2, silver_after_s
        assert len(gold_after_s) == 0, "Gold must NOT be created during Bronze -> Silver only promotion"
        assert any(m["mapping_stage"] == "BRONZE_TO_SILVER" for m in ps_proj["mappings"])

        # Now promote the existing SILVER tables -> GOLD Kimball Star Schema + UC Metric Views (via MCP too!)
        err_p, mcp_prom = _mcp_call(
            "promote_model_layers",
            {
                "project_id": spid,
                "source_layer": "SILVER",
                "include_gold": True,
                "include_metric_views": True,
            },
            120,
        )
        assert not err_p, mcp_prom
        assert mcp_prom["created"]["entities_created"] >= 2
        final_sp = client.get(f"/api/projects/{spid}").json()
        assert len([e for e in final_sp["entities"] if e["layer"] == "BRONZE"]) == 2
        assert len([e for e in final_sp["entities"] if e["layer"] == "SILVER"]) == len(silver_after_s)
        assert len([e for e in final_sp["entities"] if e["layer"] == "GOLD"]) >= 2
        assert any(m["mapping_stage"] == "SILVER_TO_GOLD" for m in final_sp["mappings"])

        # APPROVED model (new_p) must block promote-layers with 403
        blocked_prom = client.post(
            "/api/ai/promote-layers",
            json={"project_id": new_p["id"], "source_layer": "SILVER", "include_gold": True},
        )
        assert blocked_prom.status_code == 403
        print("[PASS] Progressive Layer Promotion (Bronze->Silver Only & Silver->Gold+MVs via API & MCP; upstream untouched; APPROVED blocked 403)")

        # 18. Multi-User Concurrency: Optimistic Locking (409), Model Checkout Lock (423) & Verified SSO Identity
        me_local = client.get("/api/auth/me").json()
        assert me_local["mode"] == "local_dev" and me_local["allow_persona_switcher"] is True
        os.environ["SSO_TRUSTED_MODE"] = "cloudflare_access"
        me_cf = client.get("/api/auth/me", headers={"Cf-Access-Authenticated-User-Email": "alice.smith@corp.com"}).json()
        assert me_cf["authenticated"] is True and me_cf["mode"] == "cloudflare_access" and me_cf["email"] == "alice.smith@corp.com"
        os.environ["SSO_TRUSTED_MODE"] = "off"

        sp_detail = client.get(f"/api/projects/{spid}").json()
        sp_ent = sp_detail["entities"][0]
        # Stale expected_revision must fail with 409 Conflict
        stale_put = client.put(
            f"/api/projects/{spid}/entities/{sp_ent['id']}",
            json={"description": "stale edit", "expected_revision": 9999},
        )
        assert stale_put.status_code == 409, stale_put.text

        # Model Checkout Lock (Erwin Model Mart style)
        lck = client.post(f"/api/projects/{spid}/lock", json={"actor_name": "Marcus Vance"})
        assert lck.status_code == 200 and lck.json()["locked_by"] == "Marcus Vance"
        # Another architect trying to edit while locked by Marcus Vance -> 423 Locked
        blocked_edit = client.put(
            f"/api/projects/{spid}/entities/{sp_ent['id']}",
            json={"description": "conflict edit", "actor_name": "Elena Rostova"},
        )
        assert blocked_edit.status_code == 423, blocked_edit.text
        # Release checkout lock
        unlk = client.delete(f"/api/projects/{spid}/lock?actor_name=Marcus%20Vance")
        assert unlk.status_code == 200 and unlk.json()["locked"] is False

        # Server-side SSO identity enforcement: authenticated user cannot spoof another reviewer's name to self-approve!
        os.environ["SSO_TRUSTED_MODE"] = "cloudflare_access"
        os.environ["DEMO_PERSONA_SWITCHER"] = "false"
        sso_proj = client.post(
            "/api/projects",
            json={"name": "SSO Governance Test", "domain": "sec", "description": "Verify SSO identity"},
            headers={"Cf-Access-Authenticated-User-Email": "alice.smith@corp.com"},
        ).json()
        client.post(
            f"/api/projects/{sso_proj['id']}/entities",
            json={"layer": "SILVER", "logical_name": "Sec Audit", "physical_name": "sec_audit", "columns": [{"logical_name": "Id", "physical_name": "sec_audit_id", "data_type": "BIGINT", "is_pk": True, "nullable": False}]},
        )
        client.post(
            f"/api/projects/{sso_proj['id']}/submit-review",
            json={"submitted_by": "Spoofed Name", "comment": "Submit"},
            headers={"Cf-Access-Authenticated-User-Email": "alice.smith@corp.com"},
        )
        # Even if Alice passes reviewer_name="Bob Peer", server resolves verified header alice.smith@corp.com -> 403!
        spoof_approve = client.post(
            f"/api/projects/{sso_proj['id']}/review",
            json={"reviewer_name": "Bob Peer", "reviewer_role": "Architect", "decision": "APPROVED", "comment": "Spoof"},
            headers={"Cf-Access-Authenticated-User-Email": "alice.smith@corp.com"},
        )
        assert spoof_approve.status_code == 403, spoof_approve.text
        client.delete(f"/api/projects/{sso_proj['id']}")
        os.environ["SSO_TRUSTED_MODE"] = "off"
        os.environ["DEMO_PERSONA_SWITCHER"] = "true"
        print("[PASS] Multi-User Concurrency (409 Optimistic Lock, 423 Model Mart Checkout Lock, SSO Identity Enforcement)")

        # 19. Real-Time Presence & Live Event Broadcast (including MCP mutations)
        hb = client.post(
            f"/api/projects/{spid}/presence",
            json={"client_id": "cli_test_1", "user_name": "Priya Nair", "role": "Principal Architect"},
        )
        assert hb.status_code == 200 and len(hb.json()["peers"]) >= 1
        pres = client.get(f"/api/projects/{spid}/presence").json()
        assert any(e["source"] == "mcp" for e in pres["recent_events"]), pres["recent_events"]
        client.delete(f"/api/projects/{spid}/presence/cli_test_1")
        print("[PASS] Real-Time Presence Heartbeat & Live MCP Event Broadcast Hub")

        # 20. Erwin Complete Compare: Immutable Version Snapshots, Breaking Diff, ALTER TABLE SQL & Rollback
        snap1 = client.post(f"/api/projects/{spid}/snapshots", json={"label": "v1.0.0 Pre-Refactor Baseline"}).json()
        assert snap1["entity_count"] >= 4
        # Mutate the DRAFT model: add a column + drop a column + add a new Silver table via Co-Architect
        cc_ops = [
            {
                "op": "add_column",
                "table": sp_ent["physical_name"],
                "layer": sp_ent["layer"],
                "column": {"physical_name": "audit_batch_id", "data_type": "STRING", "nullable": True, "is_pii": False},
            },
            {
                "op": "add_entity",
                "entity": {
                    "layer": "SILVER",
                    "table_kind": "TABLE",
                    "physical_name": "claim_payout",
                    "logical_name": "Claim Payout",
                    "catalog_name": "dev_silver",
                    "schema_name": "insurance",
                    "columns": [{"physical_name": "payout_id", "data_type": "BIGINT", "is_pk": True, "nullable": False}],
                },
            },
        ]
        # Also remove one non-PK column if available to verify BREAKING change flag
        non_pk_col = next((c["physical_name"] for c in sp_ent["columns"] if not c["is_pk"]), None)
        if non_pk_col:
            cc_ops.append({"op": "remove_column", "table": sp_ent["physical_name"], "layer": sp_ent["layer"], "column_name": non_pk_col})

        apply_cc = client.post("/api/ai/co-architect/apply", json={"project_id": spid, "operations": cc_ops})
        assert apply_cc.status_code == 200, apply_cc.text

        diff_dbx = client.get(f"/api/projects/{spid}/compare?base_snapshot_id={snap1['id']}&dialect=databricks").json()
        assert diff_dbx["summary"]["added_tables"] >= 1 and diff_dbx["summary"]["added_columns"] >= 1
        assert "ALTER TABLE" in diff_dbx["migration_sql"] and "ADD COLUMNS" in diff_dbx["migration_sql"]
        if non_pk_col:
            assert diff_dbx["summary"]["breaking_changes"] >= 1 and "DROP COLUMN" in diff_dbx["migration_sql"]

        diff_sf = client.get(f"/api/projects/{spid}/compare?base_snapshot_id={snap1['id']}&dialect=snowflake").json()
        assert "ALTER TABLE" in diff_sf["migration_sql"] and "ADD COLUMN" in diff_sf["migration_sql"]

        # Verify Rollback restores exact snapshot entity count
        restore_res = client.post(f"/api/projects/{spid}/snapshots/{snap1['id']}/restore")
        assert restore_res.status_code == 200 and restore_res.json()["summary"]["entities_restored"] == snap1["entity_count"]
        print("[PASS] Erwin Complete Compare (Snapshots, Breaking Diff, Multi-Dialect ALTER TABLE SQL & Rollback)")

        # 21. Multi-Platform Dialects (5 engines) + Modern Stack Exports (5 formats) + New MCP Tools (15 total)
        for dialect, marker in (
            ("databricks", "USING DELTA"),
            ("snowflake", "NUMBER(38,0)"),
            ("bigquery", "OPTIONS("),
            ("iceberg", "USING ICEBERG"),
            ("postgres", "COMMENT ON"),
        ):
            d_res = client.get(f"/api/databricks/ddl/{proj_id}?dialect={dialect}&target_env=dev")
            assert d_res.status_code == 200, f"{dialect}: {d_res.text}"
            assert marker in d_res.json()["full_script"], f"Missing {marker} in {dialect} DDL"

        for fmt, marker in (
            ("dbml", "Project "),
            ("odcs", "kind: DataContract"),
            ("dbt", "enforced: true"),
            ("mermaid", "erDiagram"),
            ("lakeflow_dlt", "CREATE OR REFRESH"),
        ):
            ex_res = client.get(f"/api/exports/code/{proj_id}?format={fmt}")
            assert ex_res.status_code == 200, f"{fmt}: {ex_res.text}"
            assert marker in ex_res.json()["content"], f"Missing {marker} in {fmt} export"
            dl_res = client.get(f"/api/exports/download/{proj_id}/{fmt}")
            assert dl_res.status_code == 200 and len(dl_res.content) > 20

        # Verify new MCP tools: compare_model_versions & export_model_artifacts
        err_cmp, mcp_cmp = _mcp_call("compare_model_versions", {"project_id": proj_id, "dialect": "snowflake"}, 130)
        assert not err_cmp and "migration_sql" in mcp_cmp
        mcp_exp_resp = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={
                "jsonrpc": "2.0",
                "id": 131,
                "method": "tools/call",
                "params": {"name": "export_model_artifacts", "arguments": {"project_id": proj_id, "format": "odcs"}},
            },
        ).json()["result"]
        assert not mcp_exp_resp["isError"] and "apiVersion:" in mcp_exp_resp["content"][0]["text"]
        print("[PASS] Multi-Platform Dialects (Databricks/Snowflake/BigQuery/Iceberg/Postgres) + Stack Exports (DBML/ODCS/dbt/Mermaid/DLT) + 16 MCP Tools")

        # 22. Deep Unity Catalog Reverse Engineering & Live Schema Drift Detection
        drift_res = client.post(
            f"/api/databricks/drift/{proj_id}",
            json={"catalog_name": "dev_silver", "schema_name": "commerce", "layer": "SILVER", "mode_override": "sandbox"},
        )
        assert drift_res.status_code == 200, drift_res.text
        drift_json = drift_res.json()
        assert drift_json["diff"]["summary"]["total_changes"] >= 1 and "ALTER TABLE" in drift_json["diff"]["migration_sql"]
        print("[PASS] Deep Unity Catalog Reverse Engineering & Live Schema Drift Detection")

        # 23. Strict Platform-Aware Physical Datatype Engine (Databricks/Snowflake/BigQuery/Iceberg/Postgres)
        plats_res = client.get("/api/projects/platforms")
        assert plats_res.status_code == 200 and len(plats_res.json()["platforms"]) == 5

        # 23a. Databricks model: TIMESTAMP_NTZ is natively valid & scores 0 datatype warnings on `_ts`, while INT64/JSONB are blocked (422)
        dbx_p = client.post(
            "/api/projects",
            json={"name": "Strict Databricks Platform Test", "domain": "retail", "target_platform": "databricks"},
        ).json()
        dbx_pid = dbx_p["id"]
        ok_ntz = client.post(
            f"/api/projects/{dbx_pid}/entities",
            json={
                "layer": "SILVER",
                "table_kind": "TABLE",
                "logical_name": "Order Event",
                "physical_name": "ord_evnt",
                "catalog_name": "dev_silver",
                "schema_name": "retail",
                "columns": [
                    {"logical_name": "Order Id", "physical_name": "ord_id", "data_type": "BIGINT", "is_pk": True, "nullable": False},
                    {"logical_name": "Event Timestamp", "physical_name": "evnt_ts", "data_type": "TIMESTAMP_NTZ", "nullable": False},
                    {"logical_name": "Raw Payload", "physical_name": "raw_pld", "data_type": "VARIANT", "nullable": True},
                ],
            },
        )
        assert ok_ntz.status_code == 200, ok_ntz.text
        dbx_lint = client.get(f"/api/ai/lint/{dbx_pid}").json()
        assert dbx_lint["platform_datatype_errors"] == 0
        # No false warning for TIMESTAMP_NTZ on _ts in Databricks!
        ts_issues = [iss for e in dbx_lint["entities"] for iss in e["issues"] if iss["target"] == "evnt_ts" and iss["scope"] in ("datatype", "platform_datatype")]
        assert len(ts_issues) == 0, f"Unexpected TIMESTAMP_NTZ lint warning on Databricks: {ts_issues}"

        # Foreign datatype (INT64 / JSONB) MUST be rejected with 422 + suggestion on Databricks!
        bad_dbx = client.post(
            f"/api/projects/{dbx_pid}/entities",
            json={
                "layer": "SILVER",
                "table_kind": "TABLE",
                "logical_name": "Bad Table",
                "physical_name": "bad_tbl",
                "columns": [{"logical_name": "Bad Key", "physical_name": "bad_key", "data_type": "INT64"}],
            },
        )
        assert bad_dbx.status_code == 422 and "BIGINT" in bad_dbx.text, bad_dbx.text

        # 23b. BigQuery model: TIMESTAMP_NTZ MUST be rejected (422 + MCP INVALID_PLATFORM_DATATYPE) suggesting DATETIME!
        bq_p = client.post(
            "/api/projects",
            json={"name": "Strict BigQuery Platform Test", "domain": "analytics", "target_platform": "bigquery"},
        ).json()
        bq_pid = bq_p["id"]
        bad_bq = client.post(
            f"/api/projects/{bq_pid}/entities",
            json={
                "layer": "SILVER",
                "table_kind": "TABLE",
                "logical_name": "Click Event",
                "physical_name": "clk_evnt",
                "columns": [{"logical_name": "Click Timestamp", "physical_name": "clk_ts", "data_type": "TIMESTAMP_NTZ"}],
            },
        )
        assert bad_bq.status_code == 422 and "DATETIME" in bad_bq.text, bad_bq.text

        # MCP write-time guardrail must also block TIMESTAMP_NTZ on BigQuery and suggest DATETIME!
        is_err_bq_mcp, txt_bq_mcp = _mcp_call(
            "apply_model_edits",
            {
                "project_id": bq_pid,
                "operations": [
                    {
                        "op": "add_entity",
                        "entity": {
                            "layer": "SILVER",
                            "physical_name": "clk_evnt",
                            "columns": [{"physical_name": "clk_ts", "data_type": "TIMESTAMP_NTZ"}],
                        },
                    }
                ],
            },
            140,
        )
        assert is_err_bq_mcp and "INVALID_PLATFORM_DATATYPE" in str(txt_bq_mcp) and "DATETIME" in str(txt_bq_mcp), txt_bq_mcp

        # 23c. Erwin-style Retarget & Clone Platform: Clone Databricks -> BigQuery (dry_run + real clone + MCP retarget)!
        dry_rt = client.post(
            f"/api/projects/{dbx_pid}/retarget-platform",
            json={"target_platform": "bigquery", "mode": "clone", "dry_run": True},
        ).json()
        assert dry_rt["conversions_count"] == 3, dry_rt  # BIGINT->INT64, TIMESTAMP_NTZ->DATETIME, VARIANT->JSON
        cloned_bq = client.post(
            f"/api/projects/{dbx_pid}/retarget-platform",
            json={"target_platform": "bigquery", "mode": "clone", "new_model_name": "Order Event (BigQuery Native)"},
        ).json()
        cloned_bq_pid = cloned_bq["project"]["id"]
        assert cloned_bq["project"]["target_platform"] == "bigquery"
        bq_col_types = {c["physical_name"]: c["data_type"] for c in cloned_bq["project"]["entities"][0]["columns"]}
        assert bq_col_types == {"ord_id": "INT64", "evnt_ts": "DATETIME", "raw_pld": "JSON"}, bq_col_types
        bq_audit = client.get(f"/api/projects/{cloned_bq_pid}/platform-audit").json()
        assert bq_audit["all_valid"] is True

        # MCP retarget_model_platform clone -> Snowflake
        is_err_sf, mcp_sf_clone = _mcp_call(
            "retarget_model_platform",
            {"project_id": dbx_pid, "target_platform": "snowflake", "mode": "clone"},
            141,
        )
        assert not is_err_sf and mcp_sf_clone["target_platform"] == "snowflake"
        cloned_sf_pid = mcp_sf_clone["new_project_id"]

        print("[PASS] Strict Platform-Aware Physical Datatype Engine (TIMESTAMP_NTZ valid in DBX/SF, blocked->DATETIME in BQ, MCP 422 guardrails & Erwin Retarget/Clone)")

        # 24. Open-Source Email & Phone OTP Registration, Verification, Session Cookie, Re-Login & Logout
        os.environ["ALLOW_LOCAL_DEV_AUTH"] = "false"
        import time as _t
        uniq_tag = int(_t.time() * 1000) % 1000000
        test_email = f"oss.architect.{uniq_tag}@example.org"
        test_phone = f"+1555{uniq_tag:06d}"

        # 24a. Email registration -> OTP challenge -> wrong code rejected (401) -> valid code sets HttpOnly cookie!
        reg_e = client.post(
            "/api/auth/register/request-otp",
            json={"full_name": "Alex Rivera", "contact": test_email, "organization": "Open Lakehouse", "role": "Principal Data Architect"},
        )
        assert reg_e.status_code == 200, reg_e.text
        reg_e_data = reg_e.json()
        assert reg_e_data["channel"] == "email" and reg_e_data["dev_otp_preview"] and len(reg_e_data["dev_otp_preview"]) == 6

        bad_otp = client.post(
            "/api/auth/verify-otp",
            json={"challenge_id": reg_e_data["challenge_id"], "contact": test_email, "code": "000000" if reg_e_data["dev_otp_preview"] != "000000" else "999999"},
        )
        assert bad_otp.status_code == 401

        ok_otp = client.post(
            "/api/auth/verify-otp",
            json={"challenge_id": reg_e_data["challenge_id"], "contact": test_email, "code": reg_e_data["dev_otp_preview"]},
        )
        assert ok_otp.status_code == 200 and ok_otp.json()["authenticated"] is True
        me_authed = client.get("/api/auth/me").json()
        assert me_authed["authenticated"] is True and me_authed["mode"] == "otp_session" and me_authed["display_name"] == "Alex Rivera"

        # Duplicate email registration must return 409
        dup_reg = client.post(
            "/api/auth/register/request-otp",
            json={"full_name": "Alex Duplicate", "contact": test_email},
        )
        assert dup_reg.status_code == 409

        # Logout revokes session & clears cookie
        lo = client.post("/api/auth/logout")
        assert lo.status_code == 200 and lo.json()["logged_out"] is True
        me_after_lo = client.get("/api/auth/me").json()
        assert me_after_lo["authenticated"] is False

        # 24b. Phone number registration & OTP login!
        reg_p = client.post(
            "/api/auth/register/request-otp",
            json={"full_name": "Samira Patel", "contact": test_phone, "role": "Data Modeler"},
        )
        assert reg_p.status_code == 200, reg_p.text
        reg_p_data = reg_p.json()
        assert reg_p_data["channel"] == "phone" and reg_p_data["dev_otp_preview"]
        ok_p = client.post(
            "/api/auth/verify-otp",
            json={"challenge_id": reg_p_data["challenge_id"], "contact": test_phone, "code": reg_p_data["dev_otp_preview"]},
        )
        assert ok_p.status_code == 200 and ok_p.json()["user"]["phone"] == test_phone
        client.post("/api/auth/logout")

        # Cleanup temporary test user accounts & OTP challenges
        from app.database import SessionLocal
        from app.models import OtpChallenge, UserAccount
        with SessionLocal() as _db:
            _db.query(UserAccount).filter(UserAccount.email == test_email).delete()
            _db.query(UserAccount).filter(UserAccount.phone == test_phone).delete()
            _db.query(OtpChallenge).filter(OtpChallenge.contact.in_([test_email, test_phone])).delete()
            _db.commit()

        print("[PASS] Open-Source Email & Phone OTP Auth (Register, Wrong-OTP 401, HttpOnly Session, Duplicate 409, Phone SMS OTP & Logout)")
        os.environ["ALLOW_LOCAL_DEV_AUTH"] = "true"

        # Clean up temporary test projects so seeded workspace stays spotless
        for tid in (spid, mcp_pid, new_p["id"], xml_proj["id"], dbx_pid, bq_pid, cloned_bq_pid, cloned_sf_pid):
            client.delete(f"/api/projects/{tid}")
        print("\nALL 24 END-TO-END BACKEND VERIFICATION SUITES PASSED!")

    engine.dispose()
    _SMOKE_TMP_DIR.cleanup()


if __name__ == "__main__":
    run_all_tests()
