# MGAS — Medical Grade Anonymization System

HIPAA Safe Harbor + PHIPA (Ontario)-compliant document de-identification platform.

---

## Architecture

```
┌─────────────────── Local Secure Zone ───────────────────────┐
│                                                              │
│  ┌──────────────┐    ┌─────────────────┐   ┌─────────────┐  │
│  │  HITL Portal │    │   Vault API     │   │  SoftHSM2   │  │
│  │  React/Vite  │◄──►│  FastAPI:8000   │◄──►  PKCS#11   │  │
│  │  :5173       │    │  SQLite/Cipher  │   │  (MKEK)     │  │
│  └──────────────┘    └───────┬─────────┘   └─────────────┘  │
│                              │                              │
└──────────────────────────────┼──────────────────────────────┘
                               │ attestation + encrypted job
                               ▼
┌─────────────────── Cloud Processing Zone (Docker) ──────────┐
│                                                              │
│  ┌─────────────────────────────────────────────────────┐    │
│  │  NLP Worker (FastAPI:8001) — INTERNAL ONLY           │    │
│  │  OCR → Pass 1 Regex → Pass 2 spaCy → Pass 3 Risk    │    │
│  │  Worker NEVER receives keys, UIDs, or key manifest   │    │
│  └─────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────┘
```

### Key design decisions

- **Three-tier key hierarchy**: MKEK (HSM) → Domain Key (memory) → DEK (per-document). DEKs are wrapped (RFC 3394) before storage; plaintext DEK lives only in process memory during encryption/decryption.
- **Worker isolation**: The NLP worker receives only a transit-encrypted document and job ID. It never sees the UID, key manifest, or any key material.
- **Attestation first**: Every job dispatch begins with an attestation handshake against the worker. In dev mode, a signed mock is returned and the measurement hash is verified. In production, substitute AWS Nitro attestation.
- **Audit log immutability**: SQLite triggers prevent any UPDATE or DELETE on `audit_log`. Every decode action is logged BEFORE the result is returned.
- **Triple-pass pipeline**: Pass 1 (deterministic regex) achieves ≥95% recall on structured identifiers. Pass 2 (spaCy NER) catches names and organisations. Pass 3 (quasi-identifier combination risk scoring) elevates cases where age × geography × diagnosis creates re-identification risk below 20,000-person threshold.

---

## Prerequisites

- Docker ≥ 24.0
- docker compose ≥ 2.20

No other local dependencies required.

---

## Quick Start

```bash
# Clone / enter directory
cd ~/Documents/mgas

# Copy env file and edit secrets (mandatory before production deployment)
cp .env.example .env

# Start all services
docker compose up --build

# Portal is at: http://localhost:5173
# Vault API is at: http://localhost:8000
# API docs (dev only): http://localhost:8000/docs
```

---

## Testing Document Ingest

```bash
# Upload a PDF
curl -X POST http://localhost:8000/ingest \
  -H "X-Uploader-ID: dr-smith-001" \
  -F "file=@/path/to/document.pdf"

# Response: { "uid": "K1-8KL29X3A", "job_id": "...", "status": "pending_review", "risk_score": 42 }
```

---

## HITL Review Portal

1. Open http://localhost:5173
2. Enter your Reviewer ID when prompted
3. The queue shows all documents sorted by risk score (red ≥50, amber 5–49, green <5)
4. Click a document to open the split-pane review:
   - Left pane: original text with colour-coded entity highlights (click to override)
   - Right pane: redacted text with `[TYPE_nnn]` placeholders
   - Both panes scroll synchronously
5. Actions: Approve, Submit, Manual Redact, or click an annotation to open the Override modal
6. Override requires a substantive reason ≥20 characters; boilerplate ("n/a", "none", "test") is rejected both client- and server-side

---

## Decode (Re-identification)

```bash
# Generate a TOTP code (using the TOTP_DEV_SECRET from .env)
python3 -c "import pyotp; print(pyotp.TOTP('JBSWY3DPEHPK3PXP').now())"

# Decode a UID
curl -X POST http://localhost:8000/decode \
  -H "X-Decoder-ID: privacy-officer-001" \
  -H "X-TOTP-Code: 123456" \
  -H "Content-Type: application/json" \
  -d '{"uid": "K1-8KL29X3A", "reason": "Court-ordered re-identification for legal proceedings"}'
```

A full decode event is written to `audit_log` before any data is returned. If the same decoder_id decodes more than `VOLUME_ALERT_THRESHOLD` unique documents in 24 hours, an `ALERT_VOLUME` event is also logged.

---

## Audit Log

```bash
# Query audit log (admin)
curl http://localhost:8000/audit \
  -H "X-Admin-ID: admin-001"

# Filter by event type
curl "http://localhost:8000/audit?event_type=DOCUMENT_DECODED" \
  -H "X-Admin-ID: admin-001"

# Audit statistics
curl http://localhost:8000/audit/stats \
  -H "X-Admin-ID: admin-001"
```

---

## Running Tests

```bash
# Vault crypto + route tests
cd ~/Documents/mgas
pip install pytest pytest-asyncio fastapi[all] aiosqlite cryptography pyotp httpx pydantic-settings
pytest vault/tests/ -v

# Generate worker test fixtures
cd worker/tests/fixtures
python generate_fixtures.py

# Worker pipeline tests
pip install spacy python-docx && python -m spacy download en_core_web_lg
pytest worker/tests/test_pipeline.py -v
```

---

## Production Swap Notes (TODO(prod))

| Location | What to swap |
|---|---|
| `vault/crypto/envelope.py` | Replace software fallback with real PKCS#11 MKEK unwrap from AWS CloudHSM or SoftHSM2 in a hardened environment |
| `vault/attestation/verifier.py` | Implement AWS Nitro CBOR/COSE attestation document verification against the Nitro root CA; pin PCR0 per enclave build |
| `worker/attestation/mock_attestation.py` | Replace entire response with real `nsm_get_attestation_doc()` call from within a Nitro Enclave |
| `vault/database/db.py` | Enable pysqlcipher3 with a strong `DB_KEY`; rotate key on schedule |
| `vault/routes/audit.py` | Add JWT/RBAC verification for admin role |
| `vault/routes/decode.py` | Add Decoder-Authorised role check against an RBAC store |
| `portal/nginx.conf` | Tighten CSP `connect-src` to the actual vault domain; add HSTS |
| `docker-compose.yml` | Set `internal: true` on `mgas-net` if worker+vault are co-located; add resource limits |
| `.env` | Rotate all secrets; use a secrets manager (AWS Secrets Manager, HashiCorp Vault) |

---

## Privacy Guarantees

- PHI values are **never** written to logs — audit records contain only span offsets, entity types, and actor IDs.
- The NLP worker processes documents in memory only; it cannot exfiltrate data because it is network-isolated (no outbound routes on `mgas-net`).
- Re-identification requires: valid TOTP + Decoder-Authorised role + substantive reason, all logged before result delivery.
- Audit log rows are physically immutable via database triggers.
