"""
POST /ingest — accept document upload, dispatch to worker, return UID.
"""
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Header, HTTPException, Request, UploadFile, status
import aiosqlite

from vault.database.db import get_db  # type: ignore
from vault.crypto.uid import generate_uid  # type: ignore
from vault.jobs.dispatcher import dispatch_document, DispatchError  # type: ignore

router = APIRouter(prefix="/ingest", tags=["ingest"])

MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB
ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "image/jpeg",
    "image/jpg",
}


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def ingest_document(
    request: Request,
    file: UploadFile = File(...),
    x_uploader_id: Annotated[str | None, Header()] = None,
    db: aiosqlite.Connection = Depends(get_db),
):
    """
    Accept a PDF, DOCX, or JPG upload (max 50 MB).
    Performs attestation handshake, dispatches to worker, stores encrypted result.
    Returns { uid, status, job_id }.
    """
    if not x_uploader_id:
        raise HTTPException(status_code=400, detail="X-Uploader-ID header required")

    # Validate content type
    content_type = file.content_type or ""
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported file type: {content_type}. Allowed: PDF, DOCX, JPG",
        )

    # Read and size-check
    document_bytes = await file.read()
    if len(document_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File too large: {len(document_bytes)} bytes (max {MAX_UPLOAD_BYTES})",
        )

    # Generate internal ID and deterministic UID
    internal_id = str(uuid.uuid4())
    uid = generate_uid(internal_id, key_version=1)

    ip_address = request.client.host if request.client else "unknown"

    try:
        result = await dispatch_document(
            conn=db,
            uid=uid,
            document_bytes=document_bytes,
            original_filename=file.filename or "unknown",
            actor_id=x_uploader_id,
            ip_address=ip_address,
        )
    except DispatchError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    return result
