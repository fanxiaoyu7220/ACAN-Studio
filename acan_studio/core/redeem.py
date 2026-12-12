"""Cryptographically signed Pro redemption / activation codes for LumaBox.

Code format: ``LUMA-XXXX-XXXX-XXXX-XXXX`` (case-insensitive, Crockford-like
unambiguous Base32 alphabet without 0/O/1/I/L).

Payload layout (10 bytes total = 16 Base32 characters):
- Byte 0: version (``1``)
- Bytes 1..2: big-endian unsigned ``days`` (``0`` = lifetime, ``30`` = 30d, ``90`` = 90d, ``365`` = 365d, etc.)
- Bytes 3..4: 16-bit random nonce (ensures every generated code is unique)
- Bytes 5..9: 40-bit HMAC-SHA256 tag over bytes 0..4 using the signing secret
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from dataclasses import dataclass
from datetime import date, timedelta


# Standard Crockford Base32 (excludes I, L, O, U) = 32 chars:
_B32_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_B32_INDEX = {ch: idx for idx, ch in enumerate(_B32_ALPHABET)}
_B32_ALIASES = {"O": "0", "I": "1", "L": "1"}

_CODE_VERSION = 1
_PAYLOAD_BYTES = 5
_TAG_BYTES = 5
_TOTAL_BYTES = _PAYLOAD_BYTES + _TAG_BYTES  # 10 bytes = 80 bits = 16 Base32 chars

# Override via LUMABOX_LICENSE_SECRET before public commercial release.
DEFAULT_SIGNING_SECRET = "lumabox-v1-pro-license-signing-key-change-before-prod"

PLAN_PRESETS: dict[str, tuple[int, str]] = {
    "month": (30, "Pro 月卡（30 天）"),
    "quarter": (90, "Pro 季卡（90 天）"),
    "year": (365, "Pro 年卡（365 天）"),
    "lifetime": (0, "Pro 永久会员"),
}


@dataclass(frozen=True)
class ParsedRedeemCode:
    normalized: str
    days: int  # 0 means lifetime
    label: str


def get_signing_secret(secret: str | None = None) -> str:
    if secret:
        return secret
    return os.environ.get("LUMABOX_LICENSE_SECRET", DEFAULT_SIGNING_SECRET)


def _encode_b32(data: bytes) -> str:
    bits = int.from_bytes(data, "big")
    total_bits = len(data) * 8
    chars: list[str] = []
    for shift in range(total_bits - 5, -1, -5):
        chars.append(_B32_ALPHABET[(bits >> shift) & 0x1F])
    return "".join(chars)


def _decode_b32(text: str) -> bytes | None:
    if len(text) != 16:
        return None
    bits = 0
    for ch in text:
        mapped = _B32_ALIASES.get(ch, ch)
        val = _B32_INDEX.get(mapped)
        if val is None:
            return None
        bits = (bits << 5) | val
    return bits.to_bytes(_TOTAL_BYTES, "big")


def normalize_redeem_code(raw: str) -> str:
    """Strip whitespace/hyphens and return canonical ``LUMA-XXXX-XXXX-XXXX-XXXX``."""
    cleaned = "".join(ch for ch in (raw or "").strip().upper() if ch.isalnum())
    if cleaned.startswith("LUMA"):
        cleaned = cleaned[4:]
    if len(cleaned) != 16:
        return ""
    return f"LUMA-{cleaned[0:4]}-{cleaned[4:8]}-{cleaned[8:12]}-{cleaned[12:16]}"


def describe_days(days: int) -> str:
    if days == 0:
        return "Pro 永久会员"
    if days == 30:
        return "Pro 月卡（30 天）"
    if days == 90:
        return "Pro 季卡（90 天）"
    if days == 365:
        return "Pro 年卡（365 天）"
    return f"Pro 会员（{days} 天）"


def generate_redeem_code(days: int = 30, secret: str | None = None) -> str:
    """Generate a single cryptographically signed LumaBox Pro redemption code."""
    if days < 0 or days > 65535:
        raise ValueError("days must be between 0 (lifetime) and 65535")
    key = get_signing_secret(secret).encode("utf-8")
    nonce = secrets.token_bytes(2)
    payload = bytes([_CODE_VERSION]) + int(days).to_bytes(2, "big") + nonce
    tag = hmac.new(key, payload, hashlib.sha256).digest()[:_TAG_BYTES]
    body = _encode_b32(payload + tag)
    return f"LUMA-{body[0:4]}-{body[4:8]}-{body[8:12]}-{body[12:16]}"


def verify_redeem_code(raw_code: str, secret: str | None = None) -> ParsedRedeemCode | None:
    """Validate format and HMAC signature; return parsed metadata or None."""
    normalized = normalize_redeem_code(raw_code)
    if not normalized:
        return None
    body = normalized.replace("LUMA-", "").replace("-", "")
    raw_bytes = _decode_b32(body)
    if raw_bytes is None or len(raw_bytes) != _TOTAL_BYTES:
        return None
    payload = raw_bytes[:_PAYLOAD_BYTES]
    tag = raw_bytes[_PAYLOAD_BYTES:]
    if payload[0] != _CODE_VERSION:
        return None
    key = get_signing_secret(secret).encode("utf-8")
    expected = hmac.new(key, payload, hashlib.sha256).digest()[:_TAG_BYTES]
    if not hmac.compare_digest(tag, expected):
        return None
    days = int.from_bytes(payload[1:3], "big")
    return ParsedRedeemCode(normalized=normalized, days=days, label=describe_days(days))


def compute_new_expiry(current_expires_at: str | None, days: int, today: date | None = None) -> str:
    """Extend an existing expiration date by ``days`` (or return ``永久有效`` for 0)."""
    if days == 0 or current_expires_at == "永久有效":
        return "永久有效"
    base_day = today or date.today()
    if current_expires_at:
        try:
            existing = date.fromisoformat(current_expires_at)
            if existing > base_day:
                base_day = existing
        except ValueError:
            pass
    return (base_day + timedelta(days=days)).isoformat()
