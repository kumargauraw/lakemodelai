import json
import re
import secrets
import uuid
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app.auth import require_admin, require_user
from app.database import get_db
from app.models import (
    ColumnMapping,
    Entity,
    MetricView,
    ModelReview,
    ModelVersionSnapshot,
    Project,
    Relationship,
)
from app.routers.ai_modeling import _apply_prompt_layer_exclusions, _entity_to_dict
from app.routers.projects import (
    _clone_project_for_platform,
    _compute_project_compliance,
    _serialize_reviews,
    _slugify,
    serialize_entity,
)
from app.seed import get_or_create_settings, persist_generated_medallion
from app.services.co_architect_editor import (
    _standardize_operations,
    apply_surgical_model_edits,
    describe_operations,
    plan_surgical_model_edits,
    validate_operations_datatypes,
)
from app.services.platform_types import (
    PLATFORM_METADATA,
    audit_project_datatypes,
    normalize_platform,
    translate_datatype,
)
from app.services.complete_compare import compute_model_diff, project_to_snapshot_dict
from app.services.databricks_ddl import generate_project_ddl_bundle
from app.services.llm_orchestrator import generate_medallion_with_ai
from app.services.multi_dialect import (
    generate_dbml,
    generate_dbt_schema_yml,
    generate_lakeflow_dlt_sql,
    generate_mermaid_erd,
    generate_multi_dialect_ddl,
    generate_odcs_yaml,
)
from app.services.naming_engine import (
    ensure_complete_standards,
    lint_entity,
    standardize_column_name,
    standardize_table_name,
)
from app.services.realtime_hub import realtime_hub
from app.services.schema_inferrer import (
    infer_bronze_from_csv,
    infer_bronze_from_json,
    infer_bronze_from_spreadsheet_spec,
    infer_bronze_from_sql_ddl,
    infer_bronze_from_xml,
)

router = APIRouter(prefix="/api/mcp", tags=["mcp"])

MCP_GOVERNANCE_INSTRUCTIONS = (
    "You are connected to LakeModel AI, an enterprise Databricks Unity Catalog & Medallion data modeling repository. "
    "IDE-FIRST LLM POLICY (ZERO SERVER LLM COST BY DEFAULT): "
    "You (the IDE/Codex/Copilot/Claude agent) already have a frontier LLM—do NOT burn LakeModel AI's external BYO-LLM credits! "
    "Always use YOUR OWN intelligence to design tables, columns, relationships, S2T mappings, and Metric Views, then pass structured `operations` directly to `apply_model_edits` (zero backend LLM calls). "
    "Backend tools (`design_medallion_from_scenario`, `promote_model_layers`, `plan_model_edits`) default to `use_backend_llm=false` (100% deterministic, zero external token cost). "
    "STRICT GOVERNANCE GUARDRAILS ENFORCED SERVER-SIDE: "
    "(1) Always call `get_active_standards_and_rules` before designing or editing models so your design respects corporate Naming Standards, Global Casing, and Medallion Rules. "
    "(2) Never overwrite someone else's model unintentionally—use `create_model` to start a new DRAFT model when modeling a new domain/source, or confirm the target `project_id` first. When the user supplies a sample JSON, XML, CSV, or SQL source payload/file, pass it verbatim to `design_medallion_from_scenario` (with `source_format` set appropriately) so Bronze preserves exact source field names deterministically, then refine with `apply_model_edits` if needed. "
    "(3) Models in `APPROVED` status are IMMUTABLE over MCP; write tools (`design_medallion_from_scenario`, `promote_model_layers`, `apply_model_edits`, `auto_standardize_model`) are blocked on APPROVED models until a human architect creates a new draft revision in the Studio. "
    "(4) For surgical edits, prefer passing structured `operations` directly to `apply_model_edits` (with `dry_run: true` first when previewing complex changes). "
    "(5) Peer architect approval (1 peer for models, 2+ peers for corporate standards) and live Databricks deployments CANNOT be executed via MCP—use `submit_model_for_review` when a DRAFT model is ready for human peer review. "
    "(6) STRICT PLATFORM PHYSICAL DATATYPES: Every model has a `target_platform` (databricks, snowflake, bigquery, iceberg, or postgres). `apply_model_edits` strictly blocks invalid native datatypes for the model's platform and returns exact suggested replacements; use `retarget_model_platform` to convert or clone a model to another platform."
)

MCP_GOVERNANCE_GUARDRAILS = [
    "IDE-First LLM Policy: MCP tools default to `use_backend_llm=false` (zero OpenRouter/BYO-LLM calls) so Codex, Claude Code, Copilot, and Cursor use their own LLM while LakeModel AI enforces deterministic standards & governance.",
    "APPROVED models are strictly read-only over MCP (all mutations blocked server-side until reopened as a new draft revision in Studio).",
    "New models created via `create_model` always start in DRAFT status and unpublished (`is_published=false`).",
    "All generated tables/columns and surgical Co-Architect edits are deterministically validated against the active corporate Naming Standards & Global Casing rules.",
    "Corporate Standards & Modeling Rules are read-only over MCP (changing standards requires a 2+ architect quorum in Studio).",
    "Separation of duties enforced: MCP can submit a DRAFT model for peer review (`DRAFT -> IN_REVIEW`), but cannot approve models or execute live Databricks deployments.",
]

