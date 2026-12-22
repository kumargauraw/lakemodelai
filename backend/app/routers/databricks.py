import json
import os
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.auth import get_request_user
from app.database import get_db
from app.models import DeploymentLog, Project
from app.schemas import DeployRequest, DriftCheckRequest
from app.seed import get_or_create_settings
from app.services.databricks_client import check_unity_catalog_drift, deploy_ddl_to_databricks
from app.services.databricks_ddl import build_cicd_promotion_zip, generate_project_ddl_bundle
from app.services.multi_dialect import generate_multi_dialect_ddl

router = APIRouter(prefix="/api/databricks", tags=["databricks"])


@router.get("/ddl/{project_id}")
def preview_ddl(
    project_id: str,
    target_env: str = "dev",
    dialect: str = "databricks",
    layers: str = "BRONZE_RAW,BRONZE,BRONZE_HYDRATE,SILVER,GOLD",
    include_metric_views: bool = True,
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    layer_list = [l.strip() for l in layers.split(",") if l.strip()]
    return generate_multi_dialect_ddl(
        project,
        dialect=dialect,
        layers=layer_list,
        include_metric_views=include_metric_views,
        target_env=target_env,
    )


@router.post("/drift/{project_id}")
async def detect_unity_catalog_drift(
    project_id: str,
    payload: DriftCheckRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    user = get_request_user(request)
    ws = get_or_create_settings(db)
    return await check_unity_catalog_drift(
        project=project,
        settings_row=ws,
        catalog_name=payload.catalog_name,
        schema_name=payload.schema_name,
        layer=payload.layer,
        mode_override=payload.mode_override,
        obo_token=user.obo_token,
        obo_host=user.databricks_host,
        obo_warehouse_id=os.environ.get("DATABRICKS_WAREHOUSE_ID", ""),
    )


@router.post("/deploy")
async def deploy_to_dev(payload: DeployRequest, request: Request, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == payload.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if project.status != "APPROVED":
        raise HTTPException(
            status_code=403,
            detail=f"Deployment blocked: model '{project.name}' is currently {project.status}. It must be reviewed and APPROVED by a peer architect before deploying to Databricks.",
        )

    user = get_request_user(request)
    ws = get_or_create_settings(db)
    bundle = generate_project_ddl_bundle(
        project,
        layers=payload.layers,
        include_metric_views=payload.include_metric_views,
        target_env=payload.target_env,
    )
    deploy_res = await deploy_ddl_to_databricks(
        settings_row=ws,
        statements=bundle["statements"],
        target_env=payload.target_env,
        mode_override=payload.mode_override,
        obo_token=user.obo_token,
        obo_host=user.databricks_host,
        obo_warehouse_id=os.environ.get("DATABRICKS_WAREHOUSE_ID", ""),
    )

    log = DeploymentLog(
        project_id=project.id,
        target_env=payload.target_env,
        mode=deploy_res["mode"],
        status=deploy_res["status"],
        statements_count=bundle["statements_count"],
        ddl_script=bundle["full_script"],
        log_json=json.dumps(deploy_res["logs"]),
        executed_by=user.email or user.display_name,
    )
    db.add(log)
    db.commit()
    db.refresh(log)

    return {
        "deployment_id": log.id,
        "mode": deploy_res["mode"],
        "target_env": payload.target_env,
        "status": deploy_res["status"],
        "statements_count": bundle["statements_count"],
        "sqlglot_validated": bundle["sqlglot_validated"],
        "logs": deploy_res["logs"],
    }


@router.get("/deployments/{project_id}")
def list_deployments(project_id: str, db: Session = Depends(get_db)):
    logs = (
        db.query(DeploymentLog)
        .filter(DeploymentLog.project_id == project_id)
        .order_by(DeploymentLog.created_at.desc())
        .limit(20)
        .all()
    )
    return [
        {
            "id": l.id,
            "target_env": l.target_env,
            "mode": l.mode,
            "status": l.status,
            "statements_count": l.statements_count,
            "logs": json.loads(l.log_json or "[]"),
            "executed_by": l.executed_by,
            "created_at": l.created_at,
        }
        for l in logs
    ]


@router.get("/cicd-pack/{project_id}")
def download_cicd_pack(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if project.status != "APPROVED":
        raise HTTPException(
            status_code=403,
            detail=f"CI/CD export blocked: model '{project.name}' is currently {project.status}. Obtain peer architect approval first.",
        )
    zip_bytes = build_cicd_promotion_zip(project)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{project.slug}_databricks_cicd.zip"'},
    )
