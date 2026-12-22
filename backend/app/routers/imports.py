import os
from pathlib import Path
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy.orm import Session

from app.auth import get_request_user
from app.config import settings
from app.database import get_db
from app.models import Project
from app.routers.projects import serialize_project_detail
from app.schemas import ReverseEngineerRequest
from app.seed import get_or_create_settings, persist_generated_medallion
from app.services.databricks_client import reverse_engineer_unity_catalog
from app.services.erwin_importer import parse_erwin_xml
from app.services.realtime_hub import realtime_hub

router = APIRouter(prefix="/api/imports", tags=["imports"])


@router.post("/erwin-xml")
async def import_erwin_xml(
    project_id: str = Form(...),
    target_layer: str = Form("SILVER"),
    catalog_name: str = Form("dev_silver"),
    schema_name: str = Form("erwin_migrated"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    xml_bytes = await file.read()
    return _persist_erwin_import(db, project, xml_bytes, target_layer, catalog_name, schema_name)


@router.post("/erwin-sample")
def import_sample_erwin_xml(
    project_id: str,
    target_layer: str = "SILVER",
    catalog_name: str = "dev_silver",
    schema_name: str = "billing_erwin",
    db: Session = Depends(get_db),
):
    """1-click Erwin XML import using the built-in Enterprise Customer Billing Mart sample fixture."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    sample_path = Path(settings.fixtures_dir) / "sample_erwin_ecommerce.xml"
    if not sample_path.exists():
        raise HTTPException(status_code=404, detail="Sample Erwin XML fixture missing")

    return _persist_erwin_import(
        db, project, sample_path.read_bytes(), target_layer, catalog_name, schema_name
    )


def _persist_erwin_import(
    db: Session,
    project: Project,
    xml_bytes: bytes,
    target_layer: str,
    catalog_name: str,
    schema_name: str,
):
    try:
        parsed = parse_erwin_xml(
            xml_bytes,
            target_layer=target_layer,
            catalog_name=catalog_name,
            schema_name=schema_name,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid Erwin XML: {exc}")

    persist_generated_medallion(
        db=db,
        project=project,
        bronze_raw=None,
        bronze_hydrates=[],
        silver_entities=parsed["entities"] if target_layer != "GOLD" else [],
        gold_entities=parsed["entities"] if target_layer == "GOLD" else [],
        relationships_data=parsed["relationships"],
        mappings_data=[],
        metric_views_data=[],
    )
    project.revision = (project.revision or 1) + 1
    db.commit()
    db.refresh(project)
    realtime_hub.publish(
        project.id,
        event_type="model_updated",
        actor=project.created_by or "Architect",
        source="studio",
        summary=f"Imported Erwin XML '{parsed['model_name']}' ({parsed['summary']['entities_imported']} tables)",
        revision=project.revision,
    )
    return {
        "erwin_model_name": parsed["model_name"],
        "source_db": parsed["source_db"],
        "summary": parsed["summary"],
        "type_conversions": parsed["type_conversions"],
        "project": serialize_project_detail(project),
    }


@router.post("/databricks-reverse-engineer")
async def reverse_engineer_databricks(payload: ReverseEngineerRequest, request: Request, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == payload.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    user = get_request_user(request)
    ws = get_or_create_settings(db)
    res = await reverse_engineer_unity_catalog(
        settings_row=ws,
        catalog_name=payload.catalog_name,
        schema_name=payload.schema_name,
        target_layer=payload.layer,
        mode_override=payload.mode_override,
        obo_token=user.obo_token,
        obo_host=user.databricks_host,
        obo_warehouse_id=os.environ.get("DATABRICKS_WAREHOUSE_ID", ""),
    )

    counts = persist_generated_medallion(
        db=db,
        project=project,
        bronze_raw=None,
        bronze_hydrates=res["entities"] if payload.layer.startswith("BRONZE") else [],
        silver_entities=res["entities"] if payload.layer == "SILVER" else [],
        gold_entities=res["entities"] if payload.layer == "GOLD" else [],
        relationships_data=res["relationships"],
        mappings_data=[],
        metric_views_data=[],
    )
    project.revision = (project.revision or 1) + 1
    db.commit()
    db.refresh(project)
    realtime_hub.publish(
        project.id,
        event_type="model_updated",
        actor=user.email or user.display_name,
        source="studio",
        summary=f"Reverse-engineered {payload.catalog_name}.{payload.schema_name} ({counts['entities_created']} tables)",
        revision=project.revision,
    )
    return {
        "mode": res["mode"],
        "metadata_depth": res.get("metadata_depth", {}),
        "summary": counts,
        "project": serialize_project_detail(project),
    }