MCP_TOOLS = [
    # --- Read & Context ---
    {
        "name": "list_models",
        "description": "List all Databricks Medallion data modeling projects in the centralized LakeModel AI repository, including governance status (DRAFT/IN_REVIEW/APPROVED), owner, version, and object counts.",
        "category": "read",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_model_context",
        "description": "Fetch full Bronze/Silver/Gold entities, columns, data types, PK/FK relationships, Unity Catalog Metric Views, S2T transformation mappings, and governance status for a project.",
        "category": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "Project UUID or slug"},
            },
            "required": ["project_id"],
        },
    },
    {
        "name": "get_active_standards_and_rules",
        "description": "Retrieve the currently approved enterprise Naming Standards, Glossary Abbreviations, Global Casing/Separator Styling, Medallion Modeling Rules, and AI Architecture Guardrails (read-only).",
        "category": "governance",
        "inputSchema": {"type": "object", "properties": {}},
    },
    # --- Authoring & AI Medallion Modeler (DRAFT-only) ---
    {
        "name": "create_model",
        "description": "Create a brand-new DRAFT Databricks Medallion data model in the repository (safe default so existing models are never overwritten). Always starts unpublished in DRAFT status.",
        "category": "write_draft",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Human-readable name for the new data model"},
                "domain": {"type": "string", "description": "Business domain / schema area (e.g., payments, retail, logistics)", "default": "enterprise"},
                "target_platform": {"type": "string", "enum": ["databricks", "snowflake", "bigquery", "iceberg", "postgres"], "description": "Target physical platform whose native datatypes will be strictly enforced on this model", "default": "databricks"},
                "description": {"type": "string", "description": "Business purpose and scope of the model", "default": ""},
                "source_summary": {"type": "string", "description": "Source system & ingestion summary", "default": ""},
                "created_by": {"type": "string", "description": "Model owner / architect name", "default": "Priya Nair"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "design_medallion_from_scenario",
        "description": "Run the AI Medallion Modeler on a DRAFT model to generate Bronze Raw, Bronze Hydrate (source-faithful), Silver (company naming standards), Gold Kimball Star Schema, S2T mappings, and UC Metric Views. Honors layer toggles & natural-language exclusions (e.g. 'DO NOT generate Gold'). Blocked on APPROVED models.",
        "category": "write_draft",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "Target DRAFT project UUID or slug (create one first with `create_model` for new models)"},
                "scenario_description": {"type": "string", "description": "Business & ingestion scenario description"},
                "source_system": {"type": "string", "default": "EVENT_HUB_STREAM"},
                "source_format": {"type": "string", "enum": ["JSON", "XML", "SQL", "CSV", "EXCEL_SPEC", "TEXT"], "default": "JSON"},
                "sample_payload": {"type": "string", "description": "Optional sample JSON or XML payload for deterministic Bronze schema inference", "default": ""},
                "target_domain": {"type": "string", "description": "Target domain/schema name", "default": "commerce"},
                "include_bronze_raw": {"type": "boolean", "default": True},
                "include_bronze_hydrate": {"type": "boolean", "default": True},
                "include_silver": {"type": "boolean", "default": True},
                "include_gold": {"type": "boolean", "default": True},
                "include_metric_views": {"type": "boolean", "default": True},
                "replace_existing": {"type": "boolean", "description": "If true, replaces existing tables in the target DRAFT project instead of appending", "default": False},
                "use_backend_llm": {"type": "boolean", "description": "Defaults to false (IDE-First: deterministic engine, zero server LLM cost). Set true only if you explicitly want LakeModel AI's configured BYO-LLM.", "default": False},
            },
            "required": ["project_id", "scenario_description"],
        },
    },
    {
        "name": "promote_model_layers",
        "description": "Progressive Medallion Promotion: generate SILVER (and optionally GOLD) directly from existing BRONZE/BRONZE_HYDRATE tables in a DRAFT model, OR generate GOLD Kimball Star Schema + UC Metric Views from existing SILVER tables—without touching or redoing upstream tables. Defaults to deterministic zero-LLM-cost mode; IDE agents can also author bespoke layers directly via `apply_model_edits`. Blocked on APPROVED models.",
        "category": "write_draft",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "Target DRAFT/IN_REVIEW project UUID or slug"},
                "source_layer": {"type": "string", "enum": ["BRONZE", "SILVER"], "default": "BRONZE"},
                "source_tables": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional list of physical table names to promote (defaults to all tables in source_layer)",
                },
                "include_silver": {"type": "boolean", "default": True},
                "include_gold": {"type": "boolean", "default": False},
                "include_metric_views": {"type": "boolean", "default": False},
                "scenario_description": {"type": "string", "default": ""},
                "use_backend_llm": {"type": "boolean", "description": "Defaults to false (deterministic, zero server LLM cost).", "default": False},
            },
            "required": ["project_id"],
        },
    },
    # --- IDE Co-Architect Surgical Editor ---
    {
        "name": "plan_model_edits",
        "description": "Deterministic Dry-Run Preview from plain-English feedback (zero server LLM cost by default). Prefer composing structured `operations` directly with your own IDE LLM and passing them to `apply_model_edits`.",
        "category": "co_architect",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "Project UUID or slug"},
                "prompt": {"type": "string", "description": "Natural-language modification request"},
                "use_backend_llm": {"type": "boolean", "description": "Defaults to false (zero server LLM cost).", "default": False},
            },
            "required": ["project_id", "prompt"],
        },
    },
    {
        "name": "apply_model_edits",
        "description": (
            "PREFERRED IDE CO-ARCHITECT TOOL (ZERO SERVER LLM COST): Atomically author or surgically edit a DRAFT/IN_REVIEW model using YOUR OWN IDE LLM by passing structured `operations`. "
            "Supported op schemas: "
            "(1) add_entity: {op:'add_entity', entity:{layer:'BRONZE_RAW|BRONZE|BRONZE_HYDRATE|SILVER|GOLD', table_kind:'TABLE|DIM|FACT', physical_name, logical_name, catalog_name, schema_name, description, scd_type:'NONE|SCD1|SCD2', columns:[{physical_name, logical_name, data_type, nullable, is_pk, is_fk, is_pii, description}]}} "
            "(2) update_entity: {op:'update_entity', table, layer?, updates:{physical_name?, logical_name?, description?, scd_type?, table_kind?}} "
            "(3) remove_entity: {op:'remove_entity', table, layer?} "
            "(4) add_column: {op:'add_column', table, layer?, column:{physical_name, logical_name?, data_type, nullable?, is_pk?, is_fk?, is_pii?, description?}} "
            "(5) update_column: {op:'update_column', table, layer?, column_name, updates:{physical_name?, logical_name?, data_type?, nullable?, is_pk?, is_fk?, is_pii?, description?}} "
            "(6) remove_column: {op:'remove_column', table, layer?, column_name} "
            "(7) add_relationship: {op:'add_relationship', parent_table, parent_column, child_table, child_column, cardinality?:'1:N', rely?:true} "
            "(8) remove_relationship: {op:'remove_relationship', parent_table, child_table} "
            "(9) add_mapping: {op:'add_mapping', mapping_stage:'RAW_TO_HYDRATE|BRONZE_TO_SILVER|SILVER_TO_GOLD', source_table, source_column, target_table, target_column, transformation_rule?, dq_rule?, notes?} "
            "(10) add_metric_view: {op:'add_metric_view', metric_view:{physical_name, logical_name?, catalog_name?, schema_name?, source_table, description?, dimensions:[{name,expr,comment?}], measures:[{name,expr,comment?}], joins?:[], filters?:[]}}. "
            "All operations are deterministically checked against corporate Naming Standards & Global Casing and strictly blocked on APPROVED models."
        ),
        "category": "co_architect",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "Target DRAFT/IN_REVIEW project UUID or slug"},
                "operations": {
                    "type": "array",
                    "description": "PREFERRED: Structured atomic operations composed by the IDE's own LLM (zero backend LLM cost).",
                    "items": {"type": "object"},
                },
                "prompt": {
                    "type": "string",
                    "description": "Optional fallback plain-English instruction if `operations` is omitted.",
                },
                "dry_run": {
                    "type": "boolean",
                    "description": "If true, validates and previews operations without writing to the database.",
                    "default": False,
                },
                "use_backend_llm": {
                    "type": "boolean",
                    "description": "Only applies when `prompt` is used instead of `operations`. Defaults to false (zero server LLM cost).",
                    "default": False,
                },
            },
            "required": ["project_id"],
        },
    },
    # --- Standards Linting & Auto-Standardization ---
    {
        "name": "lint_naming_standards",
        "description": "Validate all Silver & Gold tables/columns in a project against active corporate Naming Standards & Global Styling rules while keeping Bronze source-faithful.",
        "category": "governance",
        "inputSchema": {
            "type": "object",
            "properties": {"project_id": {"type": "string", "description": "Project UUID or slug"}},
            "required": ["project_id"],
        },
    },
    {
        "name": "auto_standardize_model",
        "description": "Deterministically apply active corporate Global Casing, Word Separators, Glossary Abbreviations, and Delta Lake types across a DRAFT/IN_REVIEW model. Blocked on APPROVED models.",
        "category": "write_draft",
        "inputSchema": {
            "type": "object",
            "properties": {"project_id": {"type": "string", "description": "Target DRAFT/IN_REVIEW project UUID or slug"}},
            "required": ["project_id"],
        },
    },
    # --- Governance Workflow & Databricks DDL ---
    {
        "name": "get_model_governance_status",
        "description": "Inspect a model's governance lifecycle status (DRAFT / IN_REVIEW / APPROVED), owner, version tag, naming compliance score, deploy/publish lock state, and peer-review audit log.",
        "category": "governance",
        "inputSchema": {
            "type": "object",
            "properties": {"project_id": {"type": "string", "description": "Project UUID or slug"}},
            "required": ["project_id"],
        },
    },
    {
        "name": "submit_model_for_review",
        "description": "Submit a non-empty DRAFT model for human peer architect review (DRAFT -> IN_REVIEW). Note: Peer approval itself requires a human peer architect in the Studio (separation of duties).",
        "category": "governance",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "Project UUID or slug"},
                "submitted_by": {"type": "string", "description": "Model owner submitting for review (defaults to project owner)"},
                "comment": {"type": "string", "description": "Summary of changes for the reviewing peer architect", "default": "Submitted for peer architect review via IDE MCP."},
            },
            "required": ["project_id"],
        },
    },
    {
        "name": "generate_databricks_ddl",
        "description": "Generate sqlglot-validated multi-platform DDL (Databricks Unity Catalog Delta Lake, Snowflake, BigQuery, Apache Iceberg, or PostgreSQL) and Metric Views for dev/qa/preprod/prod.",
        "category": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "Project UUID or slug"},
                "dialect": {"type": "string", "enum": ["databricks", "snowflake", "bigquery", "iceberg", "postgres"], "default": "databricks"},
                "target_env": {"type": "string", "enum": ["dev", "qa", "preprod", "prod"], "default": "dev"},
                "layers": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["BRONZE_RAW", "BRONZE", "BRONZE_HYDRATE", "SILVER", "GOLD"]},
                    "description": "Optional list of Medallion layers to include (defaults to all layers)",
                },
                "include_metric_views": {"type": "boolean", "default": True},
            },
            "required": ["project_id"],
        },
    },
    {
        "name": "compare_model_versions",
        "description": "Erwin-style Complete Compare: structurally diffs a baseline version snapshot against the current workspace (or another snapshot), flags breaking changes, and outputs dialect-aware ALTER TABLE migration SQL.",
        "category": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "Project UUID or slug"},
                "base_snapshot_id": {"type": "string", "description": "Optional baseline snapshot UUID (defaults to latest saved snapshot)"},
                "dialect": {"type": "string", "enum": ["databricks", "snowflake", "bigquery", "iceberg", "postgres"], "default": "databricks"},
                "target_env": {"type": "string", "enum": ["dev", "qa", "preprod", "prod"], "default": "dev"},
            },
            "required": ["project_id"],
        },
    },
    {
        "name": "export_model_artifacts",
        "description": "Export a data model into modern data stack code artifacts: DBML, Open Data Contract Standard (ODCS v3 YAML), dbt schema.yml with model contracts, Mermaid ERD, or Databricks Lakeflow Declarative Pipelines (DLT SQL).",
        "category": "read",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "Project UUID or slug"},
                "format": {"type": "string", "enum": ["dbml", "odcs", "dbt", "mermaid", "lakeflow_dlt"], "default": "dbml"},
                "target_env": {"type": "string", "enum": ["dev", "qa", "preprod", "prod"], "default": "dev"},
            },
            "required": ["project_id", "format"],
        },
    },
    {
        "name": "retarget_model_platform",
        "description": "Erwin-style 'Change Target Platform': preview (`dry_run: true`), convert in-place (`mode: 'in_place'` on DRAFT models), or clone (`mode: 'clone'`, safe on APPROVED models) a physical model to Databricks, Snowflake, BigQuery, Apache Iceberg, or PostgreSQL—translating every column to its optimal native datatype.",
        "category": "write_draft",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "Source project UUID or slug"},
                "target_platform": {"type": "string", "enum": ["databricks", "snowflake", "bigquery", "iceberg", "postgres"]},
                "mode": {"type": "string", "enum": ["in_place", "clone"], "default": "clone"},
                "new_model_name": {"type": "string", "description": "Optional name when mode='clone'", "default": ""},
                "dry_run": {"type": "boolean", "description": "Preview datatype conversion diff without mutating anything", "default": False},
            },
            "required": ["project_id", "target_platform"],
        },
    },
]


