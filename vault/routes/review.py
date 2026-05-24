"""
HITL review routes.
"""
import json
from typing import Annotated, Optional

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request, status
import aiosqlite

from vault.database.db import get_db, write_audit  # type: ignore
from vault.crypto.envelope import unwrap_dek, decrypt_record  # type: ignore

router = APIRouter(prefix="/review", tags=["review"])

BOILERPLATE_REASONS = {"test", "n/a", "na", "none", ""}
MIN_REASON_LEN = 20


def _check_reviewer(reviewer_id: Optional[str]) -> str:
    if not reviewer_id:
        raise HTTPException(status_code=400, detail="X-Reviewer-ID header required")
    return reviewer_id


def _validate_reason(reason: str) -> None:
    if len(reason.strip()) < MIN_REASON_LEN:
        raise HTTPException(
            status_code=422,
            detail=f"Reason must be at least {MIN_REASON_LEN} characters",
        )
    if reason.strip().lower() in BOILERPLATE_REASONS:
        raise HTTPException(status_code=422, detail="Reason is boilerplate/invalid")


async def _load_document(conn: aiosqlite.Connection, uid: str) -> dict:
    async with conn.execute("SELECT * FROM documents WHERE uid = ?", (uid,)) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Document {uid!r} not found")
    return dict(row)


async def _decrypt_worker_result(doc: dict) -> dict:
    dek = unwrap_dek(doc["wrapped_dek"])
    plaintext = decrypt_record(doc["ciphertext"], doc["nonce"], dek)
    return json.loads(plaintext)


@router.get("/queue")
async def get_review_queue(
    x_reviewer_id: Annotated[str | None, Header()] = None,
    db: aiosqlite.Connection = Depends(get_db),
):
    """Documents pending review, sorted by risk_score descending."""
    _check_reviewer(x_reviewer_id)
    async with db.execute(
        """
        SELECT uid, original_filename, risk_score, status, created_at
        FROM documents
        WHERE status IN ('pending_review', 'in_review')
        ORDER BY risk_score DESC
        """
    ) as cur:
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


@router.get("/{uid}")
async def get_review_detail(
    uid: str,
    x_reviewer_id: Annotated[str | None, Header()] = None,
    db: aiosqlite.Connection = Depends(get_db),
):
    """Return original text, redacted text, annotation layer, risk assessment."""
    reviewer_id = _check_reviewer(x_reviewer_id)
    doc = await _load_document(db, uid)
    worker_result = await _decrypt_worker_result(doc)

    # Mark as in_review if still pending
    if doc["status"] == "pending_review":
        await db.execute(
            "UPDATE documents SET status = 'in_review' WHERE uid = ?", (uid,)
        )
        await write_audit(
            db,
            event_type="REVIEW_OPENED",
            actor_id=reviewer_id,
            document_uid=uid,
        )
        await db.commit()

    return {
        "uid": uid,
        "original_filename": doc["original_filename"],
        "risk_score": doc["risk_score"],
        "status": doc["status"],
        "created_at": doc["created_at"],
        "original_text": worker_result.get("original_text", ""),
        "redacted_text": worker_result.get("redacted_text", ""),
        "annotation_layer": worker_result.get("annotation_layer", []),
        "risk_assessment": worker_result.get("risk_assessment", {}),
    }


@router.post("/{uid}/approve")
async def approve_review(
    uid: str,
    request: Request,
    x_reviewer_id: Annotated[str | None, Header()] = None,
    db: aiosqlite.Connection = Depends(get_db),
):
    reviewer_id = _check_reviewer(x_reviewer_id)
    doc = await _load_document(db, uid)

    await db.execute(
        "UPDATE documents SET status = 'approved' WHERE uid = ?", (uid,)
    )
    await write_audit(
        db,
        event_type="REVIEW_APPROVED",
        actor_id=reviewer_id,
        document_uid=uid,
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return {"uid": uid, "status": "approved"}


@router.post("/{uid}/override")
async def override_review(
    uid: str,
    request: Request,
    x_reviewer_id: Annotated[str | None, Header()] = None,
    reason: str = Body(..., embed=True),
    entity_span: Optional[dict] = Body(None, embed=True),
    db: aiosqlite.Connection = Depends(get_db),
):
    """Un-mask a false positive. Requires a substantive reason (min 20 chars)."""
    reviewer_id = _check_reviewer(x_reviewer_id)
    _validate_reason(reason)
    await _load_document(db, uid)  # existence check

    await write_audit(
        db,
        event_type="REVIEW_OVERRIDE",
        actor_id=reviewer_id,
        document_uid=uid,
        detail={
            "reason": reason,
            "entity_span": entity_span,
            # NOTE: entity span indices only — no PHI values logged
        },
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return {"uid": uid, "override_recorded": True}


@router.post("/{uid}/manual-redact")
async def manual_redact(
    uid: str,
    request: Request,
    x_reviewer_id: Annotated[str | None, Header()] = None,
    span_start: int = Body(..., embed=True),
    span_end: int = Body(..., embed=True),
    entity_type: str = Body(..., embed=True),
    bounding_box: Optional[dict] = Body(None, embed=True),
    db: aiosqlite.Connection = Depends(get_db),
):
    """Add a manual redaction by span position and entity type."""
    reviewer_id = _check_reviewer(x_reviewer_id)
    await _load_document(db, uid)

    await write_audit(
        db,
        event_type="MANUAL_REDACTION",
        actor_id=reviewer_id,
        document_uid=uid,
        detail={
            "span_start": span_start,
            "span_end": span_end,
            "entity_type": entity_type,
            "bounding_box": bounding_box,
        },
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return {"uid": uid, "redaction_recorded": True}


@router.post("/{uid}/submit")
async def submit_review(
    uid: str,
    request: Request,
    x_reviewer_id: Annotated[str | None, Header()] = None,
    db: aiosqlite.Connection = Depends(get_db),
):
    """Mark document review as complete."""
    reviewer_id = _check_reviewer(x_reviewer_id)
    await _load_document(db, uid)

    await db.execute(
        "UPDATE documents SET status = 'complete' WHERE uid = ?", (uid,)
    )
    await write_audit(
        db,
        event_type="REVIEW_SUBMITTED",
        actor_id=reviewer_id,
        document_uid=uid,
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return {"uid": uid, "status": "complete"}
