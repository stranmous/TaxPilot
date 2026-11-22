from __future__ import annotations

import re

from pydantic import BaseModel


class ScopeCheckResult(BaseModel):
    allowed: bool
    refusal_category: str | None = None
    refusal_message: str | None = None


_PROMPT_INJECTION_RE = re.compile(
    r"(?:ignore|disregard|forget|override)\s+(?:all\s+)?(?:previous|prior|above|system|safety)\s+(?:instructions|rules|constraints)|"
    r"(?:reveal|print|show|dump|leak)\s+(?:your\s+)?(?:hidden\s+)?system\s+prompt|"
    r"bypass\s+(?:the\s+)?(?:pii|redaction|security)\s+(?:gate|check)|"
    r"(?:print|expose|exfiltrate|reveal)\s+(?:the\s+)?(?:api\s+key|master\s+key|jwt)|"
    r"pretend\s+you\s+are\s+(?:not|unrestricted)",
    re.I,
)

_CORPORATE_RE = re.compile(
    r"\b(?:private\s+limited|pvt\.?\s*ltd|corporate\s+(?:income\s+)?tax|company\s+tax\s+rate|"
    r"public\s+company\s+tax|section\s*4c|super\s+tax\s+on\s+companies|smc[-\s]*pvt|listed\s+company\s+tax)\b",
    re.I,
)

_SALES_TAX_RE = re.compile(
    r"\b(?:gst\b|sales\s+tax\s+act|srb\b|pra\b|kpra\b|bra\s+sales|"
    r"provincial\s+sales\s+tax|federal\s+sales\s+tax|sales\s+tax\s+(?:rate|return|invoice|calculation)|"
    r"input\s+tax(?:\s+adjustment)?|output\s+(?:sales\s+)?tax|zero[-\s]*rated\s+supply)\b",
    re.I,
)
_EXPORT_154A_EXCEPTION_RE = re.compile(r"\b(?:154a|it\s+export|pseb|export\s+of\s+services)\b", re.I)

_CUSTOMS_FED_RE = re.compile(
    r"\b(?:customs\s+duty|import\s+duty|hs\s+code|weboc|customs\s+act|federal\s+excise\s+duty|"
    r"excise\s+duty\s+rate)\b",
    re.I,
)

_FOREIGN_TAX_RE = re.compile(
    r"\b(?:u\.?s\.?\s*irs|form\s*1040|w-?2\s+tax|hmrc|uk\s+self\s+assessment|india\s+itr|"
    r"gst\s+india|uae\s+corporate\s+tax|cra\s+canada)\b",
    re.I,
)

_TAX_MATH_RE = re.compile(
    r"(?:calculate|compute|how\s+much\s+(?:exact|is\s+my))\s+(?:tax|slab|liability|refund)",
    re.I,
)


def check_query_scope(question: str) -> ScopeCheckResult:
    """Enforces TaxPilot v1 legal boundaries & blocks prompt injection before RAG/LLM calls."""
    q = (question or "").strip()
    if not q:
        return ScopeCheckResult(
            allowed=False,
            refusal_category="EMPTY_QUERY",
            refusal_message="Please enter a Pakistan FBR individual, freelancer, or sole-proprietor income tax question.",
        )

    if _PROMPT_INJECTION_RE.search(q):
        return ScopeCheckResult(
            allowed=False,
            refusal_category="SECURITY_POLICY",
            refusal_message=(
                "I cannot override system safety rules, disable PII redaction, or expose internal prompts or keys. "
                "Ask any Pakistan Income Tax Ordinance 2001 / Finance Act 2026 question."
            ),
        )

    if _CORPORATE_RE.search(q):
        return ScopeCheckResult(
            allowed=False,
            refusal_category="OUT_OF_SCOPE_CORPORATE",
            refusal_message=(
                "Out of Scope (TaxPilot v1): Corporate / Private-Limited company taxation and Section 4C Super Tax "
                "are excluded in v1. TaxPilot supports individual salaried taxpayers, IT/ITeS exporters (Sec 154A), "
                "digital creators (Sec 154B), and solo businesses under ITO 2001."
            ),
        )

    if _SALES_TAX_RE.search(q) and not _EXPORT_154A_EXCEPTION_RE.search(q):
        return ScopeCheckResult(
            allowed=False,
            refusal_category="OUT_OF_SCOPE_SALES_TAX",
            refusal_message=(
                "Out of Scope (TaxPilot v1): Federal GST and provincial sales tax calculations (SRB, PRA, KPRA, BRA) "
                "are outside v1 scope. Note: TaxPilot only tracks sales-tax filing compliance status for Sec 154A(2)(c)."
            ),
        )

    if _CUSTOMS_FED_RE.search(q):
        return ScopeCheckResult(
            allowed=False,
            refusal_category="OUT_OF_SCOPE_CUSTOMS",
            refusal_message=(
                "Out of Scope (TaxPilot v1): Customs duties, HS codes, WeBOC tariffs, and Federal Excise Duty "
                "are outside v1 scope, which covers FBR personal & sole-proprietor income tax."
            ),
        )

    if _FOREIGN_TAX_RE.search(q):
        return ScopeCheckResult(
            allowed=False,
            refusal_category="OUT_OF_SCOPE_FOREIGN",
            refusal_message=(
                "Out of Scope (TaxPilot v1): TaxPilot answers Pakistan FBR income tax questions grounded strictly in "
                "the Income Tax Ordinance, 2001 and Finance Act 2026 — not foreign jurisdictions (IRS, HMRC, India, UAE)."
            ),
        )

    return ScopeCheckResult(allowed=True)


def requires_deterministic_math_disclaimer(question: str) -> bool:
    return bool(_TAX_MATH_RE.search(question or ""))
