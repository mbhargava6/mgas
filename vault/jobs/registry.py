"""
Job registry — tracks job lifecycle and watchdog for stalled jobs.
"""
import logging
from datetime import datetime, timedelta
from typing import Optional
import uuid

import aiosqlite

logger = logging.getLogger(__name__)

STALL_TIMEOUT_MINUTES = 10


async def create_job(conn: aiosqlite.Connection, document_uid: str) -> str:
    """Create a new job record and return job_id."""
    job_id = str(uuid.uuid4())
    await conn.execute(
        """
        INSERT INTO job_registry (job_id, document_uid, status, submitted_at)
        VALUES (?, ?, 'queued', ?)
        """,
        (job_id, document_uid, datetime.utcnow().isoformat()),
    )
    return job_id


async def update_job_status(
    conn: aiosqlite.Connection,
    job_id: str,
    status: str,
    error: Optional[str] = None,
) -> None:
    completed_at = datetime.utcnow().isoformat() if status in ("completed", "failed") else None
    await conn.execute(
        """
        UPDATE job_registry
        SET status = ?, completed_at = ?, error = ?
        WHERE job_id = ?
        """,
        (status, completed_at, error, job_id),
    )


async def get_job(conn: aiosqlite.Connection, job_id: str) -> Optional[dict]:
    async with conn.execute(
        "SELECT * FROM job_registry WHERE job_id = ?", (job_id,)
    ) as cur:
        row = await cur.fetchone()
        return dict(row) if row else None


async def watchdog_check_stalled(conn: aiosqlite.Connection) -> list[dict]:
    """
    Find jobs that have been in 'processing' state longer than STALL_TIMEOUT_MINUTES.
    Returns list of stalled job dicts; caller should decide action (e.g. mark failed).
    """
    cutoff = (datetime.utcnow() - timedelta(minutes=STALL_TIMEOUT_MINUTES)).isoformat()
    async with conn.execute(
        """
        SELECT * FROM job_registry
        WHERE status = 'processing' AND submitted_at < ?
        """,
        (cutoff,),
    ) as cur:
        rows = await cur.fetchall()
        return [dict(r) for r in rows]


async def mark_stalled_jobs_failed(conn: aiosqlite.Connection) -> int:
    """Mark all stalled jobs as failed. Returns count of jobs updated."""
    stalled = await watchdog_check_stalled(conn)
    for job in stalled:
        await update_job_status(
            conn, job["job_id"], "failed", error="Job timed out (watchdog)"
        )
        logger.warning("Watchdog: marked job %s as failed (stalled)", job["job_id"])
    return len(stalled)
