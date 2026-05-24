"""
Three-tier key hierarchy: MKEK (HSM) → DK (memory) → DEK (per-document).
In dev mode, falls back to software key if SoftHSM2 is unavailable.
"""
import os
import logging
import hashlib
import hmac
from typing import Tuple

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.keywrap import aes_key_wrap, aes_key_unwrap
from cryptography.hazmat.primitives import hashes, hmac as crypto_hmac
from cryptography.hazmat.backends import default_backend

logger = logging.getLogger(__name__)

# Process-memory key slots — never written to disk or logs
_domain_key: bytes | None = None
_uid_signing_key: bytes | None = None
_initialized: bool = False


def init_session() -> None:
    """
    Initialise the key session.
    Production: loads MKEK from SoftHSM2 via PKCS#11, derives DK + USK.
    Dev fallback: derives both keys from SECRET_KEY env var.
    """
    global _domain_key, _uid_signing_key, _initialized

    if _initialized:
        return

    from vault.config import settings  # type: ignore

    if not settings.is_dev:
        # TODO(prod): Use real PKCS#11 to unwrap MKEK from SoftHSM2 / AWS CloudHSM.
        # from pkcs11 import lib as pkcs11_lib
        # lib = pkcs11_lib(settings.pkcs11_so_path)
        # token = lib.get_token(token_label=settings.hsm_token_label)
        # with token.open(user_pin=settings.hsm_user_pin) as session:
        #     mkek_obj = session.get_key(label=settings.hsm_mkek_label)
        #     mkek_bytes = mkek_obj[...].extract()  # depends on HSM capability
        # _domain_key = _derive_key(mkek_bytes, b"domain-key")
        # _uid_signing_key = _derive_key(mkek_bytes, b"uid-signing-key")
        raise RuntimeError(
            "Production HSM not configured. Set MGAS_ENV=development for dev mode."
        )

    try:
        _try_pkcs11_init(settings)
        logger.info("HSM session initialised via PKCS#11")
    except Exception as exc:
        logger.warning(
            "SoftHSM2 not available (%s) — using software fallback (dev only)", exc
        )
        _software_fallback(settings)

    _initialized = True


def _try_pkcs11_init(settings) -> None:
    """Attempt real PKCS#11 session with SoftHSM2."""
    # TODO(prod): replace with production HSM library.
    import pkcs11  # type: ignore
    from pkcs11 import lib as pkcs11_lib, Attribute, KeyType, ObjectClass

    lib = pkcs11_lib(settings.pkcs11_so_path)
    token = lib.get_token(token_label=settings.hsm_token_label)
    with token.open(user_pin=settings.hsm_user_pin) as session:
        # Find the MKEK AES key on the HSM
        mkek_objs = list(
            session.get_objects(
                {
                    Attribute.LABEL: settings.hsm_mkek_label,
                    Attribute.CLASS: ObjectClass.SECRET_KEY,
                }
            )
        )
        if not mkek_objs:
            raise ValueError(f"MKEK '{settings.hsm_mkek_label}' not found on token")
        mkek_obj = mkek_objs[0]
        mkek_bytes = bytes(mkek_obj[Attribute.VALUE])

    global _domain_key, _uid_signing_key
    _domain_key = _derive_key(mkek_bytes, b"mgas-domain-key-v1")
    _uid_signing_key = _derive_key(mkek_bytes, b"mgas-uid-signing-key-v1")


def _software_fallback(settings) -> None:
    """Dev-only software key derivation from SECRET_KEY."""
    global _domain_key, _uid_signing_key
    root = settings.secret_key.encode()
    _domain_key = _derive_key(root, b"mgas-domain-key-v1")
    _uid_signing_key = _derive_key(root, b"mgas-uid-signing-key-v1")


def _derive_key(ikm: bytes, info: bytes) -> bytes:
    """HKDF-SHA256 to derive a 32-byte sub-key."""
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    from cryptography.hazmat.primitives import hashes

    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=info,
        backend=default_backend(),
    )
    return hkdf.derive(ikm)


def _ensure_init() -> None:
    if not _initialized:
        init_session()


def get_uid_signing_key() -> bytes:
    _ensure_init()
    assert _uid_signing_key is not None
    return _uid_signing_key


def wrap_dek(dek: bytes) -> bytes:
    """Wrap a 32-byte DEK under the Domain Key using AES-256 key wrap (RFC 3394)."""
    _ensure_init()
    assert _domain_key is not None
    return aes_key_wrap(
        wrapping_key=_domain_key,
        key_to_wrap=dek,
        backend=default_backend(),
    )


def unwrap_dek(wrapped_dek: bytes) -> bytes:
    """Unwrap a DEK from its RFC 3394 wrapped form."""
    _ensure_init()
    assert _domain_key is not None
    return aes_key_unwrap(
        wrapping_key=_domain_key,
        wrapped_key=wrapped_dek,
        backend=default_backend(),
    )


def encrypt_record(plaintext: bytes, dek: bytes) -> Tuple[bytes, bytes]:
    """
    AES-256-GCM encrypt.
    Returns (ciphertext_with_tag, nonce).
    """
    nonce = os.urandom(12)  # 96-bit nonce per NIST SP 800-38D
    aesgcm = AESGCM(dek)
    ciphertext = aesgcm.encrypt(nonce, plaintext, None)
    return ciphertext, nonce


def decrypt_record(ciphertext: bytes, nonce: bytes, dek: bytes) -> bytes:
    """AES-256-GCM decrypt. Raises cryptography.exceptions.InvalidTag on tamper."""
    aesgcm = AESGCM(dek)
    return aesgcm.decrypt(nonce, ciphertext, None)


def generate_dek() -> bytes:
    """Generate a fresh 256-bit DEK."""
    return os.urandom(32)
