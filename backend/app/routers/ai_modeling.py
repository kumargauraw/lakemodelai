import json
import re
from pathlib import Path
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import ColumnMapping, Entity, MetricView, Project, Relationship
from app.routers.projects import serialize_entity, serialize_project_detail
from app.schemas import AiChatRequest, AiMedallionRequest, CoArchitectApplyRequest, PromoteLayersRequest
from app.seed import get_or_create_settings, persist_generated_medallion
from app.services.co_architect_editor import (
    apply_surgical_model_edits,
    plan_surgical_model_edits,
)
from app.services.realtime_hub import realtime_hub
from app.services.llm_orchestrator import (
    call_configured_llm,
    call_configured_llm_text,
    generate_medallion_with_ai,
)
from app.services.naming_engine import (
    ensure_complete_standards,
    lint_entity,
    split_identifier_tokens,
    standardize_column_name,
    standardize_table_name,
)
from app.services.platform_types import normalize_platform
from app.services.schema_inferrer import (
    infer_bronze_from_csv,
    infer_bronze_from_json,
    infer_bronze_from_parquet_bytes,
    infer_bronze_from_spreadsheet_spec,
    infer_bronze_from_sql_ddl,
    infer_bronze_from_xml,
)

SAMPLE_SQL_DDL = """-- Source ERP Operational Tables (SQL Server / ANSI SQL DDL)
CREATE TABLE dbo.CustomerAccount (
    CustomerId BIGINT NOT NULL PRIMARY KEY,
    AccountNumber VARCHAR(32) NOT NULL,
    FirstName NVARCHAR(80) NOT NULL,
    LastName NVARCHAR(80) NOT NULL,
    EmailAddress NVARCHAR(160),
    PhoneNumber VARCHAR(25),
    PostalCode VARCHAR(15),
    AccountStatus VARCHAR(20) NOT NULL,
    CreatedAt DATETIME2 NOT NULL
);

CREATE TABLE dbo.CustomerInvoice (
    InvoiceId BIGINT NOT NULL PRIMARY KEY,
    CustomerId BIGINT NOT NULL REFERENCES dbo.CustomerAccount(CustomerId),
    InvoiceNumber VARCHAR(40) NOT NULL,
    InvoiceDate DATE NOT NULL,
    DueDate DATE NOT NULL,
    SubtotalAmount DECIMAL(18,2) NOT NULL,
    TaxAmount DECIMAL(18,2) NOT NULL,
    TotalAmount DECIMAL(18,2) NOT NULL,
    CurrencyCode CHAR(3) NOT NULL,
    IsPaid BIT NOT NULL,
    UpdatedAt DATETIME2 NOT NULL
);
"""

SAMPLE_CSV_DATA = """VendorId,VendorName,InvoiceNum,InvoiceDate,DueDate,NetAmount,TaxAmount,TotalAmount,CurrencyCode,IsApproved,ContactEmail,CreatedTimestamp
VND-1001,Apex Industrial Supply,INV-2026-0041,2026-11-12,2026-12-12,14500.00,1196.25,15696.25,USD,true,billing@apexsupply.com,2026-11-12T14:22:10Z
VND-1002,Northstar Freight Logistics,INV-2026-0042,2026-11-13,2026-12-13,8200.50,0.00,8200.50,USD,false,ar@northstarfreight.io,2026-11-13T09:05:44Z
VND-1001,Apex Industrial Supply,INV-2026-0043,2026-11-15,2026-12-15,3210.75,264.89,3475.64,USD,true,,2026-11-15T16:40:00Z
"""

SAMPLE_SPEC_CSV = """Table Name,Column Name,Data Type,Length,Scale,Nullable,PK,PII,Description
PolicyHolder,PolicyHolderId,BIGINT,,,No,Yes,No,Unique policy holder identifier
PolicyHolder,FullName,NVARCHAR,120,,No,No,Yes,Policy holder legal full name
PolicyHolder,DateOfBirth,DATE,,,Yes,No,Yes,Date of birth
PolicyHolder,EmailAddress,VARCHAR,160,,Yes,No,Yes,Primary contact email
PolicyClaim,ClaimId,BIGINT,,,No,Yes,No,Unique insurance claim identifier
PolicyClaim,PolicyHolderId,BIGINT,,,No,No,No,Reference to PolicyHolder
PolicyClaim,ClaimDate,DATE,,,No,No,No,Date claim was filed
PolicyClaim,ClaimAmount,DECIMAL,18,2,No,No,No,Total claimed amount in USD
PolicyClaim,ClaimStatus,VARCHAR,30,,No,No,No,Current workflow status
"""

router = APIRouter(prefix="/api/ai", tags=["ai-modeling"])


