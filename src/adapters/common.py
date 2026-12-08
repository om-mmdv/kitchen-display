"""Small helpers shared by all platform adapters."""
import hashlib
import hmac
from typing import Optional


def sign(body: bytes, secret: str) -> str:
    """HMAC-SHA256 of the raw request body, as a hex string."""
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def signature_matches(body: bytes, signature: Optional[str], secret: str) -> bool:
    """True only if the signature is correct. No secret or no signature means reject."""
    if not secret or not signature:
        return False
    # compare_digest takes the same time for every input, so attackers learn nothing from timing
    return hmac.compare_digest(sign(body, secret), signature.strip().lower())


def trim(text, limit: int) -> Optional[str]:
    """Cut a text to our column size. Empty text becomes None."""
    if text is None:
        return None
    text = str(text).strip()
    return text[:limit] if text else None


def clamp_quantity(value) -> int:
    """A quantity must be between 1 and 100, whatever the platform sends."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = 1
    return max(1, min(100, number))
