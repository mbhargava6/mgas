"""
SQLAlchemy ORM models for MGAS Vault.
Uses SQLCipher if pysqlcipher3 is available, otherwise plain SQLite.
"""

CREATE_TABLES_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS documents (
    uid             TEXT PRIMARY KEY,
    wrapped_dek     BLOB NOT NULL,
    ciphertext      BLOB NOT NULL,
    nonce           BLOB NOT NULL,
    original_filename TEXT NOT NULL,
    key_version     INTEGER NOT NULL DEFAULT 1,
    risk_score      INTEGER NOT NULL DEFAULT 0,
    status          TEXT NOT NULL DEFAULT 'pending',
    created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS job_registry (
    job_id          TEXT PRIMARY KEY,
    document_uid    TEXT NOT NULL REFERENCES documents(uid),
    status          TEXT NOT NULL DEFAULT 'queued',
    submitted_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at    TIMESTAMP,
    error           TEXT
);

CREATE TABLE IF NOT EXISTS audit_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type      TEXT NOT NULL,
    actor_id        TEXT NOT NULL,
    document_uid    TEXT,
    detail          TEXT,
    ip_address      TEXT,
    ts              TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS key_manifest (
    version         INTEGER PRIMARY KEY,
    key_type        TEXT NOT NULL,
    created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    rotated_at      TIMESTAMP,
    status          TEXT NOT NULL DEFAULT 'active'
);

-- Immutability triggers: audit_log rows must never be modified or deleted
CREATE TRIGGER IF NOT EXISTS audit_log_no_update
    BEFORE UPDATE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log rows are immutable');
END;

CREATE TRIGGER IF NOT EXISTS audit_log_no_delete
    BEFORE DELETE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log rows are immutable');
END;

-- Seed initial key manifest entry
INSERT OR IGNORE INTO key_manifest (version, key_type, status)
VALUES (1, 'AES-256-GCM', 'active');
"""