@router.get("/samples")
def get_golden_samples():
    """Returns built-in Event Hub JSON/XML, SQL DDL, CSV, and Spreadsheet Spec fixtures for 1-click demos."""
    fdir = Path(settings.fixtures_dir)
    json_path = fdir / "sample_eventhub_orders.json"
    xml_path = fdir / "sample_eventhub_shipment.xml"
    return {
        "eventhub_orders_json": json_path.read_text(encoding="utf-8") if json_path.exists() else "",
        "eventhub_shipment_xml": xml_path.read_text(encoding="utf-8") if xml_path.exists() else "",
        "sql_table_script": SAMPLE_SQL_DDL,
        "sample_csv_data": SAMPLE_CSV_DATA,
        "sample_spec_csv": SAMPLE_SPEC_CSV,
    }


def _apply_prompt_layer_exclusions(
    scenario: str,
    include_bronze_raw: bool,
    include_bronze_hydrate: bool,
    include_silver: bool,
    include_gold: bool,
    include_metric_views: bool,
) -> tuple[bool, bool, bool, bool, bool]:
    """
    Honors explicit natural-language exclusions in the architect's prompt (e.g., 'DO NOT generate Gold',
    'no metric views', 'skip gold', 'bronze only') even if UI checkboxes were left checked.
    """
    text = (scenario or "").lower()
    neg = r"(?:do\s+not|don't|dont|no|without|skip|exclude|omit|avoid)\s+(?:generate|create|build|include|add|produce)?\s*(?:any\s+)?"
    if re.search(neg + r"gold", text) or "bronze and silver only" in text or "bronze/silver only" in text:
        include_gold = False
        include_metric_views = False
    if re.search(neg + r"(?:unity\s+catalog\s+)?metric\s+view", text) or re.search(neg + r"metrics?\b", text):
        include_metric_views = False
    if re.search(neg + r"silver", text) or "bronze only" in text:
        include_silver = False
    if re.search(neg + r"bronze\s+raw", text):
        include_bronze_raw = False
    if re.search(neg + r"bronze\s+hydrate", text):
        include_bronze_hydrate = False
    return include_bronze_raw, include_bronze_hydrate, include_silver, include_gold, include_metric_views


