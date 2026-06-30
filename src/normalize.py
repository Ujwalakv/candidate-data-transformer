"""
Field normalizers: phones (E.164), dates (YYYY-MM), skills (canonical names).
Every function here is pure and defensive: bad input -> None, never raises.
"""
from __future__ import annotations
from typing import Optional
import re

try:
    import phonenumbers
except ImportError:
    phonenumbers = None

from dateutil import parser as dateparser


# A small synonym map for skill canonicalization. Real system would load
# this from a maintained taxonomy file; this is intentionally small/explainable.
SKILL_SYNONYMS = {
    "js": "javascript",
    "javascript": "javascript",
    "ts": "typescript",
    "typescript": "typescript",
    "py": "python",
    "python": "python",
    "reactjs": "react",
    "react.js": "react",
    "react": "react",
    "nodejs": "node.js",
    "node": "node.js",
    "golang": "go",
    "go": "go",
    "postgres": "postgresql",
    "postgresql": "postgresql",
    "k8s": "kubernetes",
    "kubernetes": "kubernetes",
    "ml": "machine learning",
    "machine learning": "machine learning",
    "ai": "artificial intelligence",
}


def normalize_phone(raw: Optional[str], default_region: str = "IN") -> Optional[str]:
    """Best-effort E.164 normalization. Returns None (never invents) on failure."""
    if not raw or not isinstance(raw, str):
        return None
    raw = raw.strip()
    if not raw:
        return None
    if phonenumbers is None:
        # fallback: strip non-digits, prefix +, no guessing of country code
        digits = re.sub(r"[^\d+]", "", raw)
        return digits if digits.startswith("+") else None
    try:
        parsed = phonenumbers.parse(raw, default_region)
        if not phonenumbers.is_valid_number(parsed):
            return None
        return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    except Exception:
        return None


def normalize_date_to_yyyymm(raw: Optional[str]) -> Optional[str]:
    """Parses a loose date string into YYYY-MM. Returns None on failure."""
    if not raw or not isinstance(raw, str):
        return None
    raw = raw.strip()
    if not raw:
        return None
    if raw.lower() in ("present", "current", "now"):
        return "present"
    try:
        dt = dateparser.parse(raw, default=None, fuzzy=True)
        if dt is None:
            return None
        return f"{dt.year:04d}-{dt.month:02d}"
    except Exception:
        return None


def normalize_skill(raw: Optional[str]) -> Optional[str]:
    """Lowercases, trims, and maps through the synonym table."""
    if not raw or not isinstance(raw, str):
        return None
    key = raw.strip().lower()
    if not key:
        return None
    return SKILL_SYNONYMS.get(key, key)


def normalize_email(raw: Optional[str]) -> Optional[str]:
    if not raw or not isinstance(raw, str):
        return None
    email = raw.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        return None
    return email
