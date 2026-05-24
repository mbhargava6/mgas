"""
Deterministic UID generation.
Format: K{key_version}-{BASE36(truncate(HMAC-SHA256(USK, internal_id), 8 chars)).upper()}
Example: K1-8KL29X3A
"""
import hmac
import hashlib
import struct
from vault.crypto.envelope import get_uid_signing_key  # type: ignore


_BASE36_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _to_base36(number: int) -> str:
    if number == 0:
        return "0"
    digits = []
    while number:
        digits.append(_BASE36_CHARS[number % 36])
        number //= 36
    return "".join(reversed(digits))


def generate_uid(internal_id: str, key_version: int = 1) -> str:
    """
    Deterministic HMAC-SHA256 UID. Same internal_id + key_version → same UID.
    The output is NOT reversible without the USK.
    """
    usk = get_uid_signing_key()
    mac = hmac.new(usk, internal_id.encode("utf-8"), hashlib.sha256).digest()
    # Take first 8 bytes → 64-bit integer → base36 → left-pad/truncate to 8 chars
    value = struct.unpack(">Q", mac[:8])[0]
    b36 = _to_base36(value).upper().zfill(8)[:8]
    return f"K{key_version}-{b36}"