def _find_project(db: Session, ref: str) -> Project | None:
    if not ref:
        return None
    return db.query(Project).filter((Project.id == ref) | (Project.slug == ref)).first()


def _tool_ok(rpc_id: Any, payload: Any) -> dict[str, Any]:
    text = payload if isinstance(payload, str) else json.dumps(payload, indent=2, default=str)
    return {
        "jsonrpc": "2.0",
        "id": rpc_id,
        "result": {"content": [{"type": "text", "text": text}], "isError": False},
    }


def _tool_error(rpc_id: Any, message: str, code: str = "GOVERNANCE_BLOCKED") -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": rpc_id,
        "result": {
            "content": [{"type": "text", "text": json.dumps({"error": code, "message": message}, indent=2)}],
            "isError": True,
        },
    }


def _assert_mutable_draft(proj: Project) -> str | None:
    """Returns a governance refusal message if the model is locked (APPROVED)."""
    if proj.status == "APPROVED":
        return (
            f"GOVERNANCE LOCK: Model '{proj.name}' ({proj.version_tag}) is APPROVED and immutable via MCP. "
            "To preserve peer-reviewed production integrity, either (a) ask an architect to click "
            "'APPROVED · Review -> Create New Draft Revision' in LakeModel AI Studio, or (b) call `create_model` "
            "to design a new DRAFT model."
        )
    return None


def _get_or_create_mcp_token(db: Session) -> str:
    ws = get_or_create_settings(db)
    tok = (ws.mcp_connector_token or "").strip()
    if not tok:
        tok = secrets.token_hex(16)
        ws.mcp_connector_token = tok
        db.commit()
        db.refresh(ws)
    return tok


def _verify_mcp_token(token: str, db: Session) -> None:
    expected = _get_or_create_mcp_token(db)
    if not token or not secrets.compare_digest(token.strip(), expected):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing MCP connector token.",
            headers={"WWW-Authenticate": "Bearer"},
        )


