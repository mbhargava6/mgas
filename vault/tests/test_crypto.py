"""
Vault crypto unit tests.
Tests:
- Key wrap/unwrap round-trip
- AES-256-GCM encrypt/decrypt round-trip
- UID determinism (same input → same UID)
- UID uniqueness (100 different inputs → 100 different UIDs)
- Audit log immutability (UPDATE/DELETE → raises at DB level)
"""
import asyncio
import os
import sys
from pathlib import Path

import pytest

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

# Set dev env so we don't need real HSM
os.environ.setdefault("MGAS_ENV", "development")
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-unit-tests")
os.environ.setdefault("DB_PATH", "/tmp/mgas_test.db")
os.environ.setdefault("WORKER_URL", "http://localhost:8001")
os.environ.setdefault("WORKER_ATTESTATION_URL", "http://localhost:8001/attest")


# ---------------------------------------------------------------------------
# Key wrap / unwrap
# ---------------------------------------------------------------------------

def test_wrap_unwrap_round_trip():
    from vault.crypto.envelope import wrap_dek, unwrap_dek, generate_dek, init_session
    init_session()

    dek = generate_dek()
    assert len(dek) == 32

    wrapped = wrap_dek(dek)
    assert wrapped != dek
    assert len(wrapped) > len(dek)

    unwrapped = unwrap_dek(wrapped)
    assert unwrapped == dek


def test_wrap_different_deks_produce_different_wrapped():
    from vault.crypto.envelope import wrap_dek, generate_dek, init_session
    init_session()

    dek1 = generate_dek()
    dek2 = generate_dek()
    assert dek1 != dek2

    wrapped1 = wrap_dek(dek1)
    wrapped2 = wrap_dek(dek2)
    assert wrapped1 != wrapped2


def test_unwrap_tampered_raises():
    from vault.crypto.envelope import wrap_dek, unwrap_dek, generate_dek, init_session
    from cryptography.exceptions import InvalidUnwrap
    init_session()

    dek = generate_dek()
    wrapped = wrap_dek(dek)
    tampered = bytes([b ^ 0xFF for b in wrapped])  # flip all bits

    with pytest.raises(Exception):  # InvalidUnwrap or ValueError
        unwrap_dek(tampered)


# ---------------------------------------------------------------------------
# AES-256-GCM encrypt / decrypt
# ---------------------------------------------------------------------------

def test_encrypt_decrypt_round_trip():
    from vault.crypto.envelope import encrypt_record, decrypt_record, generate_dek, init_session
    init_session()

    dek = generate_dek()
    plaintext = b"Patient: John Doe, MRN: 1234567"

    ciphertext, nonce = encrypt_record(plaintext, dek)
    assert ciphertext != plaintext
    assert len(nonce) == 12  # 96-bit nonce

    decrypted = decrypt_record(ciphertext, nonce, dek)
    assert decrypted == plaintext


def test_encrypt_same_plaintext_produces_different_ciphertext():
    """Each encrypt call uses a fresh nonce, so ciphertexts must differ."""
    from vault.crypto.envelope import encrypt_record, generate_dek, init_session
    init_session()

    dek = generate_dek()
    plaintext = b"The same plaintext"

    ct1, n1 = encrypt_record(plaintext, dek)
    ct2, n2 = encrypt_record(plaintext, dek)

    assert n1 != n2
    assert ct1 != ct2  # Different nonces → different ciphertexts


def test_decrypt_wrong_key_raises():
    from vault.crypto.envelope import encrypt_record, decrypt_record, generate_dek, init_session
    from cryptography.exceptions import InvalidTag
    init_session()

    dek = generate_dek()
    wrong_dek = generate_dek()
    ciphertext, nonce = encrypt_record(b"secret data", dek)

    with pytest.raises(Exception):  # InvalidTag
        decrypt_record(ciphertext, nonce, wrong_dek)


def test_decrypt_tampered_ciphertext_raises():
    from vault.crypto.envelope import encrypt_record, decrypt_record, generate_dek, init_session
    init_session()

    dek = generate_dek()
    ciphertext, nonce = encrypt_record(b"important record", dek)
    tampered = bytes([b ^ 0x01 for b in ciphertext])

    with pytest.raises(Exception):
        decrypt_record(tampered, nonce, dek)


# ---------------------------------------------------------------------------
# UID determinism and uniqueness
# ---------------------------------------------------------------------------

