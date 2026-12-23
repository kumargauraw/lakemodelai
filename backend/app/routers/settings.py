import json
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from types import SimpleNamespace
from app.auth import require_admin
from app.database import get_db
from app.schemas import WorkspaceSettingsOut, WorkspaceSettingsUpdate
from app.seed import get_or_create_settings
from app.services.llm_orchestrator import test_llm_connection
from app.services.naming_engine import ensure_complete_standards, load_default_naming_standards

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _serialize_settings(row) -> WorkspaceSettingsOut:
    raw_stds = json.loads(row.naming_standards_json or "{}")
    return WorkspaceSettingsOut(
        organization_name=row.organization_name,
        llm_provider=row.llm_provider,
        llm_model=row.llm_model,
        llm_api_key_set=bool(row.llm_api_key),
        llm_base_url=row.llm_base_url,
        llm_api_version=row.llm_api_version,
        databricks_mode=row.databricks_mode,
        databricks_host=row.databricks_host,
        databricks_warehouse_id=row.databricks_warehouse_id,
        databricks_token_set=bool(row.databricks_token),
        databricks_default_env=row.databricks_default_env,
        standards_version=row.standards_version or "v2.0",
        standards_min_approvals=max(2, row.standards_min_approvals or 2),
        naming_standards=ensure_complete_standards(raw_stds),
    )


@router.get("", response_model=WorkspaceSettingsOut)
def get_settings(db: Session = Depends(get_db)):
    row = get_or_create_settings(db)
    return _serialize_settings(row)


@router.put("", response_model=WorkspaceSettingsOut, dependencies=[Depends(require_admin)])
def update_settings(payload: WorkspaceSettingsUpdate, db: Session = Depends(get_db)):
    row = get_or_create_settings(db)
    for field in (
        "organization_name",
        "llm_provider",
        "llm_model",
        "llm_base_url",
        "llm_api_version",
        "databricks_mode",
        "databricks_host",
        "databricks_warehouse_id",
        "databricks_default_env",
    ):
        val = getattr(payload, field)
        if val is not None:
            setattr(row, field, val)

    if payload.llm_api_key is not None and payload.llm_api_key != "":
        row.llm_api_key = payload.llm_api_key
    if payload.databricks_token is not None and payload.databricks_token != "":
        row.databricks_token = payload.databricks_token
    if payload.naming_standards is not None:
        row.naming_standards_json = json.dumps(payload.naming_standards, indent=2)

    db.commit()
    db.refresh(row)
    return _serialize_settings(row)


@router.post("/naming-standards/reset", response_model=WorkspaceSettingsOut, dependencies=[Depends(require_admin)])
def reset_naming_standards(db: Session = Depends(get_db)):
    row = get_or_create_settings(db)
    row.naming_standards_json = json.dumps(load_default_naming_standards(), indent=2)
    db.commit()
    db.refresh(row)
    return _serialize_settings(row)


@router.post("/test-llm", dependencies=[Depends(require_admin)])
async def test_llm_settings(payload: WorkspaceSettingsUpdate | None = None, db: Session = Depends(get_db)):
    """Tests connectivity using either supplied unsaved form values or saved workspace settings."""
    row = get_or_create_settings(db)
    probe = SimpleNamespace(
        llm_provider=(payload.llm_provider if payload and payload.llm_provider is not None else row.llm_provider),
        llm_model=(payload.llm_model if payload and payload.llm_model is not None else row.llm_model),
        llm_api_key=(
            payload.llm_api_key
            if payload and payload.llm_api_key
            else row.llm_api_key
        ),
        llm_base_url=(payload.llm_base_url if payload and payload.llm_base_url is not None else row.llm_base_url),
        llm_api_version=(
            payload.llm_api_version if payload and payload.llm_api_version is not None else row.llm_api_version
        ),
    )
    return await test_llm_connection(probe)
