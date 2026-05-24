"""
Database connection management for MGAS Vault.
Uses SQLCipher (pysqlcipher3) if available, otherwise falls back to aiosqlite.
# TODO(prod): Ensure pysqlcipher3 is installed and DB_KEY is strong in production.
"""
import json
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, AsyncGenerator, Optional

import aiosqlite

from vault.database.models import CREATE_TABLES_SQL  # type: ignore
from vault.config import settings  # type: ignore

logger = logging.getLogger(__name__)

_db_path: str = settings.db_path


async def get_db() -> AsyncGenerator[aiosqlite.Connection, None]:
    """FastAPI dependency — yields an open aiosqlite connection."""
    os.makedirs(os.path.dirname(_db_path), exist_ok=True)
    async with aiosqlite.connect(_db_path) as conn:
        conn.row_factory = aiosqlite.Row
        # TODO(prod): Apply SQLCipher PRAGMA key here using pysqlcipher3 or apsw.
        # PRAGMA key = '<DB_KEY>';
        await conn.execute("PRAGMA journal_mode=WAL")
        await conn.execute("PRAGMA foreign_keys=ON")
        yield conn


async def init_db() -> None:
    """Create tables and triggers on first run."""
    os.makedirs(os.path.dirname(_db_path), exist_ok=True)
    async with aiosqlite.connect(_db_path) as conn:
        await conn.executescript(CREATE_TABLES_SQL)
        await conn.commit()
    logger.info("Database initialised at %s", _db_path)


async def write_audit(
    conn: aiosqlite.Connection,
    event_type: str,
    actor_id: str,
    document_uid: Optional[str] = None,
    detail: Optional[dict] = None,
    ip_address: Optional[str] = None,
) -> None:
    """
    Append-only audit log writer.
    IMPORTANT: Never include PHI values in detail — only span positions and entity types.
    """
    await conn.execute(
        """
        INSERT INTO audit_log (event_type, actor_id, document_uid, detail, ip_address, ts)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            event_type,
            actor_id,
            document_uid,
            json.dumps(detail) if detail else None,
            ip_address,
            datetime.utcnow().isoformat(),
        ),
    )