def test_uid_determinism():
    """Same internal_id + key_version always produces same UID."""
    from vault.crypto.uid import generate_uid
    from vault.crypto.envelope import init_session
    init_session()

    uid1 = generate_uid("patient-abc-123", key_version=1)
    uid2 = generate_uid("patient-abc-123", key_version=1)
    assert uid1 == uid2


def test_uid_format():
    """UID must match K{version}-{8 uppercase base36 chars}."""
    import re
    from vault.crypto.uid import generate_uid
    from vault.crypto.envelope import init_session
    init_session()

    uid = generate_uid("test-patient-001", key_version=1)
    assert re.match(r"^K1-[A-Z0-9]{8}$", uid), f"Invalid UID format: {uid}"


def test_uid_key_version_changes_uid():
    """Different key versions must produce different UIDs."""
    from vault.crypto.uid import generate_uid
    from vault.crypto.envelope import init_session
    init_session()

    uid_v1 = generate_uid("patient-xyz", key_version=1)
    uid_v2 = generate_uid("patient-xyz", key_version=2)
    assert uid_v1 != uid_v2


def test_uid_uniqueness_100():
    """100 different internal_ids must produce 100 unique UIDs."""
    from vault.crypto.uid import generate_uid
    from vault.crypto.envelope import init_session
    init_session()

    uids = [generate_uid(f"patient-{i}", key_version=1) for i in range(100)]
    assert len(set(uids)) == 100, "UID collision detected!"


# ---------------------------------------------------------------------------
# Audit log immutability
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_audit_log_update_raises():
    """Attempting to UPDATE audit_log must raise at the database level."""
    import aiosqlite
    from vault.database.db import init_db, write_audit

    # Use a temp DB for this test
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        test_db_path = f.name

    # Override the db path for test
    import vault.database.db as db_module
    original_path = db_module._db_path
    db_module._db_path = test_db_path

    try:
        await init_db()
        async with aiosqlite.connect(test_db_path) as conn:
            conn.row_factory = aiosqlite.Row
            await write_audit(conn, "TEST_EVENT", "tester", detail={"note": "test"})
            await conn.commit()

            # Try to UPDATE — must fail
            with pytest.raises(Exception) as exc_info:
                await conn.execute("UPDATE audit_log SET event_type = 'TAMPERED' WHERE id = 1")
                await conn.commit()

            assert "immutable" in str(exc_info.value).lower()
    finally:
        db_module._db_path = original_path
        os.unlink(test_db_path)


@pytest.mark.asyncio
async def test_audit_log_delete_raises():
    """Attempting to DELETE from audit_log must raise at the database level."""
    import aiosqlite
    from vault.database.db import init_db, write_audit

    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        test_db_path = f.name

    import vault.database.db as db_module
    original_path = db_module._db_path
    db_module._db_path = test_db_path

    try:
        await init_db()
        async with aiosqlite.connect(test_db_path) as conn:
            conn.row_factory = aiosqlite.Row
            await write_audit(conn, "TEST_EVENT", "tester", detail={"note": "test"})
            await conn.commit()

            with pytest.raises(Exception) as exc_info:
                await conn.execute("DELETE FROM audit_log WHERE id = 1")
                await conn.commit()

            assert "immutable" in str(exc_info.value).lower()
    finally:
        db_module._db_path = original_path
        os.unlink(test_db_path)


@pytest.mark.asyncio
async def test_audit_log_insert_succeeds():
    """Normal INSERT to audit_log must succeed."""
    import aiosqlite
    from vault.database.db import init_db, write_audit

    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        test_db_path = f.name

    import vault.database.db as db_module
    original_path = db_module._db_path
    db_module._db_path = test_db_path

    try:
        await init_db()
        async with aiosqlite.connect(test_db_path) as conn:
            conn.row_factory = aiosqlite.Row
            await write_audit(
                conn, "DOCUMENT_INGESTED", "uploader-001",
                document_uid="K1-ABCD1234",
                detail={"filename": "test.pdf", "risk_score": 42},
            )
            await conn.commit()

            async with conn.execute("SELECT COUNT(*) as cnt FROM audit_log") as cur:
                row = await cur.fetchone()
                assert row["cnt"] == 1
    finally:
        db_module._db_path = original_path
        os.unlink(test_db_path)


if __name__ == "__main__":
    # Run async tests
    asyncio.run(test_audit_log_update_raises())
    asyncio.run(test_audit_log_delete_raises())
    asyncio.run(test_audit_log_insert_succeeds())
    # Run sync tests
    test_wrap_unwrap_round_trip()
    test_encrypt_decrypt_round_trip()
    test_uid_determinism()
    test_uid_uniqueness_100()
    print("\nAll crypto tests passed.")
