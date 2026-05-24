"""
Mock TEE attestation for development.
Simulates a Nitro Enclave attestation handshake.
In production, replace with real AWS Nitro attestation document generation.
# TODO(prod): Replace with real Nitro Enclave attestation document.
"""
import hashlib
import hmac
import json
import os
import time


def generate_mock_attestation_report() -> dict:
    """
    Returns a signed mock attestation report.
    The 'measurement' field simulates PCR0 (enclave image hash).
    """
    measurement = os.environ.get(
        "WORKER_EXPECTED_MEASUREMENT", "dev-mock-measurement-hash-abc123"
    )
    timestamp = int(time.time())
    nonce = os.urandom(16).hex()

    # Simulated payload
    payload = {
        "version": "1.0",
        "timestamp": timestamp,
        "nonce": nonce,
        "measurement": measurement,
        "pcr0": measurement,
        "pcr1": "mock-pcr1-kernel-hash",
        "pcr2": "mock-pcr2-app-hash",
        "enclave_id": "dev-enclave-001",
        "environment": "development",
    }

    # Compute a mock HMAC signature over the payload (for structural completeness)
    signing_key = os.environ.get("SECRET_KEY", "dev-secret").encode()
    payload_bytes = json.dumps(payload, sort_keys=True).encode()
    signature = hmac.new(signing_key, payload_bytes, hashlib.sha256).hexdigest()

    return {
        **payload,
        "signature": signature,
        # TODO(prod): Replace entire response with a real COSE_Sign1 CBOR document
        # as produced by the AWS Nitro Enclaves SDK attestation API.
        # Reference: https://docs.aws.amazon.com/enclaves/latest/user/nitro-enclave-concepts.html
    }
