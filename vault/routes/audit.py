"""
GET /audit — audit log queries (admin only).
"""
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
import aiosqlite

from vault.database.db import get_db  # type: ignore

router = APIRouter(prefix="/audit", tags=["audit"])


def _check_admin(admin_id: Optional[str]) -> str:
    # TODO(prod): Implement proper RBAC / JWT verification for admin role
    if not admin_id:
        raise HTTPException(status_code=400, detail="X-Admin-ID header required")
    return admin_id


@router.get("")
async def query_audit_log(
    x_admin_id: Annotated[str | None, Header()] = None,
    event_type: Optional[str] = Query(None),
    actor_id: Optional[str] = Query(None),
    document_uid: Optional[str] = Query(None),
    limit: int = Query(100, le=1000),
    offset: int = Query(0),
    db: aiosqlite.Connection = Depends(get_db),
):
    """
    Query the immutable audit log. Supports filtering by event_type, actor_id, document_uid.
    Admin-only endpoint.
    """
    _check_admin(x_admin_id)

    clauses = []
    params = []

    if event_type:
        clauses.append("event_type = ?")
        params.append(event_type)
    if actor_id:
        clauses.append("actor_id = ?")
        params.append(actor_id)
    if document_uid:
        clauses.append("document_uid = ?")
        params.append(document_uid)

    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    params.extend([limit, offset])

    async with db.execute(
        f"""
        SELECT id, event_type, actor_id, document_uid, detail, ip_address, ts
        FROM audit_log
        {where}
        ORDER BY ts DESC
        LIMIT ? OFFSET ?
        """,
        params,
    ) as cur:
        rows = await cur.fetchall()

    return {
        "total_returned": len(rows),
        "offset": offset,
        "entries": [dict(r) for r in rows],
    }


@router.get("/stats")
async def audit_stats(
    x_admin_id: Annotated[str | None, Header()] = None,
    db: aiosqlite.Connection = Depends(get_db),
):
    """Return aggregate counts by event type."""
    _check_admin(x_admin_id)
    async with db.execute(
        """
        SELECT event_type, COUNT(*) as count
        FROM audit_log
        GROUP BY event_type
        ORDER BY count DESC
        """
    ) as cur:
        rows = await cur.fetchall()
    return [dict(r) for r in rows]
