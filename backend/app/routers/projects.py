import asyncio
import json
import re
from datetime import datetime, timezone
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.auth import (
    get_request_user,
    is_demo_persona_switcher_enabled,
    require_user,
    resolve_verified_actor,
)
from app.database import get_db
from app.models import (
    ColumnDef,
    ColumnMapping,
    Entity,
    MetricView,
    ModelReview,
    ModelVersionSnapshot,
    Project,
    Relationship,
)
from app.schemas import (
    ColumnMappingIn,
    ColumnMappingOut,
    ColumnOut,
    EntityIn,
    EntityOut,
    EntityUpdate,
    LayoutPatch,
    MetricViewIn,
    MetricViewOut,
    ModelLockIn,
    ModelReopenIn,
    ModelReviewDecisionIn,
    ModelSubmitReviewIn,
    PresenceHeartbeatIn,
    ProjectCreate,
    ProjectDetail,
    ProjectSummary,
    RelationshipIn,
    RelationshipOut,
    RetargetPlatformIn,
    SnapshotCreateIn,
)
from app.seed import get_or_create_settings
from app.services.complete_compare import (
    capture_project_snapshot,
    compute_model_diff,
    project_to_snapshot_dict,
    restore_project_from_snapshot,
)
from app.services.naming_engine import ensure_complete_standards, lint_entity
from app.services.platform_types import (
    PLATFORM_METADATA,
    audit_project_datatypes,
    list_supported_platforms,
    normalize_platform,
    translate_datatype,
    validate_datatype,
)
from app.services.realtime_hub import realtime_hub

router = APIRouter(prefix="/api/projects", tags=["projects"])


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return base or "project"


def _bump_revision(project: Project) -> int:
    project.revision = (project.revision or 1) + 1
    return project.revision


def _assert_lock_or_revision(project: Project, actor: str, expected_revision: int | None = None) -> None:
    """Enforces Erwin Model Mart soft checkout lock and optimistic concurrency control."""
    if project.locked_by and actor and project.locked_by.strip().lower() != actor.strip().lower():
        raise HTTPException(
            status_code=423,
            detail=f"Model is currently checked out / locked by {project.locked_by}. Ask them to release the lock or force-unlock before editing.",
        )
    if expected_revision is not None and (project.revision or 1) != expected_revision:
        raise HTTPException(
            status_code=409,
            detail=f"Concurrency conflict: model has advanced to revision r{project.revision or 1} (your view was r{expected_revision}). Canvas synced to latest state.",
        )


def serialize_entity(e: Entity) -> EntityOut:
    return EntityOut(
        id=e.id,
        project_id=e.project_id,
        layer=e.layer,
        table_kind=e.table_kind,
        logical_name=e.logical_name,
        physical_name=e.physical_name,
        catalog_name=e.catalog_name,
        schema_name=e.schema_name,
        description=e.description,
        source_system=e.source_system,
        source_format=e.source_format,
        subject_area=e.subject_area,
        scd_type=e.scd_type,
        liquid_clustering=json.loads(e.liquid_clustering_json or "[]"),
        tags=json.loads(e.tags_json or "{}"),
        pos_x=e.pos_x,
        pos_y=e.pos_y,
        columns=[
            ColumnOut(
                id=c.id,
                ordinal=c.ordinal,
                logical_name=c.logical_name,
                physical_name=c.physical_name,
                data_type=c.data_type,
                nullable=c.nullable,
                is_pk=c.is_pk,
                is_fk=c.is_fk,
                is_pii=c.is_pii,
                default_value=c.default_value,
                description=c.description,
                source_path=c.source_path,
            )
            for c in e.columns
        ],
    )


def serialize_project_detail(p: Project) -> ProjectDetail:
    return ProjectDetail(
        id=p.id,
        name=p.name,
        slug=p.slug,
        domain=p.domain,
        target_platform=normalize_platform(p.target_platform),
        description=p.description,
        source_summary=p.source_summary,
        status=p.status,
        version_tag=p.version_tag,
        revision=p.revision or 1,
        locked_by=p.locked_by or "",
        locked_at=p.locked_at,
        is_published=p.is_published,
        published_slug=p.published_slug,
        created_by=p.created_by,
        entity_count=len(p.entities),
        mapping_count=len(p.mappings),
        metric_view_count=len(p.metric_views),
        updated_at=p.updated_at,
        entities=[serialize_entity(e) for e in p.entities],
        relationships=[
            RelationshipOut(
                id=r.id,
                project_id=r.project_id,
                name=r.name,
                parent_entity_id=r.parent_entity_id,
                parent_column=r.parent_column,
                child_entity_id=r.child_entity_id,
                child_column=r.child_column,
                cardinality=r.cardinality,
                rely=r.rely,
                description=r.description,
            )
            for r in p.relationships
        ],
        mappings=[
            ColumnMappingOut(
                id=m.id,
                project_id=m.project_id,
                mapping_stage=m.mapping_stage,
                source_entity_id=m.source_entity_id,
                source_column_name=m.source_column_name,
                target_entity_id=m.target_entity_id,
                target_column_name=m.target_column_name,
                transformation_rule=m.transformation_rule,
                dq_rule=m.dq_rule,
                notes=m.notes,
            )
            for m in p.mappings
        ],
        metric_views=[
            MetricViewOut(
                id=mv.id,
                project_id=mv.project_id,
                logical_name=mv.logical_name,
                physical_name=mv.physical_name,
                catalog_name=mv.catalog_name,
                schema_name=mv.schema_name,
                source_entity_id=mv.source_entity_id,
                description=mv.description,
                dimensions=json.loads(mv.dimensions_json or "[]"),
                measures=json.loads(mv.measures_json or "[]"),
                joins=json.loads(mv.joins_json or "[]"),
                filters=json.loads(mv.filters_json or "[]"),
                pos_x=mv.pos_x,
                pos_y=mv.pos_y,
            )
            for mv in p.metric_views
        ],
    )


