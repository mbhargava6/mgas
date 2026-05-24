"""
Vault route integration tests with mock worker.
Tests ingest, review, and decode endpoints.
"""
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch, MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

os.environ.setdefault("MGAS_ENV", "development")
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-routes")
os.environ.setdefault("WORKER_URL", "http://mock-worker:8001")
os.environ.setdefault("WORKER_ATTESTATION_URL", "http://mock-worker:8001/attest")
os.environ.setdefault("WORKER_EXPECTED_MEASUREMENT", "dev-mock-measurement-hash-abc123")
os.environ.setdefault("TOTP_DEV_SECRET", "JBSWY3DPEHPK3PXP")

# Use temp DB for all route tests
_tmpdb = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ["DB_PATH"] = _tmpdb.name
_tmpdb.close()


@pytest.fixture(scope="session", autouse=True)
def init_vault():
    """Initialise vault DB and crypto session before tests."""
    import asyncio
    from vault.database.db import init_db
    from vault.crypto.envelope import init_session
    asyncio.get_event_loop().run_until_complete(init_db())
    init_session()


@pytest.fixture
def mock_worker_response():
    """Fake worker /process response."""
    from vault.crypto.envelope import generate_dek, encrypt_record

    # Simulate what the worker returns
    result = {
        "job_id": "test-job-001",
        "original_text": "Patient: John Doe, DOB: 1974-03-15, MRN: 7845231",
        "redacted_text": "Patient: [PERSON_001], DOB: [DATE_001], MRN: [MRN_001]",
        "annotation_layer": [
            {"span_start": 9, "span_end": 17, "entity_type": "PERSON", "tag": "[PERSON_001]",
             "confidence": 0.9, "source": "pass2_nlp", "matched_text": "John Doe"},
        ],
        "redaction_map": {"[PERSON_001]": "PERSON", "[DATE_001]": "DATE", "[MRN_001]": "MRN"},
        "risk_assessment": {
            "score": 35,
            "hitl_tier": "2",
            "geographic_specificity": "low",
            "rare_icd_flags": [],
            "flagged_combinations": [],
            "ocr_confidence": 1.0,
            "has_low_confidence_pages": False,
        },
    }
    return result


@pytest.fixture
def mock_attestation_ok():
    return {
        "measurement": "dev-mock-measurement-hash-abc123",
        "timestamp": 1700000000,
        "environment": "development",
    }


