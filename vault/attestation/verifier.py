"""
Worker attestation verifier.
Dev mode: calls mock /attest endpoint, verifies measurement hash.
Prod mode: parses AWS Nitro attestation document (CBOR + COSE).
# TODO(prod): Implement full Nitro attestation verification.
"""
import logging
from typing import Any

import httpx

from vault.config import settings  # type: ignore

logger = logging.getLogger(__name__)


class AttestationError(Exception):
    pass


async def verify_worker_attestation() -> dict[str, Any]:
    """
    Perform attestation handshake with the worker before every job.
    Raises AttestationError if measurement does not match expected value.
    """
    if settings.is_dev:
        return await _verify_dev_attestation()
    else:
        return await _verify_prod_attestation()


async def _verify_dev_attestation() -> dict[str, Any]:
    """Dev: call mock /attest and check measurement field."""
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(settings.worker_attestation_url)
            resp.raise_for_status()
            report = resp.json()
    except Exception as exc:
        raise AttestationError(f"Worker attestation request failed: {exc}") from exc

    measurement = report.get("measurement")
    if measurement != settings.worker_expected_measurement:
        raise AttestationError(
            f"Attestation measurement mismatch: got {measurement!r}, "
            f"expected {settings.worker_expected_measurement!r}"
        )

    logger.info("Dev attestation OK — measurement=%s", measurement)
    return report


async def _verify_prod_attestation() -> dict[str, Any]:
    """
    Prod: verify AWS Nitro Enclaves attestation document.
    # TODO(prod): Implement full Nitro attestation verification:
    # 1. Fetch attestation document (CBOR-encoded COSE_Sign1) from worker
    # 2. Parse CBOR using cbor2 library
    # 3. Verify COSE signature against AWS Nitro CA certificate chain
    # 4. Extract PCR0 (enclave image measurement) from payload
    # 5. Compare PCR0 against pinned expected_measurement
    # 6. Verify certificate chain up to AWS Nitro root CA
    # 7. Check document freshness (timestamp within acceptable window)
    # Reference: https://docs.aws.amazon.com/enclaves/latest/user/verify-root.html
    """
    raise AttestationError(
        "Production Nitro attestation not implemented. "
        "Set MGAS_ENV=development for dev mode."
    )