def _serialize_snapshot_meta(s: ModelVersionSnapshot) -> dict:
    return {
        "id": s.id,
        "project_id": s.project_id,
        "version_tag": s.version_tag,
        "revision": s.revision,
        "label": s.label,
        "status_at_snapshot": s.status_at_snapshot,
        "created_by": s.created_by,
        "entity_count": s.entity_count,
        "relationship_count": s.relationship_count,
        "mapping_count": s.mapping_count,
        "metric_view_count": s.metric_view_count,
        "created_at": s.created_at,
    }


@router.get("", response_model=list[ProjectSummary])
def list_projects(db: Session = Depends(get_db)):
    projects = db.query(Project).order_by(Project.updated_at.desc()).all()
    return [
        ProjectSummary(
            id=p.id,
            name=p.name,
            slug=p.slug,
            domain=p.domain,
            target_platform=normalize_platform(p.target_platform),
            description=p.description,
            source_summary=p.source_summary,
            status=p.status,
            version_tag=p.version_tag,
            revision=p.revision or 1,
            locked_by=p.locked_by or "",
            locked_at=p.locked_at,
            is_published=p.is_published,
            published_slug=p.published_slug,
            created_by=p.created_by,
            entity_count=len(p.entities),
            mapping_count=len(p.mappings),
            metric_view_count=len(p.metric_views),
            updated_at=p.updated_at,
        )
        for p in projects
    ]


@router.post("", response_model=ProjectDetail)
def create_project(payload: ProjectCreate, request: Request, db: Session = Depends(get_db)):
    base_slug = _slugify(payload.name)
    slug = base_slug
    counter = 1
    while db.query(Project).filter((Project.slug == slug) | (Project.published_slug == slug)).first():
        counter += 1
        slug = f"{base_slug}-{counter}"

    user = require_user(request)
    creator = resolve_verified_actor(request, payload.created_by)
    p = Project(
        name=payload.name,
        slug=slug,
        published_slug=slug,
        domain=payload.domain,
        target_platform=normalize_platform(payload.target_platform),
        description=payload.description,
        source_summary=payload.source_summary,
        created_by=creator,
        created_by_user_id=None if is_demo_persona_switcher_enabled() else user.user_id,
        status="DRAFT",
        revision=1,
        is_published=False,
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return serialize_project_detail(p)


@router.get("/platforms")
def get_supported_platforms():
    """Returns all supported target physical platforms and their native datatype catalogs."""
    return {"platforms": list_supported_platforms()}


def _assert_valid_platform_columns(columns: list[Any], target_platform: str) -> None:
    platform = normalize_platform(target_platform)
    bad = []
    for c in columns:
        dt = getattr(c, "data_type", None) if not isinstance(c, dict) else c.get("data_type")
        cname = getattr(c, "physical_name", "") if not isinstance(c, dict) else c.get("physical_name", "")
        chk = validate_datatype(dt or "STRING", platform)
        if not chk["valid"]:
            bad.append(f"'{cname}': {chk['message']}")
    if bad:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid physical datatype(s) for target platform '{PLATFORM_METADATA[platform]['short_label']}': "
            + "; ".join(bad[:6]),
        )


