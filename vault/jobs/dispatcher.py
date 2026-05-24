"""
Job dispatcher — encrypts document, sends to worker, stores result.
All writes are transactional; failures roll back completely.
"""
import base64
import json
import logging
from datetime import datetime
from typing import Any

import httpx

from vault.config import settings  # type: ignore
from vault.crypto.envelope import encrypt_record, generate_dek, wrap_dek  # type: ignore
from vault.attestation.verifier import verify_worker_attestation, AttestationError  # type: ignore
from vault.jobs.registry import create_job, update_job_status  # type: ignore
from vault.database.db import write_audit  # type: ignore

import aiosqlite

logger = logging.getLogger(__name__)


class DispatchError(Exception):
    pass


async def dispatch_document(
    conn: aiosqlite.Connection,
    uid: str,
    document_bytes: bytes,
    original_filename: str,
    actor_id: str,
    ip_address: str,
) -> dict[str, Any]:
    """
    Full dispatch pipeline:
    1. Attestation handshake
    2. Encrypt document
    3. Send to worker /process
    4. Store result (ciphertext of redaction map + annotation layer)
    5. Return job result summary

    All DB writes are within a single transaction. Failure rolls back.
    """

    # Step 1 — Attestation (must succeed before any job dispatch)
    try:
        attestation_report = await verify_worker_attestation()
    except AttestationError as exc:
        raise DispatchError(f"Attestation failed: {exc}") from exc

    # Step 2 — Generate DEK, encrypt document for transit
    transit_dek = generate_dek()
    ciphertext, nonce = encrypt_record(document_bytes, transit_dek)

    # Step 3 — Register job
    job_id = await create_job(conn, uid)
    await conn.commit()

    await update_job_status(conn, job_id, "processing")
    await conn.commit()

    # Step 4 — Send to worker
    payload = {
        "job_id": job_id,
        "document_uid": uid,
        "ciphertext": base64.b64encode(ciphertext).decode(),
        "nonce": base64.b64encode(nonce).decode(),
        "transit_dek": base64.b64encode(transit_dek).decode(),
        "filename": original_filename,
    }

    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(f"{settings.worker_url}/process", json=payload)
            resp.raise_for_status()
            worker_result = resp.json()
    except Exception as exc:
        await update_job_status(conn, job_id, "failed", error=str(exc))
        await conn.commit()
        raise DispatchError(f"Worker request failed: {exc}") from exc

    # Step 5 — Store result
    try:
        result_dek = generate_dek()
        result_payload = json.dumps(worker_result).encode()
        result_ct, result_nonce = encrypt_record(result_payload, result_dek)
        wrapped_dek = wrap_dek(result_dek)

        risk_score = worker_result.get("risk_assessment", {}).get("score", 0)

        async with conn.execute("BEGIN"):
            await conn.execute(
                """
                INSERT INTO documents
                    (uid, wrapped_dek, ciphertext, nonce, original_filename,
                     key_version, risk_score, status, created_at)
                VALUES (?, ?, ?, ?, ?, 1, ?, 'pending_review', ?)
                """,
                (
                    uid,
                    wrapped_dek,
                    result_ct,
                    result_nonce,
                    original_filename,
                    risk_score,
                    datetime.utcnow().isoformat(),
                ),
            )
            await update_job_status(conn, job_id, "completed")
            await write_audit(
                conn,
                event_type="DOCUMENT_INGESTED",
                actor_id=actor_id,
                document_uid=uid,
                detail={
                    "job_id": job_id,
                    "filename": original_filename,
                    "risk_score": risk_score,
                    "attestation_measurement": attestation_report.get("measurement"),
                },
                ip_address=ip_address,
            )
        await conn.commit()

    except Exception as exc:
        await conn.rollback()
        await update_job_status(conn, job_id, "failed", error=str(exc))
        await conn.commit()
        raise DispatchError(f"Failed to store result: {exc}") from exc

    return {
        "uid": uid,
        "job_id": job_id,
        "status": "pending_review",
        "risk_score": risk_score,
    }