def _verify_mcp_bearer(request: Request, db: Session) -> None:
    """Requires Authorization: Bearer <mcp_connector_token> on /api/mcp for every method."""
    auth_hdr = (request.headers.get("authorization") or "").strip()
    if not auth_hdr.lower().startswith("bearer "):
        raise HTTPException(
            status_code=401,
            detail="Missing Authorization: Bearer <token> header for MCP endpoint.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = auth_hdr[7:].strip()
    _verify_mcp_token(token, db)


def _build_mcp_config_payload(request: Request, db: Session) -> dict[str, Any]:
    from app.config import settings as app_settings

    explicit_base = (app_settings.public_mcp_base_url or "").strip().rstrip("/")
    fwd_host = request.headers.get("x-forwarded-host")
    fwd_proto = request.headers.get("x-forwarded-proto") or "https"
    if explicit_base:
        base = explicit_base
    elif fwd_host:
        base = f"{fwd_proto}://{fwd_host}".rstrip("/")
    else:
        base = str(request.base_url).rstrip("/")
    endpoint = f"{base}/api/mcp"
    token = _get_or_create_mcp_token(db)
    chatgpt_endpoint = f"{base}/api/mcp/c/{token}"
    auth_headers = {"Authorization": f"Bearer {token}"}
    return {
        "endpoint": endpoint,
        "chatgpt_endpoint": chatgpt_endpoint,
        "auth_scheme": "Authorization: Bearer <token> (or private /api/mcp/c/<token> URL for ChatGPT)",
        "protocol": "MCP Streamable HTTP (JSON-RPC 2.0)",
        "server_version": "2.2.0",
        "tools_count": len(MCP_TOOLS),
        "tools": MCP_TOOLS,
        "guardrails": MCP_GOVERNANCE_GUARDRAILS,
        "snippets": {
            "claude_code_antigravity": {
                "mcpServers": {
                    "lakemodel-ai": {
                        "type": "http",
                        "url": endpoint,
                        "headers": auth_headers,
                    }
                }
            },
            "vscode_copilot": {
                "servers": {
                    "lakemodel-ai": {
                        "type": "http",
                        "url": endpoint,
                        "headers": auth_headers,
                    }
                }
            },
            "cursor": {
                "mcpServers": {
                    "lakemodel-ai": {
                        "url": endpoint,
                        "headers": auth_headers,
                    }
                }
            },
            "chatgpt_connector": {
                "name": "LakeModel AI (Multi-Platform Data Modeler)",
                "mcp_server_url": chatgpt_endpoint,
                "transport": "Streamable HTTP (JSON-RPC 2.0)",
                "authentication": "No authentication (protected by private secret URL token)",
                "setup_hint": "In ChatGPT -> Add custom MCP server, paste mcp_server_url above and leave Authentication set to 'No authentication'. For Claude Code, Antigravity, Cursor, and VS Code, use the Bearer header snippets above.",
            },
        },
    }


@router.get("/config", dependencies=[Depends(require_user)])
def get_mcp_client_snippets(request: Request, db: Session = Depends(get_db)):
    """Returns ready-to-paste MCP client JSON configs (requires signed-in user)."""
    return _build_mcp_config_payload(request, db)


@router.post("/rotate-token", dependencies=[Depends(require_admin)])
def rotate_mcp_connector_token(request: Request, db: Session = Depends(get_db)):
    """Immediately replaces the MCP connector token; the previous token stops working at once."""
    ws = get_or_create_settings(db)
    ws.mcp_connector_token = secrets.token_urlsafe(32)
    db.commit()
    db.refresh(ws)
    payload = _build_mcp_config_payload(request, db)
    payload["rotated"] = True
    return payload


@router.get("")
@router.get("/")
def mcp_get_not_allowed(request: Request, db: Session = Depends(get_db)):
    """Requires valid Bearer token, then returns 405 per MCP Streamable HTTP spec."""
    _verify_mcp_bearer(request, db)
    return Response(status_code=405, headers={"Allow": "POST, DELETE, OPTIONS"})


@router.delete("")
@router.delete("/")
def mcp_delete_session(request: Request, db: Session = Depends(get_db)):
    _verify_mcp_bearer(request, db)
    return Response(status_code=204)


@router.get("/c/{token}")
def mcp_secret_get(token: str, db: Session = Depends(get_db)):
    _verify_mcp_token(token, db)
    return Response(status_code=405, headers={"Allow": "POST, DELETE, OPTIONS"})


@router.delete("/c/{token}")
def mcp_secret_delete(token: str, db: Session = Depends(get_db)):
    _verify_mcp_token(token, db)
    return Response(status_code=204)


@router.post("/c/{token}")
async def mcp_secret_jsonrpc_endpoint(token: str, request: Request, db: Session = Depends(get_db)):
    _verify_mcp_token(token, db)
    return await _dispatch_mcp_request(request, db)


@router.post("")
@router.post("/")
async def mcp_jsonrpc_endpoint(request: Request, db: Session = Depends(get_db)):
    _verify_mcp_bearer(request, db)
    return await _dispatch_mcp_request(request, db)


async def _dispatch_mcp_request(request: Request, db: Session):
    raw_body = await request.json()
    if isinstance(raw_body, list):
        responses = []
        for item in raw_body:
            res = await _handle_single_rpc(item, request, db)
            if isinstance(res, Response):
                continue
            responses.append(res)
        if not responses:
            return Response(status_code=202)
        return JSONResponse(content=responses)
    return await _handle_single_rpc(raw_body, request, db)


async def _handle_single_rpc(body: dict[str, Any], request: Request, db: Session):
    rpc_id = body.get("id")
    method = body.get("method", "")
    params = body.get("params") or {}

    # Standard MCP notification handling (no response body required, return 202 Accepted)
    if method.startswith("notifications/"):
        return Response(status_code=202)

    if method == "ping":
        return {"jsonrpc": "2.0", "id": rpc_id, "result": {}}

    if method == "initialize":
        requested_ver = str(params.get("protocolVersion") or "2025-03-26").strip()
        supported_ver = requested_ver if re.match(r"^\d{4}-\d{2}-\d{2}$", requested_ver) else "2025-03-26"
        session_id = request.headers.get("mcp-session-id") or str(uuid.uuid4())
        return JSONResponse(
            content={
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {
                    "protocolVersion": supported_ver,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"listChanged": False},
                        "prompts": {"listChanged": False},
                    },
                    "serverInfo": {"name": "lakemodel-ai-mcp", "version": "2.1.0"},
                    "instructions": MCP_GOVERNANCE_INSTRUCTIONS,
                },
            },
            headers={
                "Mcp-Session-Id": session_id,
                "Access-Control-Expose-Headers": "Mcp-Session-Id",
            },
        )

    if method == "prompts/list":
        return {"jsonrpc": "2.0", "id": rpc_id, "result": {"prompts": []}}

    if method == "resources/templates/list":
        return {"jsonrpc": "2.0", "id": rpc_id, "result": {"resourceTemplates": []}}

    if method == "tools/list":
        # Return MCP spec-compliant tool definitions (name, description, inputSchema)
        spec_tools = [
            {
                "name": t["name"],
                "description": t["description"],
                "inputSchema": t["inputSchema"],
            }
            for t in MCP_TOOLS
        ]
        return {"jsonrpc": "2.0", "id": rpc_id, "result": {"tools": spec_tools}}

    if method == "resources/list":
        projects = db.query(Project).order_by(Project.updated_at.desc()).all()
        resources = [
            {
                "uri": f"lakemodel://projects/{p.slug}",
                "name": f"{p.name} [{p.status}]",
                "description": f"Databricks Medallion model ({p.status} · {p.version_tag} · {len(p.entities)} tables, {len(p.mappings)} S2T mappings)",
                "mimeType": "application/json",
            }
            for p in projects
        ]
        resources.append(
            {
                "uri": "lakemodel://standards/active",
                "name": "Active Corporate Naming Standards & Modeling Rules",
                "description": "Approved enterprise glossary abbreviations, global casing/separator rules, and Databricks medallion guardrails.",
                "mimeType": "application/json",
            }
        )
        return {"jsonrpc": "2.0", "id": rpc_id, "result": {"resources": resources}}

    if method == "resources/read":
        uri = params.get("uri", "")
        if uri == "lakemodel://standards/active":
            ws = get_or_create_settings(db)
            active = ensure_complete_standards(json.loads(ws.naming_standards_json or "{}"))
            payload = {
                "active_version": ws.standards_version or "v2.0",
                "min_approvals_required": max(2, ws.standards_min_approvals or 2),
                "standards": active,
            }
            return {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(payload, indent=2)}]},
            }

        slug = uri.rsplit("/", 1)[-1]
        proj = _find_project(db, slug)
        if not proj:
            return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32602, "message": "Project resource not found"}}
        payload = {
            "id": proj.id,
            "slug": proj.slug,
            "project": proj.name,
            "domain": proj.domain,
            "status": proj.status,
            "version_tag": proj.version_tag,
            "owner": proj.created_by,
            "entities": [serialize_entity(e).model_dump() for e in proj.entities],
        }
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(payload, indent=2)}]},
        }

    if method == "tools/call":
        tool_name = params.get("name")
        args = params.get("arguments") or {}

        # 1. list_models
        if tool_name == "list_models":
            projects = db.query(Project).order_by(Project.updated_at.desc()).all()
            data = [
                {
                    "id": p.id,
                    "slug": p.slug,
                    "name": p.name,
                    "domain": p.domain,
                    "status": p.status,
                    "version_tag": p.version_tag,
                    "owner": p.created_by,
                    "is_published": p.is_published,
                    "mutable_via_mcp": p.status != "APPROVED",
                    "entities": len(p.entities),
                    "relationships": len(p.relationships),
                    "mappings": len(p.mappings),
                    "metric_views": len(p.metric_views),
                }
                for p in projects
            ]
            return _tool_ok(rpc_id, data)

        # 2. get_model_context
        if tool_name == "get_model_context":
            proj = _find_project(db, args.get("project_id", ""))
            if not proj:
                return _tool_error(rpc_id, f"Project '{args.get('project_id', '')}' not found.", "NOT_FOUND")
            ent_name_by_id = {e.id: e.physical_name for e in proj.entities}
            plat = normalize_platform(proj.target_platform)
            ctx = {
                "id": proj.id,
                "slug": proj.slug,
                "project": proj.name,
                "domain": proj.domain,
                "target_platform": plat,
                "platform_label": PLATFORM_METADATA[plat]["label"],
                "platform_common_types": PLATFORM_METADATA[plat]["common_types"],
                "description": proj.description,
                "status": proj.status,
                "version_tag": proj.version_tag,
                "owner": proj.created_by,
                "mutable_via_mcp": proj.status != "APPROVED",
                "entities": [serialize_entity(e).model_dump() for e in proj.entities],
                "relationships": [
                    {
                        "name": r.name,
                        "parent_table": ent_name_by_id.get(r.parent_entity_id, r.parent_entity_id),
                        "parent_column": r.parent_column,
                        "child_table": ent_name_by_id.get(r.child_entity_id, r.child_entity_id),
                        "child_column": r.child_column,
                        "cardinality": r.cardinality,
                        "rely": r.rely,
                    }
                    for r in proj.relationships
                ],
                "metric_views": [
                    {
                        "physical_name": mv.physical_name,
                        "logical_name": mv.logical_name,
                        "catalog_name": mv.catalog_name,
                        "schema_name": mv.schema_name,
                        "dimensions": json.loads(mv.dimensions_json or "[]"),
                        "measures": json.loads(mv.measures_json or "[]"),
                    }
                    for mv in proj.metric_views
                ],
                "mappings": [
                    {
                        "stage": m.mapping_stage,
                        "source_table": ent_name_by_id.get(m.source_entity_id, ""),
                        "source_col": m.source_column_name,
                        "target_table": ent_name_by_id.get(m.target_entity_id, ""),
                        "target_col": m.target_column_name,
                        "rule": m.transformation_rule,
                        "dq_rule": m.dq_rule,
                    }
                    for m in proj.mappings
                ],
            }
            return _tool_ok(rpc_id, ctx)

        # 3. get_active_standards_and_rules
        if tool_name == "get_active_standards_and_rules":
            ws = get_or_create_settings(db)
            active = ensure_complete_standards(json.loads(ws.naming_standards_json or "{}"))
            out = {
                "active_version": ws.standards_version or "v2.0",
                "min_approvals_required": max(2, ws.standards_min_approvals or 2),
                "read_only_notice": "Enterprise standards can only be changed via a 2+ architect quorum in LakeModel AI Studio.",
                "standards": active,
            }
            return _tool_ok(rpc_id, out)

        # 4. create_model (Safe brand-new DRAFT model)
        if tool_name == "create_model":
            name = (args.get("name") or "").strip()
            if not name:
                return _tool_error(rpc_id, "Parameter 'name' is required to create a new model.", "INVALID_ARGUMENT")
            base_slug = _slugify(name)
            slug = base_slug
            counter = 1
            while db.query(Project).filter((Project.slug == slug) | (Project.published_slug == slug)).first():
                counter += 1
                slug = f"{base_slug}-{counter}"

            plat = normalize_platform(args.get("target_platform"))
            proj = Project(
                name=name,
                slug=slug,
                published_slug=slug,
                domain=(args.get("domain") or "enterprise").strip() or "enterprise",
                target_platform=plat,
                description=(args.get("description") or "").strip(),
                source_summary=(args.get("source_summary") or "").strip(),
                created_by=(args.get("created_by") or "Priya Nair").strip() or "Priya Nair",
                status="DRAFT",
                version_tag="v1.0.0",
                is_published=False,
            )
            db.add(proj)
            db.commit()
            db.refresh(proj)
            return _tool_ok(
                rpc_id,
                {
                    "created": True,
                    "project_id": proj.id,
                    "slug": proj.slug,
                    "name": proj.name,
                    "domain": proj.domain,
                    "target_platform": plat,
                    "platform_label": PLATFORM_METADATA[plat]["label"],
                    "allowed_common_types": PLATFORM_METADATA[plat]["common_types"],
                    "status": proj.status,
                    "version_tag": proj.version_tag,
                    "owner": proj.created_by,
                    "is_published": proj.is_published,
                    "next_steps": [
                        "Call `design_medallion_from_scenario` to generate Bronze/Silver/Gold layers from a scenario or sample payload.",
                        "Or call `apply_model_edits` to build tables, columns, and PK/FK links surgically.",
                    ],
                },
            )

        # 5. design_medallion_from_scenario (DRAFT-only + layer flags + prompt exclusions + standards enforced)
        if tool_name == "design_medallion_from_scenario":
            proj = _find_project(db, args.get("project_id", ""))
            if not proj:
                return _tool_error(rpc_id, f"Project '{args.get('project_id', '')}' not found. Call `create_model` first.", "NOT_FOUND")
            lock_msg = _assert_mutable_draft(proj)
            if lock_msg:
                return _tool_error(rpc_id, lock_msg, "APPROVED_MODEL_LOCKED")

            ws = get_or_create_settings(db)
            stds = ensure_complete_standards(json.loads(ws.naming_standards_json or "{}"))
            env = ws.databricks_default_env or "dev"
            bronze_cat = stds.get("catalog_templates", {}).get("BRONZE_RAW", "{env}_bronze").format(env=env)
            scenario = args.get("scenario_description", "")
            domain = (args.get("target_domain") or proj.domain or "commerce").strip()
            src_sys = (args.get("source_system") or "EVENT_HUB_STREAM").strip()
            sample = args.get("sample_payload") or ""

            inc_raw, inc_hyd, inc_silver, inc_gold, inc_mv = _apply_prompt_layer_exclusions(
                scenario,
                bool(args.get("include_bronze_raw", True)),
                bool(args.get("include_bronze_hydrate", True)),
                bool(args.get("include_silver", True)),
                bool(args.get("include_gold", True)),
                bool(args.get("include_metric_views", True)),
            )

            if bool(args.get("replace_existing", False)):
                db.query(ColumnMapping).filter(ColumnMapping.project_id == proj.id).delete()
                db.query(Relationship).filter(Relationship.project_id == proj.id).delete()
                db.query(MetricView).filter(MetricView.project_id == proj.id).delete()
                db.query(Entity).filter(Entity.project_id == proj.id).delete()
                db.commit()
                db.refresh(proj)

            bronze_raw = None
            bronze_hydrates = []
            raw_maps = []
            source_rels = []
            root_name = f"{src_sys.lower().replace(' ', '_')}_{domain.lower()}"
            fmt = str(args.get("source_format", "JSON")).upper()
            if sample.strip():
                try:
                    if fmt in ("SQL", "SQL_DDL"):
                        inf = infer_bronze_from_sql_ddl(sample, src_sys, bronze_cat, domain, stds)
                        bronze_raw = None
                        bronze_hydrates = inf["bronze_hydrate"] if inc_hyd else []
                        source_rels = inf.get("relationships", []) if inc_hyd else []
                    elif fmt == "CSV":
                        inf = infer_bronze_from_csv(sample, src_sys, root_name, bronze_cat, domain, stds)
                        bronze_raw = None
                        bronze_hydrates = inf["bronze_hydrate"] if inc_hyd else []
                    elif fmt in ("EXCEL_SPEC", "SPREADSHEET_SPEC", "CSV_SPEC"):
                        inf = infer_bronze_from_spreadsheet_spec(
                            sample.encode("utf-8"), f"{root_name}.csv", src_sys, bronze_cat, domain, stds
                        )
                        bronze_raw = None
                        bronze_hydrates = inf["bronze_hydrate"] if inc_hyd else []
                    elif fmt == "XML" or sample.strip().startswith("<"):
                        inf = infer_bronze_from_xml(sample, src_sys, root_name, bronze_cat, domain, stds)
                        bronze_raw = inf["bronze_raw"] if inc_raw else None
                        bronze_hydrates = inf["bronze_hydrate"] if inc_hyd else []
                        raw_maps = inf["mappings"] if (inc_raw and inc_hyd) else []
                    else:
                        inf = infer_bronze_from_json(sample, src_sys, root_name, bronze_cat, domain, stds)
                        bronze_raw = inf["bronze_raw"] if inc_raw else None
                        bronze_hydrates = inf["bronze_hydrate"] if inc_hyd else []
                        raw_maps = inf["mappings"] if (inc_raw and inc_hyd) else []
                except Exception as exc:
                    return _tool_error(rpc_id, f"Failed to parse sample payload: {exc}", "PAYLOAD_PARSE_ERROR")

            use_backend_llm = bool(args.get("use_backend_llm", False))
            sg, engine, llm_warning = await generate_medallion_with_ai(
                ws, bronze_hydrates, scenario, domain, env, stds, inc_silver, inc_gold, inc_mv,
                use_llm=use_backend_llm,
            )
            proj.source_summary = scenario
            proj.domain = domain
            counts = persist_generated_medallion(
                db,
                proj,
                bronze_raw,
                bronze_hydrates,
                sg.get("silver_entities", []),
                sg.get("gold_entities", []),
                [*source_rels, *sg.get("relationships", [])],
                [*raw_maps, *sg.get("mappings", [])],
                sg.get("metric_views", []),
            )
            proj.revision = (proj.revision or 1) + 1
            db.commit()
            db.refresh(proj)
            realtime_hub.publish(
                proj.id,
                event_type="model_updated",
                actor="MCP IDE Agent",
                source="mcp",
                summary=f"MCP generated Medallion layers ({counts['entities_created']} tables)",
                revision=proj.revision,
            )
            score = _compute_project_compliance(proj, db)
            return _tool_ok(
                rpc_id,
                {
                    "project_id": proj.id,
                    "status": proj.status,
                    "engine": engine,
                    "warning": llm_warning,
                    "layers_generated": {
                        "bronze_raw": inc_raw,
                        "bronze_hydrate": inc_hyd,
                        "silver": inc_silver,
                        "gold": inc_gold,
                        "metric_views": inc_mv,
                    },
                    "compliance_score": score,
                    "created": counts,
                },
            )

        # 6. promote_model_layers (Progressive Bronze -> Silver or Silver -> Gold on DRAFT models)
        if tool_name == "promote_model_layers":
            proj = _find_project(db, args.get("project_id", ""))
            if not proj:
                return _tool_error(rpc_id, f"Project '{args.get('project_id', '')}' not found.", "NOT_FOUND")
            lock_msg = _assert_mutable_draft(proj)
            if lock_msg:
                return _tool_error(rpc_id, lock_msg, "APPROVED_MODEL_LOCKED")

            ws = get_or_create_settings(db)
            stds = ensure_complete_standards(json.loads(ws.naming_standards_json or "{}"))
            env = ws.databricks_default_env or "dev"
            domain = proj.domain or "commerce"
            src_layer = str(args.get("source_layer", "BRONZE")).strip().upper()
            table_filter = {t.strip().lower() for t in (args.get("source_tables") or []) if t and t.strip()}
            scenario = (args.get("scenario_description") or "").strip() or (
                f"Promote existing {src_layer} tables in '{proj.name}' to downstream Medallion layers."
            )

            use_backend_llm = bool(args.get("use_backend_llm", False))
            if src_layer == "SILVER":
                src_ents = [
                    e for e in proj.entities
                    if e.layer == "SILVER" and (not table_filter or e.physical_name.lower() in table_filter)
                ]
                if not src_ents:
                    return _tool_error(rpc_id, "No existing SILVER tables found to promote to Gold.", "NO_SOURCE_TABLES")
                inc_gold = True
                inc_mv = bool(args.get("include_metric_views", True))
                sg, engine, llm_warning = await generate_medallion_with_ai(
                    ws, [], scenario, domain, env, stds, False, inc_gold, inc_mv,
                    existing_silver_entities=[_entity_to_dict(e) for e in src_ents],
                    use_llm=use_backend_llm,
                )
            else:
                src_ents = [
                    e for e in proj.entities
                    if e.layer in ("BRONZE", "BRONZE_HYDRATE") and (not table_filter or e.physical_name.lower() in table_filter)
                ]
                if not src_ents:
                    return _tool_error(rpc_id, "No existing BRONZE tables found to promote.", "NO_SOURCE_TABLES")
                inc_silver = bool(args.get("include_silver", True))
                inc_gold = bool(args.get("include_gold", False))
                inc_mv = bool(args.get("include_metric_views", False))
                sg, engine, llm_warning = await generate_medallion_with_ai(
                    ws, [_entity_to_dict(e) for e in src_ents], scenario, domain, env, stds, inc_silver, inc_gold, inc_mv,
                    use_llm=use_backend_llm,
                )

            existing_keys = {(e.layer, e.physical_name.lower()) for e in proj.entities}
            new_silvers = [s for s in sg.get("silver_entities", []) if ("SILVER", s.get("physical_name", "").lower()) not in existing_keys]
            new_golds = [g for g in sg.get("gold_entities", []) if ("GOLD", g.get("physical_name", "").lower()) not in existing_keys]
            counts = persist_generated_medallion(
                db, proj, None, [], new_silvers, new_golds,
                sg.get("relationships", []), sg.get("mappings", []), sg.get("metric_views", []),
            )
            proj.revision = (proj.revision or 1) + 1
            db.commit()
            db.refresh(proj)
            realtime_hub.publish(
                proj.id,
                event_type="model_updated",
                actor="MCP IDE Agent",
                source="mcp",
                summary=f"MCP promoted {src_layer} layers ({counts['entities_created']} new tables)",
                revision=proj.revision,
            )
            score = _compute_project_compliance(proj, db)
            return _tool_ok(
                rpc_id,
                {
                    "project_id": proj.id,
                    "promoted_from": [f"{e.layer}: {e.physical_name}" for e in src_ents],
                    "engine": engine,
                    "warning": llm_warning,
                    "compliance_score": score,
                    "created": counts,
                },
            )

        # 7. plan_model_edits (Co-Architect dry-run preview)
        if tool_name == "plan_model_edits":
            proj = _find_project(db, args.get("project_id", ""))
            if not proj:
                return _tool_error(rpc_id, f"Project '{args.get('project_id', '')}' not found.", "NOT_FOUND")
            prompt = (args.get("prompt") or "").strip()
            if not prompt:
                return _tool_error(rpc_id, "Parameter 'prompt' is required.", "INVALID_ARGUMENT")
            ws = get_or_create_settings(db)
            use_backend_llm = bool(args.get("use_backend_llm", False))
            plan = await plan_surgical_model_edits(proj, ws, prompt, use_llm=use_backend_llm)
            plan["project_id"] = proj.id
            plan["project_status"] = proj.status
            plan["mutable_via_mcp"] = proj.status != "APPROVED"
            if proj.status == "APPROVED":
                plan["governance_warning"] = _assert_mutable_draft(proj)
            return _tool_ok(rpc_id, plan)

        # 7. apply_model_edits (Co-Architect surgical executor — DRAFT-only + standards enforced)
        if tool_name == "apply_model_edits":
            proj = _find_project(db, args.get("project_id", ""))
            if not proj:
                return _tool_error(rpc_id, f"Project '{args.get('project_id', '')}' not found.", "NOT_FOUND")

            dry_run = bool(args.get("dry_run", False))
            if not dry_run:
                lock_msg = _assert_mutable_draft(proj)
                if lock_msg:
                    return _tool_error(rpc_id, lock_msg, "APPROVED_MODEL_LOCKED")

            ws = get_or_create_settings(db)
            stds = ensure_complete_standards(json.loads(ws.naming_standards_json or "{}"))
            raw_ops = args.get("operations")
            prompt = (args.get("prompt") or "").strip()
            engine_used = "IDE Direct Operations"
            assistant_msg = ""
            warning = None

            if isinstance(raw_ops, list) and len(raw_ops) > 0:
                ops = _standardize_operations(proj, raw_ops, stds)
                engine_used = "IDE-First Direct Operations (Zero Backend LLM Cost)"
                assistant_msg = f"Validated {len(ops)} surgical operation(s) against corporate Naming Standards."
            elif prompt:
                use_backend_llm = bool(args.get("use_backend_llm", False))
                plan = await plan_surgical_model_edits(proj, ws, prompt, use_llm=use_backend_llm)
                ops = plan.get("operations") or []
                engine_used = plan.get("engine_used", "Co-Architect")
                assistant_msg = plan.get("assistant_message", "")
                warning = plan.get("warning")
            else:
                return _tool_error(
                    rpc_id,
                    "Provide either a non-empty `operations` array or a natural-language `prompt`.",
                    "INVALID_ARGUMENT",
                )

            # Strict Platform Physical Datatype Validation (prevents foreign/invalid types entering the physical model)
            dt_violations = validate_operations_datatypes(proj, ops)
            if dt_violations:
                plat = normalize_platform(proj.target_platform)
                suggestion_lines = [
                    f"- {v['table']}.{v['column']}: '{v['input_type']}' is NOT valid in {v['platform_label']} -> use '{v['suggested_type']}'"
                    for v in dt_violations[:10]
                ]
                return _tool_error(
                    rpc_id,
                    f"Blocked {len(dt_violations)} invalid physical datatype(s) for target platform '{PLATFORM_METADATA[plat]['label']}':\n"
                    + "\n".join(suggestion_lines)
                    + "\nFix the datatype(s) using the suggested native type(s) above, or call `retarget_model_platform` if targeting another DBMS.",
                    "INVALID_PLATFORM_DATATYPE",
                )

            preview = describe_operations(ops)
            if dry_run:
                return _tool_ok(
                    rpc_id,
                    {
                        "dry_run": True,
                        "project_id": proj.id,
                        "project_status": proj.status,
                        "engine_used": engine_used,
                        "assistant_message": assistant_msg,
                        "warning": warning,
                        "operations": ops,
                        "preview": preview,
                    },
                )

            if not ops:
                return _tool_ok(
                    rpc_id,
                    {
                        "applied_count": 0,
                        "applied_log": [],
                        "assistant_message": assistant_msg or "No actionable operations were identified.",
                        "engine_used": engine_used,
                        "warning": warning,
                    },
                )

            res = apply_surgical_model_edits(db, proj, ops)
            proj.revision = (proj.revision or 1) + 1
            db.commit()
            db.refresh(proj)
            realtime_hub.publish(
                proj.id,
                event_type="model_updated",
                actor="MCP IDE Agent",
                source="mcp",
                summary=f"MCP IDE Agent applied {res['applied_count']} surgical edit(s): {', '.join(res['applied_log'][:3])}",
                revision=proj.revision,
            )
            score = _compute_project_compliance(proj, db)
            return _tool_ok(
                rpc_id,
                {
                    "project_id": proj.id,
                    "project_status": proj.status,
                    "engine_used": engine_used,
                    "assistant_message": assistant_msg,
                    "warning": warning,
                    "applied_count": res["applied_count"],
                    "applied_log": res["applied_log"],
                    "compliance_score": score,
                    "entities_now": [
                        {"layer": e.layer, "physical_name": e.physical_name, "columns": len(e.columns)}
                        for e in proj.entities
                    ],
                },
            )

        # 8. lint_naming_standards
        if tool_name == "lint_naming_standards":
            proj = _find_project(db, args.get("project_id", ""))
            if not proj:
                return _tool_error(rpc_id, f"Project '{args.get('project_id', '')}' not found.", "NOT_FOUND")
            ws = get_or_create_settings(db)
            stds = ensure_complete_standards(json.loads(ws.naming_standards_json or "{}"))
            plat = normalize_platform(proj.target_platform)
            reports = [lint_entity(serialize_entity(e).model_dump(), stds, target_platform=plat) for e in proj.entities]
            overall_score = round(sum(r["score"] for r in reports) / len(reports)) if reports else 100
            total_issues = sum(len(r["issues"]) for r in reports)
            return _tool_ok(
                rpc_id,
                {
                    "project_id": proj.id,
                    "target_platform": plat,
                    "standards_version": ws.standards_version or "v2.0",
                    "overall_score": overall_score,
                    "total_issues": total_issues,
                    "entities": reports,
                },
            )

        # 9. auto_standardize_model (DRAFT-only)
        if tool_name == "auto_standardize_model":
            proj = _find_project(db, args.get("project_id", ""))
            if not proj:
                return _tool_error(rpc_id, f"Project '{args.get('project_id', '')}' not found.", "NOT_FOUND")
            lock_msg = _assert_mutable_draft(proj)
            if lock_msg:
                return _tool_error(rpc_id, lock_msg, "APPROVED_MODEL_LOCKED")

            ws = get_or_create_settings(db)
            stds = ensure_complete_standards(json.loads(ws.naming_standards_json or "{}"))
            plat = normalize_platform(proj.target_platform)
            changes = []
            for ent in proj.entities:
                old_tbl = ent.physical_name
                new_tbl = standardize_table_name(old_tbl, ent.layer, ent.table_kind, stds)
                if old_tbl != new_tbl:
                    ent.physical_name = new_tbl
                    changes.append({"type": "table", "from": old_tbl, "to": new_tbl, "layer": ent.layer})
                for col in ent.columns:
                    old_col, old_dt = col.physical_name, col.data_type
                    source_hint = col.logical_name if ent.layer in ("SILVER", "GOLD") and col.logical_name else old_col
                    new_col, new_dt = standardize_column_name(
                        source_hint if ent.layer in ("SILVER", "GOLD") and "_" not in old_col else old_col,
                        ent.layer,
                        stds,
                        old_dt,
                        col.is_pk,
                        ent.table_kind,
                        target_platform=plat,
                    )
                    if old_col != new_col or old_dt != new_dt:
                        col.physical_name = new_col
                        col.data_type = new_dt
                        changes.append(
                            {
                                "type": "column",
                                "table": ent.physical_name,
                                "from": f"{old_col} ({old_dt})",
                                "to": f"{new_col} ({new_dt})",
                            }
                        )
            proj.revision = (proj.revision or 1) + 1
            db.commit()
            db.refresh(proj)
            realtime_hub.publish(
                proj.id,
                event_type="model_updated",
                actor="MCP IDE Agent",
                source="mcp",
                summary=f"MCP auto-standardized {len(changes)} object(s)",
                revision=proj.revision,
            )
            score = _compute_project_compliance(proj, db)
            return _tool_ok(
                rpc_id,
                {
                    "project_id": proj.id,
                    "changes_applied": len(changes),
                    "compliance_score": score,
                    "changes": changes,
                },
            )

        # 10. get_model_governance_status
        if tool_name == "get_model_governance_status":
            proj = _find_project(db, args.get("project_id", ""))
            if not proj:
                return _tool_error(rpc_id, f"Project '{args.get('project_id', '')}' not found.", "NOT_FOUND")
            score = _compute_project_compliance(proj, db)
            gov = _serialize_reviews(proj, score)
            gov["mutable_via_mcp"] = proj.status != "APPROVED"
            gov["deploy_unlocked"] = proj.status == "APPROVED"
            gov["cicd_pack_unlocked"] = proj.status == "APPROVED"
            gov["approval_policy"] = "1 peer architect approval required in Studio (owner cannot self-approve)."
            return _tool_ok(rpc_id, gov)

        # 11. submit_model_for_review (DRAFT -> IN_REVIEW only; cannot approve via MCP)
        if tool_name == "submit_model_for_review":
            proj = _find_project(db, args.get("project_id", ""))
            if not proj:
                return _tool_error(rpc_id, f"Project '{args.get('project_id', '')}' not found.", "NOT_FOUND")
            if proj.status == "APPROVED":
                return _tool_error(
                    rpc_id,
                    f"Model '{proj.name}' is already APPROVED. Reopen as a new draft revision in Studio first.",
                    "ALREADY_APPROVED",
                )
            if len(proj.entities) == 0:
                return _tool_error(
                    rpc_id,
                    "Cannot submit an empty model for review. Add at least one table first.",
                    "EMPTY_MODEL",
                )
            owner = (args.get("submitted_by") or proj.created_by or "Priya Nair").strip()
            comment = (args.get("comment") or "Submitted for peer architect review via IDE MCP.").strip()
            proj.created_by = owner
            proj.status = "IN_REVIEW"
            score = _compute_project_compliance(proj, db)
            db.add(
                ModelReview(
                    project_id=proj.id,
                    action="SUBMITTED",
                    actor_name=owner,
                    actor_role="Model Owner (via MCP)",
                    comment=comment,
                    compliance_score=score,
                )
            )
            db.commit()
            db.refresh(proj)
            realtime_hub.publish(
                proj.id,
                event_type="status_changed",
                actor=owner,
                source="mcp",
                summary=f"MCP submitted {proj.version_tag} for peer architect review",
                revision=proj.revision or 1,
                payload={"status": proj.status},
            )
            gov = _serialize_reviews(proj, score)
            gov["next_step"] = (
                "A human peer architect (different from the owner) must open this model in LakeModel AI Studio "
                "and approve it before Databricks Dev Deploy, CI/CD export, and Business Portal publishing unlock."
            )
            return _tool_ok(rpc_id, gov)

        # 12. generate_databricks_ddl (multi-platform capable)
        if tool_name == "generate_databricks_ddl":
            proj = _find_project(db, args.get("project_id", ""))
            if not proj:
                return _tool_error(rpc_id, f"Project '{args.get('project_id', '')}' not found.", "NOT_FOUND")
            layers = args.get("layers")
            if not isinstance(layers, list) or not layers:
                layers = ["BRONZE_RAW", "BRONZE", "BRONZE_HYDRATE", "SILVER", "GOLD"]
            include_mv = bool(args.get("include_metric_views", True))
            target_env = (args.get("target_env") or "dev").strip().lower()
            dialect = normalize_platform(args.get("dialect") or proj.target_platform or "databricks")
            bundle = generate_multi_dialect_ddl(
                proj,
                dialect=dialect,
                layers=layers,
                include_metric_views=include_mv,
                target_env=target_env,
            )
            gov_banner = (
                f"-- LakeModel AI Governance Status: {proj.status} ({proj.version_tag}) | Dialect: {dialect.upper()} | Owner: {proj.created_by}\n"
                + (
                    "-- APPROVED FOR DEPLOYMENT & CI/CD PROMOTION\n\n"
                    if proj.status == "APPROVED"
                    else "-- PREVIEW ONLY: Model requires peer architect APPROVAL in LakeModel AI Studio before production deployment.\n\n"
                )
            )
            return _tool_ok(rpc_id, gov_banner + bundle["full_script"])

        # 13. compare_model_versions (Erwin-style Complete Compare via MCP)
        if tool_name == "compare_model_versions":
            proj = _find_project(db, args.get("project_id", ""))
            if not proj:
                return _tool_error(rpc_id, f"Project '{args.get('project_id', '')}' not found.", "NOT_FOUND")
            dialect = (args.get("dialect") or "databricks").strip().lower()
            target_env = (args.get("target_env") or "dev").strip().lower()
            base_snap_id = args.get("base_snapshot_id")
            snaps = (
                db.query(ModelVersionSnapshot)
                .filter(ModelVersionSnapshot.project_id == proj.id)
                .order_by(ModelVersionSnapshot.created_at.desc())
                .all()
            )
            base_snap = (
                next((s for s in snaps if s.id == base_snap_id), None)
                if base_snap_id
                else (snaps[0] if snaps else None)
            )
            base_state = (
                json.loads(base_snap.snapshot_json)
                if base_snap
                else {"entities": [], "relationships": [], "mappings": [], "metric_views": []}
            )
            base_label = f"{base_snap.label} (r{base_snap.revision})" if base_snap else "Empty Baseline"
            diff = compute_model_diff(
                base_state=base_state,
                target_state=project_to_snapshot_dict(proj),
                base_label=base_label,
                target_label=f"Current Workspace ({proj.version_tag} · r{proj.revision or 1})",
                dialect=dialect,
                target_env=target_env,
            )
            return _tool_ok(rpc_id, diff)

        # 14. export_model_artifacts (DBML, ODCS v3 YAML, dbt schema.yml, Mermaid ERD, Lakeflow DLT)
        if tool_name == "export_model_artifacts":
            proj = _find_project(db, args.get("project_id", ""))
            if not proj:
                return _tool_error(rpc_id, f"Project '{args.get('project_id', '')}' not found.", "NOT_FOUND")
            fmt = (args.get("format") or "dbml").strip().lower()
            target_env = (args.get("target_env") or "dev").strip().lower()
            if fmt == "dbml":
                out_text = generate_dbml(proj)
            elif fmt == "odcs":
                out_text = generate_odcs_yaml(proj)
            elif fmt == "dbt":
                out_text = generate_dbt_schema_yml(proj)
            elif fmt == "mermaid":
                out_text = generate_mermaid_erd(proj)
            elif fmt == "lakeflow_dlt":
                out_text = generate_lakeflow_dlt_sql(proj, target_env=target_env)
            else:
                return _tool_error(rpc_id, f"Unsupported format '{fmt}'.", "INVALID_ARGUMENT")
            return _tool_ok(rpc_id, out_text)

        # 15. retarget_model_platform (Erwin-style Change Target Platform / Clone for Platform)
        if tool_name == "retarget_model_platform":
            proj = _find_project(db, args.get("project_id", ""))
            if not proj:
                return _tool_error(rpc_id, f"Project '{args.get('project_id', '')}' not found.", "NOT_FOUND")
            target_plat = normalize_platform(args.get("target_platform"))
            mode = (args.get("mode") or "clone").strip().lower()
            dry_run = bool(args.get("dry_run", False))
            audit = audit_project_datatypes(proj, target_plat)

            if dry_run:
                return _tool_ok(
                    rpc_id,
                    {
                        "dry_run": True,
                        "mode": mode,
                        "current_platform": normalize_platform(proj.target_platform),
                        "target_platform": target_plat,
                        "platform_label": PLATFORM_METADATA[target_plat]["label"],
                        "conversions_count": audit["invalid_columns"],
                        "conversions": audit["conversions"],
                    },
                )

            if mode == "clone":
                clone_name = (args.get("new_model_name") or "").strip() or f"{proj.name} ({PLATFORM_METADATA[target_plat]['short_label']})"
                cloned, conversions = _clone_project_for_platform(db, proj, target_plat, clone_name, proj.created_by)
                return _tool_ok(
                    rpc_id,
                    {
                        "mode": "clone",
                        "source_project_id": proj.id,
                        "new_project_id": cloned.id,
                        "new_project_name": cloned.name,
                        "target_platform": target_plat,
                        "conversions_count": len(conversions),
                        "conversions": conversions[:30],
                    },
                )

            lock_msg = _assert_mutable_draft(proj)
            if lock_msg:
                return _tool_error(rpc_id, lock_msg, "APPROVED_MODEL_LOCKED")
            old_plat = normalize_platform(proj.target_platform)
            conversions = []
            for ent in proj.entities:
                for col in ent.columns:
                    mapped, changed, reason = translate_datatype(col.data_type, target_plat)
                    if changed:
                        conversions.append({"table": ent.physical_name, "column": col.physical_name, "from": col.data_type, "to": mapped})
                        col.data_type = mapped
            proj.target_platform = target_plat
            proj.revision = (proj.revision or 1) + 1
            db.commit()
            db.refresh(proj)
            realtime_hub.publish(
                proj.id,
                event_type="model_updated",
                actor="MCP IDE Agent",
                source="mcp",
                summary=f"MCP retargeted physical model {old_plat.upper()} -> {target_plat.upper()} ({len(conversions)} types converted)",
                revision=proj.revision,
            )
            return _tool_ok(
                rpc_id,
                {
                    "mode": "in_place",
                    "project_id": proj.id,
                    "previous_platform": old_plat,
                    "target_platform": target_plat,
                    "conversions_count": len(conversions),
                    "conversions": conversions[:30],
                    "compliance_score": _compute_project_compliance(proj, db),
                },
            )

        return _tool_error(rpc_id, f"Unknown MCP tool: {tool_name}", "UNKNOWN_TOOL")

    return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