def _clone_project_for_platform(
    db: Session,
    source_project: Project,
    target_platform: str,
    new_name: str,
    actor: str,
) -> tuple[Project, list[dict[str, str]]]:
    plat = normalize_platform(target_platform)
    base_slug = _slugify(new_name)
    slug = base_slug
    counter = 1
    while db.query(Project).filter((Project.slug == slug) | (Project.published_slug == slug)).first():
        counter += 1
        slug = f"{base_slug}-{counter}"

    cloned = Project(
        name=new_name,
        slug=slug,
        published_slug=slug,
        domain=source_project.domain,
        target_platform=plat,
        description=source_project.description or f"Retargeted from '{source_project.name}' ({source_project.target_platform}) to {plat}.",
        source_summary=source_project.source_summary,
        created_by=actor or source_project.created_by,
        status="DRAFT",
        version_tag="v1.0.0",
        revision=1,
        is_published=False,
    )
    db.add(cloned)
    db.flush()

    conversions: list[dict[str, str]] = []
    ent_id_map: dict[str, str] = {}

    for ent in source_project.entities:
        new_ent = Entity(
            project_id=cloned.id,
            layer=ent.layer,
            table_kind=ent.table_kind,
            logical_name=ent.logical_name,
            physical_name=ent.physical_name,
            catalog_name=ent.catalog_name,
            schema_name=ent.schema_name,
            description=ent.description,
            source_system=ent.source_system,
            source_format=ent.source_format,
            subject_area=ent.subject_area,
            scd_type=ent.scd_type,
            liquid_clustering_json=ent.liquid_clustering_json,
            tags_json=ent.tags_json,
            pos_x=ent.pos_x,
            pos_y=ent.pos_y,
        )
        db.add(new_ent)
        db.flush()
        ent_id_map[ent.id] = new_ent.id

        for col in ent.columns:
            mapped, changed, reason = translate_datatype(col.data_type, plat)
            if changed:
                conversions.append(
                    {
                        "table": ent.physical_name,
                        "column": col.physical_name,
                        "from": col.data_type,
                        "to": mapped,
                        "reason": reason,
                    }
                )
            db.add(
                ColumnDef(
                    entity_id=new_ent.id,
                    ordinal=col.ordinal,
                    logical_name=col.logical_name,
                    physical_name=col.physical_name,
                    data_type=mapped,
                    nullable=col.nullable,
                    is_pk=col.is_pk,
                    is_fk=col.is_fk,
                    is_pii=col.is_pii,
                    default_value=col.default_value,
                    description=col.description,
                    source_path=col.source_path,
                )
            )

    for r in source_project.relationships:
        if r.parent_entity_id in ent_id_map and r.child_entity_id in ent_id_map:
            db.add(
                Relationship(
                    project_id=cloned.id,
                    name=r.name,
                    parent_entity_id=ent_id_map[r.parent_entity_id],
                    parent_column=r.parent_column,
                    child_entity_id=ent_id_map[r.child_entity_id],
                    child_column=r.child_column,
                    cardinality=r.cardinality,
                    rely=r.rely,
                    description=r.description,
                )
            )

    for m in source_project.mappings:
        if m.source_entity_id in ent_id_map and m.target_entity_id in ent_id_map:
            db.add(
                ColumnMapping(
                    project_id=cloned.id,
                    mapping_stage=m.mapping_stage,
                    source_entity_id=ent_id_map[m.source_entity_id],
                    source_column_name=m.source_column_name,
                    target_entity_id=ent_id_map[m.target_entity_id],
                    target_column_name=m.target_column_name,
                    transformation_rule=m.transformation_rule,
                    dq_rule=m.dq_rule,
                    notes=m.notes,
                )
            )

    for mv in source_project.metric_views:
        db.add(
            MetricView(
                project_id=cloned.id,
                logical_name=mv.logical_name,
                physical_name=mv.physical_name,
                catalog_name=mv.catalog_name,
                schema_name=mv.schema_name,
                source_entity_id=ent_id_map.get(mv.source_entity_id) if mv.source_entity_id else None,
                description=mv.description,
                dimensions_json=mv.dimensions_json,
                measures_json=mv.measures_json,
                joins_json=mv.joins_json,
                filters_json=mv.filters_json,
                pos_x=mv.pos_x,
                pos_y=mv.pos_y,
            )
        )

    db.commit()
    db.refresh(cloned)
    return cloned, conversions


@router.get("/{project_id}/platform-audit")
def platform_datatype_audit(project_id: str, platform: str | None = None, db: Session = Depends(get_db)):
    """Audits every column's physical datatype against the model's target platform (or a preview platform)."""
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    return audit_project_datatypes(p, platform or p.target_platform)


