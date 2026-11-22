from __future__ import annotations

import re

from pydantic import BaseModel, Field


class PIILeakPreventedError(RuntimeError):
    """Raised when raw user PII survives sanitization prior to any external LLM call."""


class RedactionResult(BaseModel):
    redacted_text: str
    redactions_count: int
    redacted_types: list[str] = Field(default_factory=list)


_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_IBAN_RE = re.compile(r"\bPK\d{2}[-\s]?[A-Z]{4}(?:[-\s]?[A-Z0-9]{4}){4}\b|\bPK\d{2}[A-Z]{4}[A-Z0-9]{16}\b", re.I)
_CNIC_DASHED_RE = re.compile(r"\b\d{5}[-\s.]\d{7}[-\s.]\d\b")
_CNIC_COMPACT_RE = re.compile(r"(?<!PKR\s)(?<!Rs\.\s)(?<!Rs\s)\b[1-8]\d{12}\b")
_PHONE_PK_RE = re.compile(
    r"(?:(?:\+|00)92|0)[-\s]?(?:\(3\d{2}\)|3\d{2})[-\s]?\d{3}[-\s]?\d{4}\b|"
    r"(?:(?:\+|00)92|0)[-\s]?(?:21|42|51|61|91)[-\s]?\d{7,8}\b"
)
_PSEB_RE = re.compile(
    r"\bPSEB[-/\s]+(?=[A-Z0-9/-]*\d{2,})[A-Z0-9][A-Z0-9/-]{3,}\b|"
    r"\bPSEB[-\s#:]*(?=[A-Z0-9-]*\d{3,})[A-Z0-9-]{4,}\b",
    re.I,
)
_NTN_DASH_RE = re.compile(r"\b\d{7}-\d\b")
_NTN_PREFIX_RE = re.compile(r"\bNTN[:#\s-]*\d{7,8}(?:-\d)?\b", re.I)
_BANK_ACCT_RE = re.compile(
    r"(?<!PKR\s)(?<!Rs\.\s)(?<!Rs\s)(?:\b\d{4}[-\s]\d{4}[-\s]\d{4}(?:[-\s]\d{2,6})?\b|\b\d{12,19}\b)"
)

_NAMED_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("EMAIL", "[REDACTED_EMAIL]", _EMAIL_RE),
    ("IBAN", "[REDACTED_IBAN]", _IBAN_RE),
    ("CNIC", "[REDACTED_CNIC]", _CNIC_DASHED_RE),
    ("CNIC", "[REDACTED_CNIC]", _CNIC_COMPACT_RE),
    ("PHONE", "[REDACTED_PHONE]", _PHONE_PK_RE),
    ("PSEB_NO", "[REDACTED_PSEB_NO]", _PSEB_RE),
    ("NTN", "[REDACTED_NTN]", _NTN_DASH_RE),
    ("NTN", "[REDACTED_NTN]", _NTN_PREFIX_RE),
    ("BANK_ACCOUNT", "[REDACTED_ACCOUNT]", _BANK_ACCT_RE),
)


def _expand_known_pii(known_pii: list[str] | None) -> tuple[list[str], list[str]]:
    exact_secrets: list[str] = []
    name_tokens: list[str] = []
    if not known_pii:
        return exact_secrets, name_tokens

    for item in known_pii:
        if not item:
            continue
        cleaned = str(item).strip()
        if not cleaned or cleaned.startswith("[REDACTED_"):
            continue
        exact_secrets.append(cleaned)
        # If formatted with dashes/spaces (CNIC/phone/IBAN), also catch compact digits-only form
        compact = re.sub(r"[-\s]", "", cleaned)
        if len(compact) >= 7 and compact != cleaned:
            exact_secrets.append(compact)
        # Word-level tokens for multi-word user names (length >= 3)
        if "@" not in cleaned and not any(ch.isdigit() for ch in cleaned):
            for tok in re.split(r"\s+", cleaned):
                tok_clean = tok.strip(".,;:\"'()")
                if len(tok_clean) >= 3:
                    name_tokens.append(tok_clean)

    exact_secrets = sorted(set(exact_secrets), key=len, reverse=True)
    name_tokens = sorted(set(name_tokens), key=len, reverse=True)
    return exact_secrets, name_tokens


def redact_pii(text: str, *, known_pii: list[str] | None = None) -> RedactionResult:
    """Scrubs known user PII plus Pakistani CNIC/IBAN/Phone/Email/NTN/PSEB/Account identifiers."""
    if not text:
        return RedactionResult(redacted_text="", redactions_count=0, redacted_types=[])

    out = text
    total_count = 0
    seen_types: list[str] = []

    exact_secrets, name_tokens = _expand_known_pii(known_pii)

    for secret in exact_secrets:
        pat = re.compile(re.escape(secret), re.I)
        out, n = pat.subn("[REDACTED_USER_PII]", out)
        if n > 0:
            total_count += n
            if "USER_PII" not in seen_types:
                seen_types.append("USER_PII")

    for ptype, replacement, pattern in _NAMED_PATTERNS:
        out, n = pattern.subn(replacement, out)
        if n > 0:
            total_count += n
            if ptype not in seen_types:
                seen_types.append(ptype)

    for tok in name_tokens:
        pat = re.compile(rf"\b{re.escape(tok)}\b", re.I)
        out, n = pat.subn("[REDACTED_NAME]", out)
        if n > 0:
            total_count += n
            if "USER_NAME" not in seen_types:
                seen_types.append("USER_NAME")

    return RedactionResult(
        redacted_text=out,
        redactions_count=total_count,
        redacted_types=seen_types,
    )


def assert_no_raw_pii(outbound_text: str, *, known_pii: list[str] | None = None) -> None:
    """Fail-closed gate verifying no raw PII survives before calling Gemini."""
    if not outbound_text:
        return
    for ptype, _rep, pattern in _NAMED_PATTERNS:
        if pattern.search(outbound_text):
            raise PIILeakPreventedError(
                f"Blocked outbound LLM request: detected unredacted {ptype} identifier."
            )

    exact_secrets, name_tokens = _expand_known_pii(known_pii)
    low = outbound_text.lower()
    for secret in exact_secrets:
        if len(secret) >= 4 and secret.lower() in low:
            raise PIILeakPreventedError(
                "Blocked outbound LLM request: user profile PII substring survived redaction."
            )
    for tok in name_tokens:
        if re.search(rf"\b{re.escape(tok)}\b", outbound_text, re.I):
            raise PIILeakPreventedError(
                "Blocked outbound LLM request: user name token survived redaction."
            )
