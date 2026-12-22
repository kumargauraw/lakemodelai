from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project
from app.routers.projects import serialize_project_detail
from app.services.excel_s2t import generate_s2t_excel
from app.services.multi_dialect import (
    generate_dbml,
    generate_dbt_schema_yml,
    generate_lakeflow_dlt_sql,
    generate_mermaid_erd,
    generate_odcs_yaml,
)
from app.services.word_arch_doc import generate_architecture_word_doc

router = APIRouter(prefix="/api/exports", tags=["exports"])


@router.get("/s2t-excel/{project_id}")
def export_s2t_excel(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    xlsx_bytes = generate_s2t_excel(project)
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{project.slug}_S2T_ETL_Spec.xlsx"'},
    )


@router.get("/architecture-word/{project_id}")
def export_architecture_word(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    docx_bytes = generate_architecture_word_doc(project)
    return Response(
        content=docx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{project.slug}_Architecture_Spec.docx"'},
    )


def _render_stack_artifact(project: Project, fmt: str, target_env: str = "dev") -> tuple[str, str, str]:
    f = (fmt or "dbml").strip().lower()
    if f == "dbml":
        return f"{project.slug}.dbml", "text/plain", generate_dbml(project)
    if f in ("odcs", "odcs_yaml", "datacontract"):
        return f"{project.slug}.odcs.yaml", "application/x-yaml", generate_odcs_yaml(project)
    if f in ("dbt", "dbt_yml", "dbt_schema"):
        return f"{project.slug}_dbt_schema.yml", "application/x-yaml", generate_dbt_schema_yml(project)
    if f == "mermaid":
        return f"{project.slug}_erd.mmd", "text/plain", generate_mermaid_erd(project)
    if f in ("lakeflow_dlt", "dlt", "dlt_sql"):
        return f"{project.slug}_lakeflow_dlt.sql", "text/plain", generate_lakeflow_dlt_sql(project, target_env=target_env)
    raise HTTPException(status_code=400, detail=f"Unsupported export format '{fmt}'. Use dbml, odcs, dbt, mermaid, or lakeflow_dlt.")


@router.get("/code/{project_id}")
def preview_code_export(project_id: str, format: str = "dbml", target_env: str = "dev", db: Session = Depends(get_db)):
    """Returns modern data stack code artifacts (DBML, ODCS v3 YAML, dbt schema.yml, Mermaid ERD, Lakeflow DLT SQL)."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    filename, mime, content = _render_stack_artifact(project, format, target_env=target_env)
    return {
        "project_id": project.id,
        "format": format.lower(),
        "filename": filename,
        "mime_type": mime,
        "content": content,
    }


@router.get("/download/{project_id}/{fmt}")
def download_code_export(project_id: str, fmt: str, target_env: str = "dev", db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    filename, mime, content = _render_stack_artifact(project, fmt, target_env=target_env)
    return Response(
        content=content.encode("utf-8"),
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/portal/{published_slug}")
def get_published_portal(published_slug: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.published_slug == published_slug).first()
    if not project or not project.is_published:
        raise HTTPException(status_code=404, detail="Published business portal not found")
    return serialize_project_detail(project)