@router.post("/{project_id}/retarget-platform")
def retarget_project_platform(
    project_id: str,
    payload: RetargetPlatformIn,
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Erwin-style 'Change Target Server / Retarget Physical Model':
      - dry_run=True: preview exact physical datatype conversions without mutating anything.
      - mode='in_place': converts this DRAFT model's target_platform and maps incompatible columns in place.
      - mode='clone': clones this model into a brand-new DRAFT model targeting the new platform (works even on APPROVED models).
    """
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")

    target_plat = normalize_platform(payload.target_platform)
    mode = (payload.mode or "in_place").strip().lower()
    if mode not in ("in_place", "clone"):
        raise HTTPException(status_code=400, detail="mode must be 'in_place' or 'clone'.")

    audit = audit_project_datatypes(p, target_plat)
    if payload.dry_run:
        return {
            "dry_run": True,
            "mode": mode,
            "current_platform": normalize_platform(p.target_platform),
            "target_platform": target_plat,
            "platform_label": PLATFORM_METADATA[target_plat]["label"],
            "conversions_count": audit["invalid_columns"],
            "conversions": audit["conversions"],
        }

    actor = resolve_verified_actor(request, payload.actor_name)

    if mode == "clone":
        clone_name = (payload.new_model_name or "").strip() or f"{p.name} ({PLATFORM_METADATA[target_plat]['short_label']})"
        cloned, conversions = _clone_project_for_platform(db, p, target_plat, clone_name, actor)
        return {
            "dry_run": False,
            "mode": "clone",
            "source_project_id": p.id,
            "target_platform": target_plat,
            "conversions_count": len(conversions),
            "conversions": conversions,
            "project": serialize_project_detail(cloned),
        }

    # mode == "in_place"
    if p.status == "APPROVED":
        raise HTTPException(
            status_code=403,
            detail="Cannot retarget an APPROVED model in place. Use mode='clone' to create a platform-specific copy, or re-open as Draft first.",
        )
    _assert_lock_or_revision(p, actor)

    old_plat = normalize_platform(p.target_platform)
    conversions: list[dict[str, str]] = []
    for ent in p.entities:
        for col in ent.columns:
            mapped, changed, reason = translate_datatype(col.data_type, target_plat)
            if changed:
                conversions.append(
                    {
                        "table": ent.physical_name,
                        "column": col.physical_name,
                        "from": col.data_type,
                        "to": mapped,
                        "reason": reason,
                    }
                )
                col.data_type = mapped

    p.target_platform = target_plat
    rev = _bump_revision(p)
    db.commit()
    db.refresh(p)
    realtime_hub.publish(
        p.id,
        event_type="model_updated",
        actor=actor,
        source="studio",
        summary=f"{actor} retargeted physical model {old_plat.upper()} -> {target_plat.upper()} ({len(conversions)} types converted)",
        revision=rev,
    )
    return {
        "dry_run": False,
        "mode": "in_place",
        "previous_platform": old_plat,
        "target_platform": target_plat,
        "conversions_count": len(conversions),
        "conversions": conversions,
        "project": serialize_project_detail(p),
    }


@router.get("/{project_id}", response_model=ProjectDetail)
def get_project(project_id: str, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    return serialize_project_detail(p)


@router.delete("/{project_id}")
def delete_project(project_id: str, request: Request, db: Session = Depends(get_db)):
    user = require_user(request)
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    is_owner = (
        (bool(p.created_by_user_id) and bool(user.user_id) and p.created_by_user_id == user.user_id)
        or (
            (p.created_by or "").strip().lower()
            in {
                (user.display_name or "").strip().lower(),
                (user.email or "").strip().lower(),
                (user.username or "").strip().lower(),
            }
            - {""}
        )
    )
    if not user.is_admin and not is_owner:
        raise HTTPException(
            status_code=403,
            detail="Only the model owner or an admin can delete this model.",
        )
    db.delete(p)
    db.commit()
    return {"deleted": True, "id": project_id}


# =========================================================================
# Real-Time Multi-User Collaboration: SSE Stream, Presence & Checkout Locks
# =========================================================================


@router.get("/{project_id}/events")
async def stream_project_events(project_id: str, request: Request):
    """Server-Sent Events stream pushing live model edits, MCP IDE mutations, locks, and presence."""
    q = realtime_hub.subscribe(project_id)

    async def event_gen():
        try:
            hello = {
                "project_id": project_id,
                "event_type": "connected",
                "actor": "system",
                "source": "system",
                "summary": "Live collaboration stream active",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "payload": {
                    "peers": realtime_hub.get_presence(project_id),
                    "recent_events": realtime_hub.get_recent_events(project_id, limit=10),
                },
            }
            yield realtime_hub.format_sse(hello)
            while True:
                if await request.is_disconnected():
                    break
                try:
                    evt = await asyncio.wait_for(q.get(), timeout=20.0)
                    yield realtime_hub.format_sse(evt)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            realtime_hub.unsubscribe(project_id, q)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{project_id}/presence")
def get_project_presence(project_id: str, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    return {
        "project_id": p.id,
        "revision": p.revision or 1,
        "locked_by": p.locked_by or "",
        "locked_at": p.locked_at,
        "peers": realtime_hub.get_presence(p.id),
        "recent_events": realtime_hub.get_recent_events(p.id, limit=10),
    }


@router.post("/{project_id}/presence")
def post_project_presence(project_id: str, payload: PresenceHeartbeatIn, request: Request, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    actor = resolve_verified_actor(request, payload.user_name)
    peers = realtime_hub.heartbeat_presence(
        project_id=p.id,
        client_id=payload.client_id,
        user_name=actor,
        role=payload.role,
        source=payload.source,
        active_entity_id=payload.active_entity_id,
    )
    return {"project_id": p.id, "revision": p.revision or 1, "locked_by": p.locked_by or "", "peers": peers}


@router.delete("/{project_id}/presence/{client_id}")
def delete_project_presence(project_id: str, client_id: str):
    realtime_hub.remove_presence(project_id, client_id)
    return {"ok": True}


@router.post("/{project_id}/lock")
def acquire_model_lock(project_id: str, payload: ModelLockIn, request: Request, db: Session = Depends(get_db)):
    """Erwin Model Mart-style Checkout Lock: prevents conflicting concurrent edits on a DRAFT model."""
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    actor = resolve_verified_actor(request, payload.actor_name)
    if p.locked_by and p.locked_by.strip().lower() != actor.strip().lower() and not payload.force:
        raise HTTPException(
            status_code=423,
            detail=f"Model is already checked out by {p.locked_by}. Pass force=true to take over the lock.",
        )
    p.locked_by = actor
    p.locked_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(p)
    realtime_hub.publish(
        p.id,
        event_type="lock_changed",
        actor=actor,
        source="studio",
        summary=f"{actor} checked out (locked) model for editing",
        revision=p.revision or 1,
        payload={"locked_by": p.locked_by, "locked_at": p.locked_at},
    )
    return {"locked": True, "locked_by": p.locked_by, "locked_at": p.locked_at, "revision": p.revision or 1}


@router.delete("/{project_id}/lock")
def release_model_lock(project_id: str, request: Request, actor_name: str = "", force: bool = False, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    actor = resolve_verified_actor(request, actor_name)
    if p.locked_by and p.locked_by.strip().lower() != actor.strip().lower() and not force:
        raise HTTPException(
            status_code=403,
            detail=f"Only {p.locked_by} can release this checkout lock (or use force=true).",
        )
    prev = p.locked_by
    p.locked_by = ""
    p.locked_at = None
    db.commit()
    db.refresh(p)
    realtime_hub.publish(
        p.id,
        event_type="lock_changed",
        actor=actor,
        source="studio",
        summary=f"{actor} released checkout lock" + (f" (previously {prev})" if prev else ""),
        revision=p.revision or 1,
        payload={"locked_by": "", "locked_at": None},
    )
    return {"locked": False, "locked_by": "", "revision": p.revision or 1}


# =========================================================================
# Complete Compare: Immutable Version Snapshots, Visual Diff & Rollback
# =========================================================================


@router.get("/{project_id}/snapshots")
def list_model_snapshots(project_id: str, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    snaps = (
        db.query(ModelVersionSnapshot)
        .filter(ModelVersionSnapshot.project_id == p.id)
        .order_by(ModelVersionSnapshot.created_at.desc())
        .all()
    )
    # Auto-seed initial baseline snapshot for pre-seeded / already-approved projects if none exists
    if not snaps and len(p.entities) > 0:
        s = capture_project_snapshot(
            db,
            p,
            label=f"{p.version_tag} Baseline ({p.status})",
            created_by=p.created_by or "System",
        )
        db.commit()
        db.refresh(s)
        snaps = [s]
    return [_serialize_snapshot_meta(s) for s in snaps]


@router.post("/{project_id}/snapshots")
def create_model_snapshot(project_id: str, payload: SnapshotCreateIn, request: Request, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    actor = resolve_verified_actor(request, payload.created_by)
    snap = capture_project_snapshot(db, p, label=payload.label, created_by=actor)
    db.commit()
    db.refresh(snap)
    realtime_hub.publish(
        p.id,
        event_type="snapshot_created",
        actor=actor,
        source="studio",
        summary=f"Captured version snapshot '{snap.label}'",
        revision=p.revision or 1,
        payload=_serialize_snapshot_meta(snap),
    )
    return _serialize_snapshot_meta(snap)


@router.get("/{project_id}/compare")
def compare_model_versions(
    project_id: str,
    base_snapshot_id: str | None = None,
    target_snapshot_id: str | None = None,
    dialect: str = "databricks",
    target_env: str = "dev",
    db: Session = Depends(get_db),
):
    """
    Erwin-style Complete Compare: diffs any baseline snapshot against another snapshot
    or the current live workspace state and outputs dialect-aware ALTER TABLE migration SQL.
    """
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")

    snaps = (
        db.query(ModelVersionSnapshot)
        .filter(ModelVersionSnapshot.project_id == p.id)
        .order_by(ModelVersionSnapshot.created_at.desc())
        .all()
    )

    if base_snapshot_id:
        base_snap = next((s for s in snaps if s.id == base_snapshot_id), None)
        if not base_snap:
            raise HTTPException(status_code=404, detail="Baseline snapshot not found")
    elif snaps:
        base_snap = snaps[0]
    else:
        base_snap = None

    if base_snap:
        base_state = json.loads(base_snap.snapshot_json)
        base_label = f"{base_snap.label} (r{base_snap.revision})"
    else:
        base_state = {"entities": [], "relationships": [], "mappings": [], "metric_views": []}
        base_label = "Empty Baseline"

    if target_snapshot_id and target_snapshot_id != "current":
        tgt_snap = next((s for s in snaps if s.id == target_snapshot_id), None)
        if not tgt_snap:
            raise HTTPException(status_code=404, detail="Target snapshot not found")
        target_state = json.loads(tgt_snap.snapshot_json)
        target_label = f"{tgt_snap.label} (r{tgt_snap.revision})"
    else:
        target_state = project_to_snapshot_dict(p)
        target_label = f"Current Workspace ({p.version_tag} · {p.status} · r{p.revision or 1})"

    return compute_model_diff(
        base_state=base_state,
        target_state=target_state,
        base_label=base_label,
        target_label=target_label,
        dialect=dialect,
        target_env=target_env,
    )


@router.post("/{project_id}/snapshots/{snapshot_id}/restore")
def restore_model_snapshot(project_id: str, snapshot_id: str, request: Request, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    if p.status == "APPROVED":
        raise HTTPException(
            status_code=403,
            detail="Cannot restore an APPROVED model directly. Re-open as a new draft revision first.",
        )
    snap = (
        db.query(ModelVersionSnapshot)
        .filter(ModelVersionSnapshot.id == snapshot_id, ModelVersionSnapshot.project_id == p.id)
        .first()
    )
    if not snap:
        raise HTTPException(status_code=404, detail="Snapshot not found")

    user = get_request_user(request)
    counts = restore_project_from_snapshot(db, p, snap)
    realtime_hub.publish(
        p.id,
        event_type="model_updated",
        actor=user.email or user.display_name,
        source="studio",
        summary=f"Restored model from snapshot '{snap.label}'",
        revision=p.revision or 1,
    )
    return {
        "restored_from": _serialize_snapshot_meta(snap),
        "summary": counts,
        "project": serialize_project_detail(p),
    }


# =========================================================================
# Governance & Peer Review Workflow
# =========================================================================


@router.patch("/{project_id}/publish")
def toggle_publish(project_id: str, is_published: bool = True, db: Session = Depends(get_db)):
    """
    Toggles Business Portal visibility for an already-APPROVED model.
    Cannot be used to set or bypass APPROVED status — peer review via POST /review is mandatory.
    """
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    if is_published and p.status != "APPROVED":
        raise HTTPException(
            status_code=403,
            detail="Model must be peer-reviewed and APPROVED before publishing to the Business Portal.",
        )
    p.is_published = is_published
    db.commit()
    db.refresh(p)
    return {
        "id": p.id,
        "is_published": p.is_published,
        "published_slug": p.published_slug,
        "status": p.status,
    }


def _compute_project_compliance(project: Project, db: Session) -> int:
    ws = get_or_create_settings(db)
    stds = ensure_complete_standards(json.loads(ws.naming_standards_json or "{}"))
    if not project.entities:
        return 100
    plat = normalize_platform(project.target_platform)
    scores = [lint_entity(serialize_entity(e).model_dump(), stds, target_platform=plat)["score"] for e in project.entities]
    return round(sum(scores) / len(scores))


def _serialize_reviews(project: Project, compliance_score: int) -> dict:
    return {
        "project_id": project.id,
        "project_name": project.name,
        "target_platform": normalize_platform(project.target_platform),
        "owner": project.created_by,
        "status": project.status,
        "version_tag": project.version_tag,
        "revision": project.revision or 1,
        "locked_by": project.locked_by or "",
        "is_published": project.is_published,
        "published_slug": project.published_slug,
        "compliance_score": compliance_score,
        "entity_count": len(project.entities),
        "relationship_count": len(project.relationships),
        "mapping_count": len(project.mappings),
        "metric_view_count": len(project.metric_views),
        "reviews": [
            {
                "id": r.id,
                "action": r.action,
                "actor_name": r.actor_name,
                "actor_role": r.actor_role,
                "comment": r.comment,
                "compliance_score": r.compliance_score,
                "created_at": r.created_at,
            }
            for r in project.reviews
        ],
    }


@router.get("/{project_id}/reviews")
def get_model_reviews(project_id: str, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    score = _compute_project_compliance(p, db)
    return _serialize_reviews(p, score)


@router.post("/{project_id}/submit-review")
def submit_model_for_review(project_id: str, payload: ModelSubmitReviewIn, request: Request, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    if len(p.entities) == 0:
        raise HTTPException(status_code=400, detail="Cannot submit an empty model for review. Add at least one table first.")
    if p.status == "APPROVED":
        raise HTTPException(status_code=400, detail="Model is already APPROVED. Re-open as a new draft revision first.")

    user = require_user(request)
    owner = resolve_verified_actor(request, payload.submitted_by)
    p.created_by = owner
    if not is_demo_persona_switcher_enabled() and user.user_id:
        p.created_by_user_id = user.user_id
    p.status = "IN_REVIEW"
    score = _compute_project_compliance(p, db)
    db.add(
        ModelReview(
            project_id=p.id,
            action="SUBMITTED",
            actor_name=owner,
            actor_role="Model Owner",
            comment=payload.comment.strip() or "Submitted for peer architect review.",
            compliance_score=score,
        )
    )
    db.commit()
    db.refresh(p)
    realtime_hub.publish(
        p.id,
        event_type="status_changed",
        actor=owner,
        source="studio",
        summary=f"{owner} submitted {p.version_tag} for peer review",
        revision=p.revision or 1,
        payload={"status": p.status},
    )
    return _serialize_reviews(p, score)


@router.post("/{project_id}/review")
def review_model(project_id: str, payload: ModelReviewDecisionIn, request: Request, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    if p.status != "IN_REVIEW":
        raise HTTPException(
            status_code=400,
            detail=f"Model must be in IN_REVIEW status to be reviewed (current status: {p.status}).",
        )

    user = require_user(request)
    reviewer = resolve_verified_actor(request, payload.reviewer_name)
    same_owner_id = (
        not is_demo_persona_switcher_enabled()
        and bool(user.user_id)
        and bool(p.created_by_user_id)
        and user.user_id == p.created_by_user_id
    )
    if same_owner_id or reviewer.lower() == (p.created_by or "").strip().lower():
        raise HTTPException(
            status_code=403,
            detail=f"Separation of duties: model owner ({p.created_by}) cannot approve their own model. Switch to another architect/data modeler to review.",
        )

    decision = payload.decision.strip().upper()
    if decision not in ("APPROVED", "CHANGES_REQUESTED"):
        raise HTTPException(status_code=400, detail="Decision must be APPROVED or CHANGES_REQUESTED.")

    score = _compute_project_compliance(p, db)
    if decision == "APPROVED":
        # Strict platform physical datatype gate: never approve a model with invalid native datatypes!
        dt_audit = audit_project_datatypes(p, p.target_platform)
        if not dt_audit["all_valid"]:
            sample_errs = "; ".join(
                f"{c['table']}.{c['column']} ({c['current_type']} -> {c['suggested_type']})"
                for c in dt_audit["conversions"][:5]
            )
            raise HTTPException(
                status_code=422,
                detail=f"Cannot approve model: {dt_audit['invalid_columns']} column(s) use invalid datatypes for {dt_audit['platform_label']} ({sample_errs}). Fix or Retarget Platform first.",
            )
        p.status = "APPROVED"
        p.is_published = True
        p.locked_by = ""
        p.locked_at = None
        # Automatically capture an immutable version snapshot on every APPROVED milestone!
        capture_project_snapshot(
            db,
            p,
            label=f"{p.version_tag} Approved by {reviewer}",
            created_by=reviewer,
        )
    else:
        p.status = "DRAFT"
        p.is_published = False

    db.add(
        ModelReview(
            project_id=p.id,
            action=decision,
            actor_name=reviewer,
            actor_role=payload.reviewer_role.strip() or "Peer Data Architect",
            comment=payload.comment.strip()
            or ("Approved for Databricks deployment & publishing." if decision == "APPROVED" else "Changes requested."),
            compliance_score=score,
        )
    )
    db.commit()
    db.refresh(p)
    realtime_hub.publish(
        p.id,
        event_type="status_changed",
        actor=reviewer,
        source="studio",
        summary=f"{reviewer} marked model {decision} ({p.version_tag})",
        revision=p.revision or 1,
        payload={"status": p.status, "version_tag": p.version_tag},
    )
    return _serialize_reviews(p, score)


@router.post("/{project_id}/reopen-draft")
def reopen_model_as_draft(project_id: str, payload: ModelReopenIn, request: Request, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")

    user = require_user(request)
    actor = resolve_verified_actor(request, payload.actor_name)
    # Ensure a baseline snapshot exists before mutating a previously approved version
    if p.status == "APPROVED":
        existing_snap = (
            db.query(ModelVersionSnapshot)
            .filter(ModelVersionSnapshot.project_id == p.id, ModelVersionSnapshot.version_tag == p.version_tag)
            .first()
        )
        if not existing_snap:
            capture_project_snapshot(db, p, label=f"{p.version_tag} Pre-Reopen Baseline", created_by=actor)

    m = re.match(r"^v?(\d+)\.(\d+)\.(\d+)$", (p.version_tag or "v1.0.0").strip())
    if m:
        p.version_tag = f"v{int(m.group(1))}.{int(m.group(2)) + 1}.0"
    p.status = "DRAFT"
    p.is_published = False
    p.created_by = actor or p.created_by
    if not is_demo_persona_switcher_enabled() and user.user_id:
        p.created_by_user_id = user.user_id
    _bump_revision(p)
    score = _compute_project_compliance(p, db)
    db.add(
        ModelReview(
            project_id=p.id,
            action="REOPENED",
            actor_name=actor or p.created_by,
            actor_role="Model Owner",
            comment=payload.comment.strip() or f"Re-opened as {p.version_tag} DRAFT for revisions.",
            compliance_score=score,
        )
    )
    db.commit()
    db.refresh(p)
    realtime_hub.publish(
        p.id,
        event_type="status_changed",
        actor=actor,
        source="studio",
        summary=f"{actor} opened new draft revision {p.version_tag}",
        revision=p.revision or 1,
        payload={"status": p.status, "version_tag": p.version_tag},
    )
    return _serialize_reviews(p, score)


# =========================================================================
# Canvas Layout & Entity / Relationship / Mapping CRUD (With Concurrency)
# =========================================================================


@router.patch("/{project_id}/layout")
def save_layout(project_id: str, payload: LayoutPatch, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    for ent in p.entities:
        if ent.id in payload.positions:
            ent.pos_x = payload.positions[ent.id].get("x", ent.pos_x)
            ent.pos_y = payload.positions[ent.id].get("y", ent.pos_y)
    for mv in p.metric_views:
        mv_key = f"mv:{mv.id}"
        if mv_key in payload.positions:
            mv.pos_x = payload.positions[mv_key].get("x", mv.pos_x)
            mv.pos_y = payload.positions[mv_key].get("y", mv.pos_y)
        elif mv.id in payload.positions:
            mv.pos_x = payload.positions[mv.id].get("x", mv.pos_x)
            mv.pos_y = payload.positions[mv.id].get("y", mv.pos_y)
    db.commit()
    return {"saved": True}


@router.post("/{project_id}/entities", response_model=EntityOut)
def create_entity(project_id: str, payload: EntityIn, request: Request, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    actor = get_request_user(request).display_name
    _assert_lock_or_revision(p, actor)
    _assert_valid_platform_columns(payload.columns, p.target_platform)

    ent = Entity(
        project_id=project_id,
        layer=payload.layer,
        table_kind=payload.table_kind,
        logical_name=payload.logical_name,
        physical_name=payload.physical_name,
        catalog_name=payload.catalog_name,
        schema_name=payload.schema_name,
        description=payload.description,
        source_system=payload.source_system,
        source_format=payload.source_format,
        subject_area=payload.subject_area,
        scd_type=payload.scd_type,
        liquid_clustering_json=json.dumps(payload.liquid_clustering),
        tags_json=json.dumps(payload.tags),
        pos_x=payload.pos_x,
        pos_y=payload.pos_y,
    )
    db.add(ent)
    db.flush()
    for idx, c in enumerate(payload.columns):
        db.add(
            ColumnDef(
                entity_id=ent.id,
                ordinal=c.ordinal if c.ordinal is not None else idx,
                logical_name=c.logical_name,
                physical_name=c.physical_name,
                data_type=c.data_type,
                nullable=c.nullable,
                is_pk=c.is_pk,
                is_fk=c.is_fk,
                is_pii=c.is_pii,
                default_value=c.default_value,
                description=c.description,
                source_path=c.source_path,
            )
        )
    rev = _bump_revision(p)
    db.commit()
    db.refresh(ent)
    realtime_hub.publish(
        p.id,
        event_type="model_updated",
        actor=actor,
        source="studio",
        summary=f"{actor} added table [{ent.layer}] {ent.physical_name}",
        revision=rev,
    )
    return serialize_entity(ent)


@router.put("/{project_id}/entities/{entity_id}", response_model=EntityOut)
def update_entity(project_id: str, entity_id: str, payload: EntityUpdate, request: Request, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    actor = resolve_verified_actor(request, payload.actor_name)
    _assert_lock_or_revision(p, actor, expected_revision=payload.expected_revision)

    ent = db.query(Entity).filter(Entity.id == entity_id, Entity.project_id == project_id).first()
    if not ent:
        raise HTTPException(status_code=404, detail="Entity not found")

    for field in (
        "layer",
        "table_kind",
        "logical_name",
        "physical_name",
        "catalog_name",
        "schema_name",
        "description",
        "source_system",
        "source_format",
        "subject_area",
        "scd_type",
        "pos_x",
        "pos_y",
    ):
        val = getattr(payload, field)
        if val is not None:
            setattr(ent, field, val)
    if payload.liquid_clustering is not None:
        ent.liquid_clustering_json = json.dumps(payload.liquid_clustering)
    if payload.tags is not None:
        ent.tags_json = json.dumps(payload.tags)

    if payload.columns is not None:
        _assert_valid_platform_columns(payload.columns, p.target_platform)
        db.query(ColumnDef).filter(ColumnDef.entity_id == ent.id).delete()
        for idx, c in enumerate(payload.columns):
            db.add(
                ColumnDef(
                    entity_id=ent.id,
                    ordinal=c.ordinal if c.ordinal is not None else idx,
                    logical_name=c.logical_name,
                    physical_name=c.physical_name,
                    data_type=c.data_type,
                    nullable=c.nullable,
                    is_pk=c.is_pk,
                    is_fk=c.is_fk,
                    is_pii=c.is_pii,
                    default_value=c.default_value,
                    description=c.description,
                    source_path=c.source_path,
                )
            )

    rev = _bump_revision(p)
    db.commit()
    db.refresh(ent)
    realtime_hub.publish(
        p.id,
        event_type="model_updated",
        actor=actor,
        source="studio",
        summary=f"{actor} updated table {ent.physical_name}",
        revision=rev,
    )
    return serialize_entity(ent)


@router.delete("/{project_id}/entities/{entity_id}")
def delete_entity(project_id: str, entity_id: str, request: Request, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    actor = get_request_user(request).display_name
    _assert_lock_or_revision(p, actor)
    _assert_valid_platform_columns(payload.columns, p.target_platform)

    ent = db.query(Entity).filter(Entity.id == entity_id, Entity.project_id == project_id).first()
    if not ent:
        raise HTTPException(status_code=404, detail="Entity not found")
    tname = ent.physical_name
    db.delete(ent)
    rev = _bump_revision(p)
    db.commit()
    realtime_hub.publish(
        p.id,
        event_type="model_updated",
        actor=actor,
        source="studio",
        summary=f"{actor} deleted table {tname}",
        revision=rev,
    )
    return {"deleted": True, "revision": rev}


@router.post("/{project_id}/relationships", response_model=RelationshipOut)
def create_relationship(project_id: str, payload: RelationshipIn, request: Request, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    actor = get_request_user(request).display_name
    _assert_lock_or_revision(p, actor)
    _assert_valid_platform_columns(payload.columns, p.target_platform)

    rel = Relationship(project_id=project_id, **payload.model_dump())
    db.add(rel)
    rev = _bump_revision(p)
    db.commit()
    db.refresh(rel)
    realtime_hub.publish(
        p.id,
        event_type="model_updated",
        actor=actor,
        source="studio",
        summary=f"{actor} linked relationship {rel.name or rel.parent_column}",
        revision=rev,
    )
    return RelationshipOut(
        id=rel.id,
        project_id=rel.project_id,
        name=rel.name,
        parent_entity_id=rel.parent_entity_id,
        parent_column=rel.parent_column,
        child_entity_id=rel.child_entity_id,
        child_column=rel.child_column,
        cardinality=rel.cardinality,
        rely=rel.rely,
        description=rel.description,
    )


@router.delete("/{project_id}/relationships/{rel_id}")
def delete_relationship(project_id: str, rel_id: str, request: Request, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    actor = get_request_user(request).display_name
    _assert_lock_or_revision(p, actor)
    _assert_valid_platform_columns(payload.columns, p.target_platform)

    rel = db.query(Relationship).filter(Relationship.id == rel_id, Relationship.project_id == project_id).first()
    if not rel:
        raise HTTPException(status_code=404, detail="Relationship not found")
    db.delete(rel)
    rev = _bump_revision(p)
    db.commit()
    realtime_hub.publish(
        p.id,
        event_type="model_updated",
        actor=actor,
        source="studio",
        summary=f"{actor} removed FK relationship",
        revision=rev,
    )
    return {"deleted": True, "id": rel_id, "revision": rev}


@router.post("/{project_id}/mappings", response_model=ColumnMappingOut)
def create_mapping(project_id: str, payload: ColumnMappingIn, db: Session = Depends(get_db)):
    m = ColumnMapping(project_id=project_id, **payload.model_dump())
    db.add(m)
    db.commit()
    db.refresh(m)
    return ColumnMappingOut(
        id=m.id,
        project_id=m.project_id,
        mapping_stage=m.mapping_stage,
        source_entity_id=m.source_entity_id,
        source_column_name=m.source_column_name,
        target_entity_id=m.target_entity_id,
        target_column_name=m.target_column_name,
        transformation_rule=m.transformation_rule,
        dq_rule=m.dq_rule,
        notes=m.notes,
    )


@router.post("/{project_id}/metric-views", response_model=MetricViewOut)
def create_metric_view(project_id: str, payload: MetricViewIn, db: Session = Depends(get_db)):
    mv = MetricView(
        project_id=project_id,
        logical_name=payload.logical_name,
        physical_name=payload.physical_name,
        catalog_name=payload.catalog_name,
        schema_name=payload.schema_name,
        source_entity_id=payload.source_entity_id,
        description=payload.description,
        dimensions_json=json.dumps(payload.dimensions),
        measures_json=json.dumps(payload.measures),
        joins_json=json.dumps(payload.joins),
        filters_json=json.dumps(payload.filters),
        pos_x=payload.pos_x,
        pos_y=payload.pos_y,
    )
    db.add(mv)
    db.commit()
    db.refresh(mv)
    return MetricViewOut(
        id=mv.id,
        project_id=mv.project_id,
        logical_name=mv.logical_name,
        physical_name=mv.physical_name,
        catalog_name=mv.catalog_name,
        schema_name=mv.schema_name,
        source_entity_id=mv.source_entity_id,
        description=mv.description,
        dimensions=json.loads(mv.dimensions_json),
        measures=json.loads(mv.measures_json),
        joins=json.loads(mv.joins_json),
        filters=json.loads(mv.filters_json),
        pos_x=mv.pos_x,
        pos_y=mv.pos_y,
    )
