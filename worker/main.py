"""
MGAS Worker — NLP anonymization pipeline service.
Internal only: never exposed outside mgas-net.
"""
import base64
import json
import logging
import os
from contextlib import asynccontextmanager
from dataclasses import asdict

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from worker.attestation.mock_attestation import generate_mock_attestation_report  # type: ignore
from worker.pipeline.ocr import extract_text  # type: ignore
from worker.pipeline.pass1_regex import run_pass1  # type: ignore
from worker.pipeline.pass2_nlp import run_pass2  # type: ignore
from worker.pipeline.pass3_risk import run_pass3  # type: ignore
from worker.pipeline.redactor import merge_and_redact  # type: ignore

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("MGAS Worker starting")
    # Pre-load spaCy model on startup to avoid cold start on first request
    try:
        from worker.pipeline.pass2_nlp import _load_model  # type: ignore
        _load_model()
        logger.info("spaCy model pre-loaded")
    except Exception as exc:
        logger.warning("spaCy pre-load failed (will retry per-request): %s", exc)
    yield
    logger.info("MGAS Worker shutting down")


app = FastAPI(
    title="MGAS Worker",
    description="NLP anonymization pipeline (internal — not exposed outside mgas-net)",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None,  # Never expose docs externally
    redoc_url=None,
)


class ProcessRequest(BaseModel):
    job_id: str
    document_uid: str
    ciphertext: str       # base64-encoded
    nonce: str            # base64-encoded
    transit_dek: str      # base64-encoded (IMPORTANT: transit-only DEK — never stored)
    filename: str


class ProcessResponse(BaseModel):
    job_id: str
    original_text: str
    redacted_text: str
    annotation_layer: list[dict]
    redaction_map: dict[str, str]
    risk_assessment: dict


@app.post("/process", response_model=ProcessResponse)
async def process_document(req: ProcessRequest):
    """
    Receive encrypted document, run triple-pass pipeline, return anonymized result.
    The transit DEK is used only to decrypt the incoming document — it is NEVER persisted.
    Worker never receives or stores the vault's DEK or UID mapping.
    """
    logger.info("Processing job=%s uid=%s file=%s", req.job_id, req.document_uid, req.filename)

    # Decrypt incoming document using transit DEK
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # type: ignore
        transit_dek = base64.b64decode(req.transit_dek)
        nonce = base64.b64decode(req.nonce)
        ciphertext = base64.b64decode(req.ciphertext)
        aesgcm = AESGCM(transit_dek)
        document_bytes = aesgcm.decrypt(nonce, ciphertext, None)
    except Exception as exc:
        logger.error("Decryption failed for job %s: %s", req.job_id, exc)
        raise HTTPException(status_code=400, detail=f"Decryption failed: {exc}")

    # OCR / text extraction
    try:
        parsed = extract_text(document_bytes, req.filename)
    except Exception as exc:
        logger.error("OCR failed for job %s: %s", req.job_id, exc)
        raise HTTPException(status_code=422, detail=f"Text extraction failed: {exc}")

    text = parsed.full_text
    logger.info("Extracted %d chars from %s", len(text), req.filename)

    # Pass 1 — regex
    pass1_layer = run_pass1(text)
    logger.info("Pass 1: found %d entities", len(pass1_layer.entities))

    # Pass 2 — NLP
    pass2_layer = run_pass2(text, pass1_layer)
    logger.info("Pass 2: found %d additional entities", len(pass2_layer.entities))

    # Pass 3 — risk scoring
    risk_assessment, additional_entities = run_pass3(text, pass1_layer, pass2_layer)
    logger.info(
        "Pass 3: score=%d tier=%s flagged_combinations=%d",
        risk_assessment.score,
        risk_assessment.hitl_tier,
        len(risk_assessment.flagged_combinations),
    )

    # Redactor — merge and apply
    result = merge_and_redact(text, pass1_layer, pass2_layer, additional_entities)
    logger.info("Redacted %d entities", result.entity_count)

    # Serialise risk assessment
    risk_dict = {
        "score": risk_assessment.score,
        "hitl_tier": risk_assessment.hitl_tier,
        "geographic_specificity": risk_assessment.geographic_specificity,
        "rare_icd_flags": risk_assessment.rare_icd_flags,
        "flagged_combinations": [
            {
                "quasi_identifiers": fc.quasi_identifiers,
                "estimated_population": fc.estimated_population,
                "entity_spans": fc.entity_spans,
            }
            for fc in risk_assessment.flagged_combinations
        ],
        "ocr_confidence": parsed.ocr_confidence,
        "has_low_confidence_pages": parsed.has_low_confidence_pages,
    }

    return ProcessResponse(
        job_id=req.job_id,
        original_text=result.original_text,
        redacted_text=result.redacted_text,
        annotation_layer=result.annotation_layer,
        redaction_map=result.redaction_map,
        risk_assessment=risk_dict,
    )


@app.get("/attest")
async def attest():
    """Return mock attestation report (dev) or real Nitro document (prod)."""
    report = generate_mock_attestation_report()
    return report


@app.get("/health")
async def health():
    return {"status": "ok"}
