"""
POST /decode — decode a UID back to identity metadata.
Requires valid TOTP + Decoder-Authorised role.
Audit-first: log is written BEFORE returning result.
"""
import json
from datetime import datetime, timedelta
from typing import Annotated

import pyotp
from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request, status
import aiosqlite

from vault.config import settings  # type: ignore
from vault.database.db import get_db, write_audit  # type: ignore
from vault.crypto.envelope import unwrap_dek, decrypt_record  # type: ignore

router = APIRouter(prefix="/decode", tags=["decode"])

MIN_REASON_LEN = 20


def _verify_totp(code: str) -> None:
    totp = pyotp.TOTP(settings.totp_dev_secret)
    if not totp.verify(code, valid_window=1):
        raise HTTPException(status_code=401, detail="Invalid or expired TOTP code")


async def _check_volume_alert(
    conn: aiosqlite.Connection, decoder_id: str
) -> bool:
    """Return True if decoder has decoded > threshold unique docs in past 24h."""
    cutoff = (datetime.utcnow() - timedelta(hours=24)).isoformat()
    async with conn.execute(
        """
        SELECT COUNT(DISTINCT document_uid) as cnt
        FROM audit_log
        WHERE event_type = 'DOCUMENT_DECODED'
          AND actor_id = ?
          AND ts >= ?
        """,
        (decoder_id, cutoff),
    ) as cur:
        row = await cur.fetchone()
        return (row["cnt"] if row else 0) >= settings.volume_alert_threshold


@router.post("")
async def decode_uid(
    request: Request,
    uid: str = Body(..., embed=True),
    reason: str = Body(..., embed=True),
    x_totp_code: Annotated[str | None, Header()] = None,
    x_decoder_id: Annotated[str | None, Header()] = None,
    db: aiosqlite.Connection = Depends(get_db),
):
    """
    Decode a UID to identity metadata.
    IMPORTANT: audit_log is written BEFORE the result is returned.
    """
    if not x_totp_code:
        raise HTTPException(status_code=400, detail="X-TOTP-Code header required")
    if not x_decoder_id:
        raise HTTPException(status_code=400, detail="X-Decoder-ID header required")
    if len(reason.strip()) < MIN_REASON_LEN:
        raise HTTPException(
            status_code=422,
            detail=f"Reason must be at least {MIN_REASON_LEN} characters",
        )

    # TODO(prod): Check Decoder-Authorised role against RBAC store
    _verify_totp(x_totp_code)

    # Load document
    async with db.execute("SELECT * FROM documents WHERE uid = ?", (uid,)) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=f"Document {uid!r} not found")
    doc = dict(row)

    # Check volume
    volume_alert = await _check_volume_alert(db, x_decoder_id)

    # Audit FIRST — before returning any data
    await write_audit(
        db,
        event_type="DOCUMENT_DECODED",
        actor_id=x_decoder_id,
        document_uid=uid,
        detail={
            "reason": reason,
            "volume_alert": volume_alert,
        },
        ip_address=request.client.host if request.client else None,
    )

    if volume_alert:
        await write_audit(
            db,
            event_type="ALERT_VOLUME",
            actor_id=x_decoder_id,
            document_uid=uid,
            detail={
                "threshold": settings.volume_alert_threshold,
                "window_hours": 24,
            },
            ip_address=request.client.host if request.client else None,
        )

    await db.commit()

    # Decrypt and return redaction map
    dek = unwrap_dek(doc["wrapped_dek"])
    plaintext = decrypt_record(doc["ciphertext"], doc["nonce"], dek)
    worker_result = json.loads(plaintext)

    # Return only the redaction map (entity → tag mapping), not the full annotation layer
    redaction_map = worker_result.get("redaction_map", {})

    return {
        "uid": uid,
        "original_filename": doc["original_filename"],
        "risk_score": doc["risk_score"],
        "redaction_map": redaction_map,
        "decoded_by": x_decoder_id,
        "volume_alert": volume_alert,
    }