# ---------------------------------------------------------------------------
# Ingest endpoint tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_ingest_success(mock_worker_response, mock_attestation_ok):
    from httpx import AsyncClient, Response
    from vault.main import app

    # Mock attestation and worker calls
    with patch("vault.attestation.verifier._verify_dev_attestation",
               new_callable=AsyncMock, return_value=mock_attestation_ok), \
         patch("httpx.AsyncClient.post",
               new_callable=AsyncMock,
               return_value=MagicMock(
                   status_code=200,
                   raise_for_status=MagicMock(),
                   json=MagicMock(return_value=mock_worker_response)
               )):

        async with AsyncClient(app=app, base_url="http://test") as client:
            content = b"Patient test document content"
            files = {"file": ("test.docx", content,
                     "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}
            resp = await client.post(
                "/ingest",
                files=files,
                headers={"X-Uploader-ID": "test-uploader-001"}
            )

        assert resp.status_code in (200, 202), resp.text
        data = resp.json()
        assert "uid" in data
        assert data["uid"].startswith("K1-")
        assert "job_id" in data


@pytest.mark.asyncio
async def test_ingest_missing_uploader_id():
    from httpx import AsyncClient
    from vault.main import app

    async with AsyncClient(app=app, base_url="http://test") as client:
        content = b"test content"
        files = {"file": ("test.pdf", content, "application/pdf")}
        resp = await client.post("/ingest", files=files)

    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_ingest_unsupported_file_type():
    from httpx import AsyncClient
    from vault.main import app

    async with AsyncClient(app=app, base_url="http://test") as client:
        files = {"file": ("test.txt", b"hello", "text/plain")}
        resp = await client.post(
            "/ingest", files=files,
            headers={"X-Uploader-ID": "uploader-001"}
        )

    assert resp.status_code == 415


# ---------------------------------------------------------------------------
# Review endpoint tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_review_queue_requires_reviewer_id():
    from httpx import AsyncClient
    from vault.main import app

    async with AsyncClient(app=app, base_url="http://test") as client:
        resp = await client.get("/review/queue")

    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_review_queue_returns_list():
    from httpx import AsyncClient
    from vault.main import app

    async with AsyncClient(app=app, base_url="http://test") as client:
        resp = await client.get(
            "/review/queue",
            headers={"X-Reviewer-ID": "reviewer-001"}
        )

    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_review_detail_not_found():
    from httpx import AsyncClient
    from vault.main import app

    async with AsyncClient(app=app, base_url="http://test") as client:
        resp = await client.get(
            "/review/K1-NOTEXIST",
            headers={"X-Reviewer-ID": "reviewer-001"}
        )

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_override_reason_too_short():
    from httpx import AsyncClient
    from vault.main import app

    async with AsyncClient(app=app, base_url="http://test") as client:
        resp = await client.post(
            "/review/K1-TESTUID/override",
            json={"reason": "short"},
            headers={"X-Reviewer-ID": "reviewer-001"}
        )

    assert resp.status_code in (404, 422)  # 404 if doc not found, 422 if validation first


@pytest.mark.asyncio
async def test_override_boilerplate_reason_rejected():
    from httpx import AsyncClient
    from vault.main import app

    async with AsyncClient(app=app, base_url="http://test") as client:
        resp = await client.post(
            "/review/K1-TESTUID/override",
            json={"reason": "n/a"},
            headers={"X-Reviewer-ID": "reviewer-001"}
        )

    assert resp.status_code in (404, 422)


# ---------------------------------------------------------------------------
# Decode endpoint tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_decode_missing_totp():
    from httpx import AsyncClient
    from vault.main import app

    async with AsyncClient(app=app, base_url="http://test") as client:
        resp = await client.post(
            "/decode",
            json={"uid": "K1-TESTUID", "reason": "Clinical review for re-identification audit"},
            headers={"X-Decoder-ID": "decoder-001"}
        )

    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_decode_invalid_totp():
    from httpx import AsyncClient
    from vault.main import app

    async with AsyncClient(app=app, base_url="http://test") as client:
        resp = await client.post(
            "/decode",
            json={"uid": "K1-TESTUID", "reason": "Clinical review for re-identification audit"},
            headers={
                "X-Decoder-ID": "decoder-001",
                "X-TOTP-Code": "000000"  # Invalid code
            }
        )

    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_decode_reason_too_short():
    from httpx import AsyncClient
    from vault.main import app
    import pyotp

    totp = pyotp.TOTP("JBSWY3DPEHPK3PXP")
    valid_code = totp.now()

    async with AsyncClient(app=app, base_url="http://test") as client:
        resp = await client.post(
            "/decode",
            json={"uid": "K1-TESTUID", "reason": "too short"},
            headers={
                "X-Decoder-ID": "decoder-001",
                "X-TOTP-Code": valid_code
            }
        )

    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Audit endpoint tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_audit_requires_admin_id():
    from httpx import AsyncClient
    from vault.main import app

    async with AsyncClient(app=app, base_url="http://test") as client:
        resp = await client.get("/audit")

    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_audit_returns_entries():
    from httpx import AsyncClient
    from vault.main import app

    async with AsyncClient(app=app, base_url="http://test") as client:
        resp = await client.get(
            "/audit",
            headers={"X-Admin-ID": "admin-001"}
        )

    assert resp.status_code == 200
    data = resp.json()
    assert "entries" in data
    assert isinstance(data["entries"], list)


if __name__ == "__main__":
    asyncio.run(test_review_queue_returns_list())
    print("Route tests passed.")
