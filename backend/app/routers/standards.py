import csv
import io
import json
from datetime import datetime, timezone
from typing import Any
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from sqlalchemy.orm import Session

from app.auth import require_admin, resolve_verified_actor
from app.database import get_db
from app.models import StandardsApproval, StandardsChangeRequest
from app.schemas import GovernancePolicyUpdate, StandardsChangeRequestIn, StandardsReviewIn
from app.seed import get_or_create_settings
from app.services.naming_engine import (
    bump_standards_version,
    compute_standards_diff,
    ensure_complete_standards,
)

router = APIRouter(prefix="/api/standards", tags=["standards-governance"])


def _serialize_cr(cr: StandardsChangeRequest) -> dict[str, Any]:
    approved_count = sum(1 for a in cr.approvals if a.decision == "APPROVED")
    rejected_count = sum(1 for a in cr.approvals if a.decision == "REJECTED")
    return {
        "id": cr.id,
        "title": cr.title,
        "rationale": cr.rationale,
        "proposed_by": cr.proposed_by,
        "status": cr.status,
        "min_approvals": cr.min_approvals,
        "approved_count": approved_count,
        "rejected_count": rejected_count,
        "base_version": cr.base_version,
        "target_version": cr.target_version,
        "diff_summary": json.loads(cr.diff_summary_json or "[]"),
        "proposed_standards": json.loads(cr.proposed_standards_json or "{}"),
        "approvals": [
            {
                "id": a.id,
                "reviewer_name": a.reviewer_name,
                "reviewer_role": a.reviewer_role,
                "decision": a.decision,
                "comment": a.comment,
                "created_at": a.created_at,
            }
            for a in cr.approvals
        ],
        "created_at": cr.created_at,
        "resolved_at": cr.resolved_at,
    }


@router.get("/active")
def get_active_standards(db: Session = Depends(get_db)):
    ws = get_or_create_settings(db)
    active = ensure_complete_standards(json.loads(ws.naming_standards_json or "{}"))
    pending_count = (
        db.query(StandardsChangeRequest)
        .filter(StandardsChangeRequest.status == "PENDING_REVIEW")
        .count()
    )
    return {
        "version": ws.standards_version or "v2.0",
        "min_approvals": max(2, ws.standards_min_approvals or 2),
        "pending_change_requests": pending_count,
        "standards": active,
    }


@router.put("/governance-policy", dependencies=[Depends(require_admin)])
def update_governance_policy(payload: GovernancePolicyUpdate, db: Session = Depends(get_db)):
    ws = get_or_create_settings(db)
    ws.standards_min_approvals = max(2, payload.min_approvals)
    db.commit()
    return {
        "min_approvals": ws.standards_min_approvals,
        "message": f"Governance quorum set to {ws.standards_min_approvals} distinct architect approvals.",
    }


@router.get("/change-requests")
def list_change_requests(db: Session = Depends(get_db)):
    crs = (
        db.query(StandardsChangeRequest)
        .order_by(StandardsChangeRequest.created_at.desc())
        .limit(50)
        .all()
    )
    return [_serialize_cr(cr) for cr in crs]


@router.post("/change-requests")
def submit_change_request(payload: StandardsChangeRequestIn, request: Request, db: Session = Depends(get_db)):
    ws = get_or_create_settings(db)
    current = ensure_complete_standards(json.loads(ws.naming_standards_json or "{}"))
    proposed = ensure_complete_standards(payload.proposed_standards)

    # Keep top-level bronze_source_faithful synced with modeling_rules.bronze.source_faithful_naming
    if "modeling_rules" in proposed and "bronze" in proposed["modeling_rules"]:
        proposed["bronze_source_faithful"] = bool(
            proposed["modeling_rules"]["bronze"].get("source_faithful_naming", True)
        )

    diff = compute_standards_diff(current, proposed)
    if not diff:
        raise HTTPException(
            status_code=400,
            detail="No differences detected between your draft and the active published standards.",
        )

    quorum = max(2, ws.standards_min_approvals or 2)
    base_ver = ws.standards_version or "v2.0"
    target_ver = bump_standards_version(base_ver)
    proposer = resolve_verified_actor(request, payload.proposed_by)

    cr = StandardsChangeRequest(
        title=payload.title.strip() or f"Standards Update ({len(diff)} changes)",
        rationale=payload.rationale.strip(),
        proposed_by=proposer,
        status="PENDING_REVIEW",
        min_approvals=quorum,
        base_version=base_ver,
        target_version=target_ver,
        proposed_standards_json=json.dumps(proposed, indent=2),
        diff_summary_json=json.dumps(diff, indent=2),
    )
    db.add(cr)
    db.commit()
    db.refresh(cr)
    return _serialize_cr(cr)