@router.post("/generate-medallion")
async def generate_medallion(payload: AiMedallionRequest, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == payload.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    ws = get_or_create_settings(db)
    standards = ensure_complete_standards(json.loads(ws.naming_standards_json or "{}"))
    env = ws.databricks_default_env or "dev"
    bronze_cat = standards.get("catalog_templates", {}).get("BRONZE_RAW", "{env}_bronze").format(env=env)

    inc_raw, inc_hyd, inc_silver, inc_gold, inc_mv = _apply_prompt_layer_exclusions(
        payload.scenario_description,
        payload.include_bronze_raw,
        payload.include_bronze_hydrate,
        payload.include_silver,
        payload.include_gold,
        payload.include_metric_views,
    )

    if payload.replace_existing:
        db.query(ColumnMapping).filter(ColumnMapping.project_id == project.id).delete()
        db.query(Relationship).filter(Relationship.project_id == project.id).delete()
        db.query(MetricView).filter(MetricView.project_id == project.id).delete()
        db.query(Entity).filter(Entity.project_id == project.id).delete()
        db.commit()
        db.refresh(project)

    bronze_raw = None
    bronze_hydrates = []
    raw_mappings = []
    source_relationships: list[dict] = []

    root_name = f"{payload.source_system.lower().replace(' ', '_')}_{payload.target_domain.lower()}"
    if payload.sample_payload.strip():
        fmt = payload.source_format.upper()
        try:
            if fmt in ("SQL", "SQL_DDL"):
                inferred = infer_bronze_from_sql_ddl(
                    payload.sample_payload,
                    source_system=payload.source_system,
                    catalog_name=bronze_cat,
                    schema_name=payload.target_domain,
                    standards=standards,
                )
                bronze_raw = None
                bronze_hydrates = inferred["bronze_hydrate"] if inc_hyd else []
                source_relationships = inferred.get("relationships", []) if inc_hyd else []
                raw_mappings = []
            elif fmt == "CSV":
                inferred = infer_bronze_from_csv(
                    payload.sample_payload,
                    source_system=payload.source_system,
                    root_table_name=root_name,
                    catalog_name=bronze_cat,
                    schema_name=payload.target_domain,
                    standards=standards,
                )
                bronze_raw = None
                bronze_hydrates = inferred["bronze_hydrate"] if inc_hyd else []
                raw_mappings = []
            elif fmt in ("EXCEL_SPEC", "SPREADSHEET_SPEC", "CSV_SPEC"):
                inferred = infer_bronze_from_spreadsheet_spec(
                    payload.sample_payload.encode("utf-8"),
                    filename=f"{root_name}.csv",
                    source_system=payload.source_system,
                    catalog_name=bronze_cat,
                    schema_name=payload.target_domain,
                    standards=standards,
                )
                bronze_raw = None
                bronze_hydrates = inferred["bronze_hydrate"] if inc_hyd else []
                raw_mappings = []
            elif fmt == "XML" or payload.sample_payload.strip().startswith("<"):
                inferred = infer_bronze_from_xml(
                    payload.sample_payload,
                    source_system=payload.source_system,
                    root_table_name=root_name,
                    catalog_name=bronze_cat,
                    schema_name=payload.target_domain,
                    standards=standards,
                )
                bronze_raw = inferred["bronze_raw"] if inc_raw else None
                bronze_hydrates = inferred["bronze_hydrate"] if inc_hyd else []
                raw_mappings = inferred["mappings"] if (inc_raw and inc_hyd) else []
            else:
                inferred = infer_bronze_from_json(
                    payload.sample_payload,
                    source_system=payload.source_system,
                    root_table_name=root_name,
                    catalog_name=bronze_cat,
                    schema_name=payload.target_domain,
                    standards=standards,
                )
                bronze_raw = inferred["bronze_raw"] if inc_raw else None
                bronze_hydrates = inferred["bronze_hydrate"] if inc_hyd else []
                raw_mappings = inferred["mappings"] if (inc_raw and inc_hyd) else []
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Failed to parse {fmt} sample payload: {exc}")

    # If no new sample payload was pasted/uploaded, automatically reuse existing Bronze/Silver tables on the canvas!
    existing_silver_dicts: list[dict] | None = None
    if not bronze_hydrates and not payload.sample_payload.strip():
        canvas_bronze = [e for e in project.entities if e.layer in ("BRONZE", "BRONZE_HYDRATE")]
        canvas_silver = [e for e in project.entities if e.layer == "SILVER"]
        if inc_silver and canvas_bronze:
            bronze_hydrates = [_entity_to_dict(e) for e in canvas_bronze]
        elif not inc_silver and inc_gold and canvas_silver:
            existing_silver_dicts = [_entity_to_dict(e) for e in canvas_silver]

    sg_res, engine_used, llm_warning = await generate_medallion_with_ai(
        settings_row=ws,
        bronze_hydrates=bronze_hydrates,
        scenario_description=payload.scenario_description,
        domain=payload.target_domain,
        env=env,
        standards=standards,
        include_silver=inc_silver,
        include_gold=inc_gold,
        include_metric_views=inc_mv,
        existing_silver_entities=existing_silver_dicts,
    )

    project.source_summary = payload.scenario_description
    project.domain = payload.target_domain
    counts = persist_generated_medallion(
        db=db,
        project=project,
        bronze_raw=bronze_raw,
        bronze_hydrates=bronze_hydrates if payload.sample_payload.strip() else [],
        silver_entities=sg_res.get("silver_entities", []),
        gold_entities=sg_res.get("gold_entities", []),
        relationships_data=[*source_relationships, *sg_res.get("relationships", [])],
        mappings_data=[*raw_mappings, *sg_res.get("mappings", [])],
        metric_views_data=sg_res.get("metric_views", []),
    )

    db.refresh(project)
    return {
        "engine_used": engine_used,
        "warning": llm_warning,
        "summary": counts,
        "project": serialize_project_detail(project),
    }


def _entity_to_dict(e: Entity) -> dict:
    return {
        "id": e.id,
        "layer": e.layer,
        "table_kind": e.table_kind,
        "logical_name": e.logical_name,
        "physical_name": e.physical_name,
        "catalog_name": e.catalog_name,
        "schema_name": e.schema_name,
        "source_system": e.source_system,
        "source_format": e.source_format,
        "description": e.description,
        "columns": [
            {
                "logical_name": c.logical_name,
                "physical_name": c.physical_name,
                "data_type": c.data_type,
                "nullable": c.nullable,
                "is_pk": c.is_pk,
                "is_fk": c.is_fk,
                "is_pii": c.is_pii,
                "description": c.description,
                "source_path": c.source_path,
            }
            for c in e.columns
        ],
    }


@router.post("/promote-layers")
async def promote_existing_layers(payload: PromoteLayersRequest, db: Session = Depends(get_db)):
    """
    Progressive Medallion Promotion:
      - Promote existing BRONZE / BRONZE_HYDRATE tables on the canvas -> SILVER (and optionally GOLD)
      - OR promote existing SILVER tables on the canvas -> GOLD Kimball Star Schema + UC Metric Views
    Leaves all existing upstream tables completely untouched and wires cross-layer S2T lineage mappings automatically.
    """
    project = db.query(Project).filter(Project.id == payload.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if project.status == "APPROVED":
        raise HTTPException(
            status_code=403,
            detail="This model is APPROVED. Click 'APPROVED · Review' -> 'Create New Draft Revision' before promoting new layers.",
        )

    ws = get_or_create_settings(db)
    standards = ensure_complete_standards(json.loads(ws.naming_standards_json or "{}"))
    env = ws.databricks_default_env or "dev"
    domain = (payload.target_domain or project.domain or "commerce").strip()
    src_layer = (payload.source_layer or "BRONZE").strip().upper()
    selected_ids = set(payload.source_entity_ids or [])

    scenario = (payload.scenario_description or "").strip() or (
        f"Promote existing {src_layer} tables in '{project.name}' into downstream Databricks Medallion layers following corporate naming standards."
    )

    if src_layer == "SILVER":
        src_entities = [
            e for e in project.entities if e.layer == "SILVER" and (not selected_ids or e.id in selected_ids)
        ]
        if not src_entities:
            raise HTTPException(
                status_code=400,
                detail="No existing SILVER tables found in this model to promote to Gold.",
            )
        inc_silver = False
        inc_gold = True if payload.include_gold else True
        inc_mv = bool(payload.include_metric_views)
        _, _, _, inc_gold, inc_mv = _apply_prompt_layer_exclusions(
            scenario, False, False, False, inc_gold, inc_mv
        )
        sg_res, engine_used, llm_warning = await generate_medallion_with_ai(
            settings_row=ws,
            bronze_hydrates=[],
            scenario_description=scenario,
            domain=domain,
            env=env,
            standards=standards,
            include_silver=False,
            include_gold=inc_gold,
            include_metric_views=inc_mv,
            existing_silver_entities=[_entity_to_dict(e) for e in src_entities],
        )
    else:
        src_entities = [
            e
            for e in project.entities
            if e.layer in ("BRONZE", "BRONZE_HYDRATE") and (not selected_ids or e.id in selected_ids)
        ]
        if not src_entities:
            raise HTTPException(
                status_code=400,
                detail="No existing BRONZE or BRONZE_HYDRATE tables found in this model to promote.",
            )
        _, _, inc_silver, inc_gold, inc_mv = _apply_prompt_layer_exclusions(
            scenario,
            False,
            False,
            bool(payload.include_silver),
            bool(payload.include_gold),
            bool(payload.include_metric_views),
        )
        if not inc_silver and not inc_gold:
            raise HTTPException(status_code=400, detail="Select at least one target layer (Silver or Gold) to generate.")
        sg_res, engine_used, llm_warning = await generate_medallion_with_ai(
            settings_row=ws,
            bronze_hydrates=[_entity_to_dict(e) for e in src_entities],
            scenario_description=scenario,
            domain=domain,
            env=env,
            standards=standards,
            include_silver=inc_silver,
            include_gold=inc_gold,
            include_metric_views=inc_mv,
        )

    # Deduplicate any target entity that already exists with the same (layer, physical_name)
    existing_keys = {(e.layer, e.physical_name.lower()) for e in project.entities}
    new_silvers = [
        s for s in sg_res.get("silver_entities", [])
        if ("SILVER", s.get("physical_name", "").lower()) not in existing_keys
    ]
    new_golds = [
        g for g in sg_res.get("gold_entities", [])
        if ("GOLD", g.get("physical_name", "").lower()) not in existing_keys
    ]

    counts = persist_generated_medallion(
        db=db,
        project=project,
        bronze_raw=None,
        bronze_hydrates=[],
        silver_entities=new_silvers,
        gold_entities=new_golds,
        relationships_data=sg_res.get("relationships", []),
        mappings_data=sg_res.get("mappings", []),
        metric_views_data=sg_res.get("metric_views", []),
    )
    db.refresh(project)
    return {
        "engine_used": engine_used,
        "warning": llm_warning,
        "promoted_from": [f"{e.layer}: {e.physical_name}" for e in src_entities],
        "summary": counts,
        "project": serialize_project_detail(project),
    }


@router.post("/generate-from-file")
async def generate_from_file(
    project_id: str = Form(...),
    source_format: str = Form("EXCEL_SPEC"),  # EXCEL_SPEC | CSV | SQL | PARQUET | JSON | XML
    source_system: str = Form("ERP_SOURCE"),
    target_domain: str = Form("commerce"),
    scenario_description: str = Form("Structured source ingestion directly into Bronze, Silver, and Gold."),
    include_bronze_raw: bool = Form(False),
    include_bronze: bool = Form(True),
    include_silver: bool = Form(True),
    include_gold: bool = Form(True),
    include_metric_views: bool = Form(True),
    replace_existing: bool = Form(False),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """
    Unified file upload endpoint supporting Excel/CSV Source Specs (.xlsx/.csv), Sample CSV files (.csv),
    SQL Table DDL Scripts (.sql/.ddl), Parquet (.parquet), and JSON/XML files.
    Structured sources ingest directly into Bronze (no Raw/Hydrate staging).
    """
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    ws = get_or_create_settings(db)
    standards = ensure_complete_standards(json.loads(ws.naming_standards_json or "{}"))
    env = ws.databricks_default_env or "dev"
    bronze_cat = standards.get("catalog_templates", {}).get("BRONZE_RAW", "{env}_bronze").format(env=env)

    inc_raw, inc_bronze, inc_silver, inc_gold, inc_mv = _apply_prompt_layer_exclusions(
        scenario_description,
        include_bronze_raw,
        include_bronze,
        include_silver,
        include_gold,
        include_metric_views,
    )

    if replace_existing:
        db.query(ColumnMapping).filter(ColumnMapping.project_id == project.id).delete()
        db.query(Relationship).filter(Relationship.project_id == project.id).delete()
        db.query(MetricView).filter(MetricView.project_id == project.id).delete()
        db.query(Entity).filter(Entity.project_id == project.id).delete()
        db.commit()
        db.refresh(project)

    raw_bytes = await file.read()
    filename = file.filename or "source_upload"
    stem = Path(filename).stem
    ext = Path(filename).suffix.lower()
    fmt = (source_format or "").strip().upper()

    bronze_raw = None
    bronze_entities: list[dict] = []
    source_relationships: list[dict] = []
    raw_mappings: list[dict] = []

    try:
        if fmt in ("EXCEL_SPEC", "SPREADSHEET_SPEC", "CSV_SPEC") or ext in (".xlsx", ".xlsm"):
            inferred = infer_bronze_from_spreadsheet_spec(
                raw_bytes,
                filename=filename,
                source_system=source_system,
                catalog_name=bronze_cat,
                schema_name=target_domain,
                standards=standards,
            )
            bronze_entities = inferred["bronze_hydrate"] if inc_bronze else []
        elif fmt in ("SQL", "SQL_DDL") or ext in (".sql", ".ddl"):
            inferred = infer_bronze_from_sql_ddl(
                raw_bytes.decode("utf-8-sig", errors="replace"),
                source_system=source_system,
                catalog_name=bronze_cat,
                schema_name=target_domain,
                standards=standards,
            )
            bronze_entities = inferred["bronze_hydrate"] if inc_bronze else []
            source_relationships = inferred.get("relationships", []) if inc_bronze else []
        elif fmt == "CSV" or ext == ".csv":
            inferred = infer_bronze_from_csv(
                raw_bytes.decode("utf-8-sig", errors="replace"),
                source_system=source_system,
                root_table_name=stem,
                catalog_name=bronze_cat,
                schema_name=target_domain,
                standards=standards,
            )
            bronze_entities = inferred["bronze_hydrate"] if inc_bronze else []
        elif fmt == "PARQUET" or ext == ".parquet":
            inferred = infer_bronze_from_parquet_bytes(
                raw_bytes,
                source_system=source_system,
                root_table_name=stem,
                catalog_name=bronze_cat,
                schema_name=target_domain,
                standards=standards,
                direct_bronze=True,
            )
            bronze_entities = inferred["bronze_hydrate"] if inc_bronze else []
        elif fmt == "XML" or ext == ".xml":
            inferred = infer_bronze_from_xml(
                raw_bytes.decode("utf-8-sig", errors="replace"),
                source_system=source_system,
                root_table_name=stem,
                catalog_name=bronze_cat,
                schema_name=target_domain,
                standards=standards,
            )
            bronze_raw = inferred["bronze_raw"] if inc_raw else None
            bronze_entities = inferred["bronze_hydrate"] if inc_bronze else []
            raw_mappings = inferred["mappings"] if (inc_raw and inc_bronze) else []
        else:
            inferred = infer_bronze_from_json(
                raw_bytes.decode("utf-8-sig", errors="replace"),
                source_system=source_system,
                root_table_name=stem,
                catalog_name=bronze_cat,
                schema_name=target_domain,
                standards=standards,
            )
            bronze_raw = inferred["bronze_raw"] if inc_raw else None
            bronze_entities = inferred["bronze_hydrate"] if inc_bronze else []
            raw_mappings = inferred["mappings"] if (inc_raw and inc_bronze) else []
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse uploaded file '{filename}': {exc}")

    sg_res, engine_used, llm_warning = await generate_medallion_with_ai(
        settings_row=ws,
        bronze_hydrates=bronze_entities,
        scenario_description=scenario_description,
        domain=target_domain,
        env=env,
        standards=standards,
        include_silver=inc_silver,
        include_gold=inc_gold,
        include_metric_views=inc_mv,
    )
    project.source_summary = scenario_description
    project.domain = target_domain
    counts = persist_generated_medallion(
        db=db,
        project=project,
        bronze_raw=bronze_raw,
        bronze_hydrates=bronze_entities,
        silver_entities=sg_res.get("silver_entities", []),
        gold_entities=sg_res.get("gold_entities", []),
        relationships_data=[*source_relationships, *sg_res.get("relationships", [])],
        mappings_data=[*raw_mappings, *sg_res.get("mappings", [])],
        metric_views_data=sg_res.get("metric_views", []),
    )
    db.refresh(project)
    return {
        "engine_used": engine_used,
        "warning": llm_warning,
        "summary": counts,
        "project": serialize_project_detail(project),
    }


@router.post("/generate-from-parquet")
async def generate_from_parquet(
    project_id: str = Form(...),
    source_system: str = Form("ADLS_PARQUET_FEED"),
    target_domain: str = Form("commerce"),
    scenario_description: str = Form("Parquet file ingestion into Bronze Raw, Bronze Hydrate, Silver, and Gold."),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    ws = get_or_create_settings(db)
    standards = ensure_complete_standards(json.loads(ws.naming_standards_json or "{}"))
    env = ws.databricks_default_env or "dev"
    bronze_cat = standards.get("catalog_templates", {}).get("BRONZE_RAW", "{env}_bronze").format(env=env)

    raw_bytes = await file.read()
    root_name = Path(file.filename or "parquet_feed").stem.lower()
    inferred = infer_bronze_from_parquet_bytes(
        raw_bytes,
        source_system=source_system,
        root_table_name=root_name,
        catalog_name=bronze_cat,
        schema_name=target_domain,
        standards=standards,
    )
    sg_res, engine_used, llm_warning = await generate_medallion_with_ai(
        settings_row=ws,
        bronze_hydrates=inferred["bronze_hydrate"],
        scenario_description=scenario_description,
        domain=target_domain,
        env=env,
        standards=standards,
        include_silver=True,
        include_gold=True,
        include_metric_views=True,
    )
    counts = persist_generated_medallion(
        db=db,
        project=project,
        bronze_raw=inferred["bronze_raw"],
        bronze_hydrates=inferred["bronze_hydrate"],
        silver_entities=sg_res.get("silver_entities", []),
        gold_entities=sg_res.get("gold_entities", []),
        relationships_data=sg_res.get("relationships", []),
        mappings_data=[*inferred["mappings"], *sg_res.get("mappings", [])],
        metric_views_data=sg_res.get("metric_views", []),
    )
    db.refresh(project)
    return {
        "engine_used": engine_used,
        "warning": llm_warning,
        "summary": counts,
        "project": serialize_project_detail(project),
    }


@router.get("/lint/{project_id}")
def lint_project_naming(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    ws = get_or_create_settings(db)
    standards = ensure_complete_standards(json.loads(ws.naming_standards_json or "{}"))

    reports = []
    plat = normalize_platform(project.target_platform)
    for ent in project.entities:
        ent_dict = serialize_entity(ent).model_dump()
        reports.append(lint_entity(ent_dict, standards, target_platform=plat))

    avg_score = round(sum(r["score"] for r in reports) / len(reports)) if reports else 100
    total_issues = sum(len(r["issues"]) for r in reports)
    platform_errors = sum(
        1 for r in reports for iss in r.get("issues", []) if iss.get("scope") == "platform_datatype"
    )
    return {
        "project_id": project_id,
        "target_platform": plat,
        "overall_score": avg_score,
        "total_issues": total_issues,
        "platform_datatype_errors": platform_errors,
        "entities": reports,
    }


@router.post("/auto-standardize/{project_id}")
def auto_standardize_project(project_id: str, db: Session = Depends(get_db)):
    """
    Deterministically applies Global Casing & Styling to Bronze (preserving exact source words),
    full Company Naming Standards to Silver & Gold entities, and native datatype compliance for `project.target_platform`.
    """
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    ws = get_or_create_settings(db)
    standards = ensure_complete_standards(json.loads(ws.naming_standards_json or "{}"))
    plat = normalize_platform(project.target_platform)

    changes = []
    for ent in project.entities:
        old_tbl = ent.physical_name
        new_tbl = standardize_table_name(old_tbl, ent.layer, ent.table_kind, standards)
        if old_tbl != new_tbl:
            ent.physical_name = new_tbl
            changes.append({"type": "table", "from": old_tbl, "to": new_tbl, "layer": ent.layer})

        for col in ent.columns:
            old_col, old_dt = col.physical_name, col.data_type
            source_hint = col.logical_name if ent.layer in ("SILVER", "GOLD") and col.logical_name else old_col
            new_col, new_dt = standardize_column_name(
                source_hint if ent.layer in ("SILVER", "GOLD") and "_" not in old_col else old_col,
                ent.layer,
                standards,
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

    db.commit()
    db.refresh(project)
    return {
        "changes_applied": len(changes),
        "changes": changes,
        "project": serialize_project_detail(project),
    }


@router.post("/co-architect")
async def ai_co_architect(payload: AiChatRequest, db: Session = Depends(get_db)):
    """
    Interactive Co-Architect chat wired directly to the configured BYO-LLM provider
    with full active model context (entities, columns, relationships, Metric Views & governed rules),
    gracefully falling back to Smart Demo Mode when no API key is configured.
    """
    project = db.query(Project).filter(Project.id == payload.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    ws = get_or_create_settings(db)
    stds = ensure_complete_standards(json.loads(ws.naming_standards_json or "{}"))
    active_guardrails = [
        r for r in ((stds.get("modeling_rules") or {}).get("custom_ai_rules") or []) if r.get("enabled", True)
    ]

    model_context = {
        "project_name": project.name,
        "domain": project.domain,
        "source_summary": project.source_summary,
        "standards_version": ws.standards_version or "v2.0",
        "entities": [
            {
                "layer": e.layer,
                "kind": e.table_kind,
                "physical_name": f"{e.catalog_name}.{e.schema_name}.{e.physical_name}",
                "logical_name": e.logical_name,
                "scd_type": e.scd_type,
                "columns": [
                    f"{c.physical_name} ({c.data_type}{', PK' if c.is_pk else ''}{', FK' if c.is_fk else ''}{', PII' if c.is_pii else ''})"
                    for c in e.columns
                ],
            }
            for e in project.entities
        ],
        "metric_views": [
            {
                "name": mv.physical_name,
                "measures": [m.get("name") for m in json.loads(mv.measures_json or "[]")],
                "dimensions": [d.get("name") for d in json.loads(mv.dimensions_json or "[]")],
            }
            for mv in project.metric_views
        ],
        "active_guardrails": active_guardrails,
    }

    system_prompt = (
        "You are an expert Principal Databricks Lakehouse Data Architect embedded inside LakeModel AI. "
        "Answer concisely and practically using the provided Medallion data model context, Unity Catalog "
        "best practices (Delta Lake, Liquid Clustering, NOT ENFORCED RELY PK/FK, Kimball Gold Star Schema, "
        "Unity Catalog Metric Views), and the organization's approved modeling guardrails."
    )
    user_prompt = f"Active Model Context:\n{json.dumps(model_context, indent=2)}\n\nArchitect Question:\n{payload.prompt}"

    try:
        llm_reply = await call_configured_llm_text(ws, system_prompt, user_prompt, json_mode=False)
        if llm_reply:
            return {
                "reply": llm_reply.strip(),
                "engine_used": f"{ws.llm_provider}:{ws.llm_model}",
            }
    except Exception:
        pass

    # Deterministic Smart Demo Fallback
    prompt_l = payload.prompt.lower()
    entities_summary = [f"{e.layer}:{e.physical_name} ({len(e.columns)} cols)" for e in project.entities]

    if "scd" in prompt_l or "history" in prompt_l:
        dims = [e.physical_name for e in project.entities if e.table_kind == "DIM"]
        reply = (
            f"For Kimball historical tracking across {', '.join(dims) or 'your Gold dimensions'}, "
            "configure `scd_type = SCD2` with `eff_strt_ts`, `eff_end_ts`, and `curr_rec_ind` (BOOLEAN), "
            "and enable Databricks Liquid Clustering on `(surrogate_key, curr_rec_ind)` for fast current-row lookups."
        )
    elif "bronze" in prompt_l or "event hub" in prompt_l or "hydrate" in prompt_l:
        reply = (
            "Per your governed architecture standard, land raw streaming Event Hub messages as Databricks `VARIANT` inside "
            "`BRONZE_RAW` with `_ingest_ts`, `_event_offset`, `_partition_id`, and `_record_hash`, then parse into "
            "`BRONZE_HYDRATE` preserving exact source field names and definitions without applying corporate renames."
        )
    elif "metric" in prompt_l or "genie" in prompt_l:
        mvs = [m.physical_name for m in project.metric_views]
        reply = (
            f"Active Unity Catalog Metric Views: {', '.join(mvs) or 'none yet'}. "
            "Each Metric View compiles to `CREATE OR REPLACE VIEW ... WITH METRICS LANGUAGE YAML` so Databricks AI/BI "
            "Dashboards and Genie Spaces use governed measures and Kimball dimension joins consistently."
        )
    else:
        reply = (
            f"Model '{project.name}' currently has {len(project.entities)} entities across Medallion layers "
            f"({', '.join(entities_summary[:6])}), {len(project.mappings)} S2T column mappings, and "
            f"{len(project.metric_views)} Unity Catalog Metric Views (governed by Standards {ws.standards_version}). "
            "Configure an API key in Settings → BYO-LLM for free-form LLM architectural reviews, or ask about SCD2, Bronze, or Metric Views."
        )

    return {"reply": reply, "engine_used": "Smart Demo Mode"}


@router.post("/co-architect/plan")
async def co_architect_plan_edits(payload: AiChatRequest, db: Session = Depends(get_db)):
    """Plans surgical modifications (add/update/remove tables, columns, relationships) for an existing open model."""
    project = db.query(Project).filter(Project.id == payload.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    ws = get_or_create_settings(db)
    return await plan_surgical_model_edits(project, ws, payload.prompt)


@router.post("/co-architect/apply")
def co_architect_apply_edits(payload: CoArchitectApplyRequest, db: Session = Depends(get_db)):
    """Atomically executes a confirmed list of surgical model edits and returns the updated project."""
    project = db.query(Project).filter(Project.id == payload.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if project.status == "APPROVED":
        raise HTTPException(
            status_code=403,
            detail="This model is APPROVED. Click 'APPROVED · Review' → 'Create New Draft Revision' before modifying it.",
        )
    try:
        res = apply_surgical_model_edits(db, project, payload.operations, strict_datatypes=True)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    project.revision = (project.revision or 1) + 1
    db.commit()
    db.refresh(project)
    realtime_hub.publish(
        project.id,
        event_type="model_updated",
        actor="AI Co-Architect",
        source="co_architect",
        summary=f"AI Co-Architect applied {res['applied_count']} surgical edit(s)",
        revision=project.revision,
    )
    return {
        "applied_count": res["applied_count"],
        "applied_log": res["applied_log"],
        "project": serialize_project_detail(project),
    }


@router.post("/enrich-entity/{project_id}/{entity_id}")
async def ai_enrich_entity(project_id: str, entity_id: str, db: Session = Depends(get_db)):
    """
    Uses the configured BYO-LLM (with deterministic fallback) to auto-generate rich business
    descriptions, clean Logical Names, and accurate PII governance flags for any entity
    (ideal for legacy Erwin imports and Reverse-Engineered Unity Catalog tables).
    """
    ent = db.query(Entity).filter(Entity.id == entity_id, Entity.project_id == project_id).first()
    if not ent:
        raise HTTPException(status_code=404, detail="Entity not found")

    ws = get_or_create_settings(db)
    stds = ensure_complete_standards(json.loads(ws.naming_standards_json or "{}"))
    pii_kws = tuple(
        ((stds.get("modeling_rules") or {}).get("silver") or {}).get(
            "pii_detection_keywords", ["email", "phone", "ssn", "street", "firstname", "lastname", "dob"]
        )
    )
    reverse_abbrevs = {v: k for k, v in (stds.get("abbreviations") or {}).items()}

    system_prompt = (
        "You are an Enterprise Data Architect enriching metadata for a Databricks Unity Catalog table. "
        "Return ONLY JSON with keys: 'table_description' (string), 'table_logical_name' (string), and "
        "'columns' (list of objects with 'physical_name', 'logical_name', 'description', 'is_pii' boolean)."
    )
    user_prompt = json.dumps(
        {
            "layer": ent.layer,
            "table_kind": ent.table_kind,
            "physical_name": ent.physical_name,
            "current_logical_name": ent.logical_name,
            "current_description": ent.description,
            "pii_policy_keywords": list(pii_kws),
            "columns": [
                {
                    "physical_name": c.physical_name,
                    "logical_name": c.logical_name,
                    "data_type": c.data_type,
                    "is_pk": c.is_pk,
                    "is_fk": c.is_fk,
                    "current_description": c.description,
                }
                for c in ent.columns
            ],
        },
        indent=2,
    )

    engine_used = "Smart Demo Mode"
    updated_cols = 0

    try:
        llm_out = await call_configured_llm(ws, system_prompt, user_prompt)
        if llm_out and isinstance(llm_out.get("columns"), list):
            engine_used = f"{ws.llm_provider}:{ws.llm_model}"
            if llm_out.get("table_description"):
                ent.description = llm_out["table_description"]
            if llm_out.get("table_logical_name"):
                ent.logical_name = llm_out["table_logical_name"]
            col_map = {c.get("physical_name"): c for c in llm_out["columns"] if c.get("physical_name")}
            for col in ent.columns:
                if col.physical_name in col_map:
                    patch = col_map[col.physical_name]
                    if patch.get("logical_name"):
                        col.logical_name = patch["logical_name"]
                    if patch.get("description"):
                        col.description = patch["description"]
                    if "is_pii" in patch:
                        col.is_pii = bool(patch["is_pii"])
                    updated_cols += 1
            db.commit()
            db.refresh(ent)
            return {
                "engine_used": engine_used,
                "updated_columns": updated_cols,
                "entity": serialize_entity(ent),
            }
    except Exception:
        pass

    # Deterministic Smart Enrichment Fallback using Corporate Glossary + PII Policy
    def _expand_tokens(phys: str) -> str:
        toks = split_identifier_tokens(phys)
        expanded = [reverse_abbrevs.get(t, t).capitalize() for t in toks]
        return " ".join(expanded) or phys

    if not ent.description or len(ent.description) < 20:
        ent.description = (
            f"Governed Databricks {ent.layer} ({ent.table_kind}) table `{ent.catalog_name}.{ent.schema_name}.{ent.physical_name}` "
            f"capturing {_expand_tokens(ent.physical_name)} records for enterprise analytics."
        )
    for col in ent.columns:
        expanded = _expand_tokens(col.physical_name)
        col.logical_name = expanded
        is_pii = col.is_pii or any(kw.lower() in col.physical_name.lower() or kw.lower() in expanded.lower() for kw in pii_kws)
        col.is_pii = is_pii
        role_note = "Primary Key identifier" if col.is_pk else ("Foreign Key reference" if col.is_fk else "Business attribute")
        pii_note = " [PII — Confidential Unity Catalog tag required]" if is_pii else ""
        if not col.description or len(col.description) < 12:
            col.description = f"{role_note} representing {expanded} ({col.data_type}).{pii_note}"
        elif is_pii and "pii" not in col.description.lower():
            col.description = f"{col.description}{pii_note}"
        updated_cols += 1

    db.commit()
    db.refresh(ent)
    return {
        "engine_used": engine_used,
        "updated_columns": updated_cols,
        "entity": serialize_entity(ent),
    }