@router.post("/change-requests/{cr_id}/review")
def review_change_request(cr_id: str, payload: StandardsReviewIn, request: Request, db: Session = Depends(get_db)):
    cr = db.query(StandardsChangeRequest).filter(StandardsChangeRequest.id == cr_id).first()
    if not cr:
        raise HTTPException(status_code=404, detail="Change request not found")
    if cr.status != "PENDING_REVIEW":
        raise HTTPException(status_code=400, detail=f"Change request is already {cr.status}.")

    reviewer = resolve_verified_actor(request, payload.reviewer_name)
    decision = payload.decision.strip().upper()
    if decision not in ("APPROVED", "REJECTED"):
        raise HTTPException(status_code=400, detail="Decision must be APPROVED or REJECTED.")

    # Strict Governance: Separation of Duties (Proposer cannot approve own change)
    if reviewer.lower() == cr.proposed_by.strip().lower():
        raise HTTPException(
            status_code=403,
            detail="Separation of duties: the architect who proposed this change cannot review or approve it. Switch to another architect reviewer.",
        )

    # Strict Governance: Distinct Reviewers (One vote per architect)
    if any(a.reviewer_name.strip().lower() == reviewer.lower() for a in cr.approvals):
        raise HTTPException(
            status_code=409,
            detail=f"{reviewer} has already submitted a review for this change request. A distinct second architect is required.",
        )

    vote = StandardsApproval(
        change_request_id=cr.id,
        reviewer_name=reviewer,
        reviewer_role=payload.reviewer_role.strip() or "Data Architect",
        decision=decision,
        comment=payload.comment.strip(),
    )
    db.add(vote)
    db.flush()
    db.refresh(cr)

    activated = False
    ws = get_or_create_settings(db)

    if decision == "REJECTED":
        cr.status = "REJECTED"
        cr.resolved_at = datetime.now(timezone.utc)
    else:
        approved_count = sum(1 for a in cr.approvals if a.decision == "APPROVED")
        if approved_count >= cr.min_approvals:
            cr.status = "APPROVED"
            cr.resolved_at = datetime.now(timezone.utc)
            ws.naming_standards_json = cr.proposed_standards_json
            ws.standards_version = bump_standards_version(ws.standards_version or "v2.0")
            cr.target_version = ws.standards_version
            activated = True

    db.commit()
    db.refresh(cr)
    return {
        "activated": activated,
        "active_version": ws.standards_version,
        "change_request": _serialize_cr(cr),
    }


@router.post("/change-requests/{cr_id}/cancel")
def cancel_change_request(cr_id: str, db: Session = Depends(get_db)):
    cr = db.query(StandardsChangeRequest).filter(StandardsChangeRequest.id == cr_id).first()
    if not cr:
        raise HTTPException(status_code=404, detail="Change request not found")
    if cr.status != "PENDING_REVIEW":
        raise HTTPException(status_code=400, detail="Only pending change requests can be cancelled.")
    cr.status = "CANCELLED"
    cr.resolved_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(cr)
    return _serialize_cr(cr)


@router.post("/import-glossary-csv")
async def parse_glossary_csv(file: UploadFile = File(...)):
    """
    Parses a CSV file with columns (term, abbreviation) into a dictionary that the UI
    stages into the architect's draft for multi-architect review (never bypasses approval!).
    """
    content = (await file.read()).decode("utf-8-sig")
    reader = csv.reader(io.StringIO(content))
    imported: dict[str, str] = {}
    for idx, row in enumerate(reader):
        if len(row) < 2:
            continue
        term = row[0].strip().lower()
        abbr = row[1].strip().lower()
        if idx == 0 and term in ("term", "word", "business_term", "full_word"):
            continue
        if term and abbr:
            imported[term] = abbr
    return {"count": len(imported), "abbreviations": imported}
