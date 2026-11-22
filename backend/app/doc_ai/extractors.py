from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.doc_ai.ocr_engine import OCRLine, OCRResult
from app.tax_engine.calculator import ZERO, q2

DocType = Literal[
    "BANK_CSV",
    "PRC",
    "SALARY_SLIP",
    "UTILITY_BILL",
    "TELECOM_BILL",
    "DONATION_RECEIPT",
    "VPS_STATEMENT",
    "RECEIPT",
    "UNKNOWN",
]

_KNOWN_DOC_TYPES = {
    "BANK_CSV",
    "PRC",
    "SALARY_SLIP",
    "UTILITY_BILL",
    "TELECOM_BILL",
    "DONATION_RECEIPT",
    "VPS_STATEMENT",
    "RECEIPT",
}


class ExtractedField(BaseModel):
    name: str
    value: str | None = None
    confidence: float = 0.0
    raw_match: str | None = None


class DocumentExtractionResult(BaseModel):
    detected_doc_type: DocType
    fields: dict[str, ExtractedField]
    overall_confidence: float
    arithmetic_valid: bool
    arithmetic_issues: list[str] = Field(default_factory=list)
    statutory_warnings: list[str] = Field(default_factory=list)
    suggested_transaction: dict[str, Any] | None = None


def _line_confidence(lines: list[OCRLine], match_str: str | None, fallback: float) -> float:
    if not match_str:
        return 0.0
    needle = match_str.strip().lower()
    for ln in lines:
        if needle in ln.text.lower():
            return round(ln.confidence, 4)
    tokens = [t for t in re.split(r"\s+", needle) if len(t) >= 3]
    for tok in tokens:
        for ln in lines:
            if tok in ln.text.lower():
                return round(max(0.5, ln.confidence * 0.95), 4)
    return round(fallback, 4)


def _dec(val: str | None) -> Decimal | None:
    if not val:
        return None
    cleaned = re.sub(r"(?i)(?:pkr|rs\.?|usd|eur|gbp|,|\s)", "", val).strip()
    if not cleaned:
        return None
    try:
        return q2(Decimal(cleaned))
    except InvalidOperation:
        return None


def _norm_date(raw: str | None) -> str | None:
    if not raw:
        return None
    s = raw.strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return s


def _match_field(
    lines: list[OCRLine],
    full_text: str,
    name: str,
    patterns: tuple[re.Pattern[str], ...],
    fallback_conf: float,
    *,
    spec_weight: float = 0.98,
    transform: Any = None,
) -> ExtractedField:
    for pat in patterns:
        m = pat.search(full_text)
        if m:
            raw_val = m.group(1).strip() if m.lastindex and m.lastindex >= 1 else m.group(0).strip()
            val = transform(raw_val) if transform else raw_val
            conf = round(min(1.0, _line_confidence(lines, raw_val, fallback_conf) * spec_weight), 4)
            return ExtractedField(name=name, value=str(val) if val is not None else None, confidence=conf, raw_match=m.group(0).strip())
    return ExtractedField(name=name, value=None, confidence=0.0, raw_match=None)


def detect_doc_type(text: str, filename: str = "", requested_type: str = "AUTO") -> DocType:
    req = (requested_type or "AUTO").strip().upper()
    if req != "AUTO" and req in _KNOWN_DOC_TYPES:
        return req  # type: ignore[return-value]

    ext = Path(filename or "").suffix.lower()
    if ext == ".csv":
        return "BANK_CSV"

    low = f"{filename} {text}".lower()
    if any(k in low for k in ("proceeds realization", "e-prc", "prc no", "sbp purpose", "purpose code", "9186", "9471", "home remittance")):
        return "PRC"
    if any(k in low for k in ("salary slip", "payslip", "pay slip", "gross salary", "net salary", "sec 149", "tax deducted 149")):
        return "SALARY_SLIP"
    if any(k in low for k in ("lesco", "k-electric", "kelectric", "iesco", "mepco", "gepco", "fesco", "sngpl", "ssgc", "electricity bill", "gas bill", "235")):
        return "UTILITY_BILL"
    if any(k in low for k in ("ptcl", "stormfiber", "nayatel", "jazz", "zong", "ufone", "telenor", "advance tax 236", "telecom", "broadband")):
        return "TELECOM_BILL"
    if any(k in low for k in ("donation", "shaukat khanum", "edhi", "saylani", "siut", "akhuwat", "sec 61", "section 61", "zakat")):
        return "DONATION_RECEIPT"
    if any(k in low for k in ("voluntary pension", "vps", "meezan tahaffuz", "nafa pension", "sec 63", "section 63")):
        return "VPS_STATEMENT"
    if any(k in low for k in ("invoice", "receipt", "total", "subtotal", "tax")):
        return "RECEIPT"
    return "UNKNOWN"


_DATE_PAT = r"(\d{4}-\d{2}-\d{2}|\d{1,2}[-/]\d{1,2}[-/]\d{4}|\d{1,2}[-\s](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[-\s]\d{4})"
_AMT_PAT = r"(?:PKR|Rs\.?|USD|EUR|GBP)?\s*([\d,]+(?:\.\d{1,2})?)"


def _extract_prc(ocr: OCRResult) -> DocumentExtractionResult:
    txt = ocr.full_text
    lines = ocr.lines
    base = ocr.mean_confidence

    fields = {
        "prc_number": _match_field(lines, txt, "prc_number", (re.compile(r"(?:e-?PRC|PRC)\s*(?:No\.?|Number|#|:)?\s*[:#-]?\s*([A-Z0-9-]{5,30})", re.I),), base),
        "issue_date": _match_field(lines, txt, "issue_date", (re.compile(rf"(?:Date|Dated|Realization\s*Date)\s*[:#-]?\s*{_DATE_PAT}", re.I), re.compile(_DATE_PAT, re.I)), base, transform=_norm_date),
        "bank_name": _match_field(lines, txt, "bank_name", (re.compile(r"\b(Meezan\s+Bank|HBL|Habib\s+Bank|UBL|Bank\s+Alfalah|MCB|Standard\s+Chartered(?:\s+PK)?|Faysal\s+Bank|Askari\s+Bank|Soneri\s+Bank|JS\s+Bank)\b", re.I),), base),
        "sbp_purpose_code": _match_field(lines, txt, "sbp_purpose_code", (re.compile(r"(?:Purpose\s*Code|SBP\s*(?:Purpose)?\s*Code|Code)\s*[:#-]?\s*(\d{4})\b", re.I), re.compile(r"\b(9186|9185|9471)\b")), base),
        "foreign_currency": _match_field(lines, txt, "foreign_currency", (re.compile(r"\b(USD|EUR|GBP|AED|SAR|CAD|AUD)\b", re.I),), base, transform=lambda s: s.upper()),
        "foreign_amount": _match_field(lines, txt, "foreign_amount", (re.compile(r"(?:USD|EUR|GBP|Foreign\s*Amount|FCY\s*Amount)\s*[:=]?\s*([\d,]+(?:\.\d{1,2})?)", re.I),), base, transform=lambda s: str(_dec(s) or s)),
        "fx_rate": _match_field(lines, txt, "fx_rate", (re.compile(r"(?:FX\s*Rate|Exchange\s*Rate|Rate)\s*[:=@]?\s*(?:PKR\s*)?(\d{2,3}(?:\.\d{1,4})?)", re.I),), base),
        "pkr_amount": _match_field(lines, txt, "pkr_amount", (re.compile(rf"(?:PKR\s*Equivalent|PKR\s*Amount|Net\s*PKR|Realized\s*Amount|Total\s*PKR)\s*[:=]?\s*{_AMT_PAT}", re.I), re.compile(r"(?:PKR|Rs\.?)\s*([\d,]{4,}(?:\.\d{1,2})?)", re.I)), base, transform=lambda s: str(_dec(s) or s)),
        "wht_rate_pct": _match_field(lines, txt, "wht_rate_pct", (re.compile(r"(?:154A|WHT|Tax)\s*(?:Rate|@)?\s*[:@]?\s*(\d(?:\.\d{1,2})?)\s*%", re.I),), base),
        "wht_deducted_pkr": _match_field(lines, txt, "wht_deducted_pkr", (re.compile(rf"(?:WHT\s*Deducted|Tax\s*Deducted|Sec\s*154A\s*Tax|Withholding\s*Tax)\s*[:=]?\s*{_AMT_PAT}", re.I),), base, transform=lambda s: str(_dec(s) or s)),
    }

    issues: list[str] = []
    warnings: list[str] = []

    fc = _dec(fields["foreign_amount"].value)
    fx = Decimal(fields["fx_rate"].value) if fields["fx_rate"].value and re.match(r"^\d+(\.\d+)?$", fields["fx_rate"].value) else None
    pkr = _dec(fields["pkr_amount"].value)
    wht = _dec(fields["wht_deducted_pkr"].value)
    wht_pct = Decimal(fields["wht_rate_pct"].value) if fields["wht_rate_pct"].value and re.match(r"^\d+(\.\d+)?$", fields["wht_rate_pct"].value) else None

    if fc is not None and fx is not None and pkr is not None and pkr > ZERO:
        expected_pkr = q2(fc * fx)
        tol = max(Decimal("5.00"), q2(pkr * Decimal("0.005")))
        if abs(expected_pkr - pkr) > tol:
            issues.append(
                f"FX conversion mismatch: {fc} x {fx} = PKR {expected_pkr:,.2f}, "
                f"but PRC states PKR {pkr:,.2f} (diff PKR {abs(expected_pkr - pkr):,.2f})."
            )

    if pkr is not None and wht is not None and wht_pct is not None and pkr > ZERO:
        expected_wht = q2(pkr * (wht_pct / Decimal("100")))
        tol_w = max(Decimal("2.00"), q2(pkr * Decimal("0.001")))
        if abs(expected_wht - wht) > tol_w:
            issues.append(
                f"PRC withholding tax mismatch: {wht_pct}% of PKR {pkr:,.2f} = PKR {expected_wht:,.2f}, "
                f"but document states PKR {wht:,.2f}."
            )

    sbp_code = fields["sbp_purpose_code"].value
    if sbp_code == "9471":
        warnings.append(
            "SBP_9471_HOME_REMITTANCE_TRAP: Bank tagged proceeds under Purpose Code 9471 (Home Remittance) "
            "instead of 9186/9185 (IT/ITeS Export); Sec 154A 0.25%/1% FTR requires export purpose code correction."
        )

    non_null_confs = [f.confidence for f in fields.values() if f.value is not None]
    overall = round(sum(non_null_confs) / len(non_null_confs), 4) if non_null_confs else 0.0
    if issues:
        overall = round(max(0.1, overall * 0.75), 4)

    suggested = None
    if pkr is not None and pkr > ZERO:
        suggested = {
            "tx_date": fields["issue_date"].value or "2026-11-15",
            "bank_or_wallet": fields["bank_name"].value or "Unknown",
            "raw_narration": f"PRC {fields['prc_number'].value or 'IMPORT'} SBP-{sbp_code or '9186'} FX EXPORT PROCEEDS",
            "amount_pkr": float(pkr),
            "direction": "CREDIT",
            "category": "IT_EXPORT_FX_154A",
            "tax_section": "154A",
            "wht_amount_pkr": float(wht or ZERO),
            "sbp_purpose_code": sbp_code,
        }

    return DocumentExtractionResult(
        detected_doc_type="PRC",
        fields=fields,
        overall_confidence=overall,
        arithmetic_valid=len(issues) == 0,
        arithmetic_issues=issues,
        statutory_warnings=warnings,
        suggested_transaction=suggested,
    )


def _extract_salary_slip(ocr: OCRResult) -> DocumentExtractionResult:
    txt = ocr.full_text
    lines = ocr.lines
    base = ocr.mean_confidence

    fields = {
        "employer_name": _match_field(lines, txt, "employer_name", (re.compile(r"(?:Employer|Company|Organization)\s*[:#-]?\s*([A-Za-z0-9 &.,()-]{3,60})", re.I),), base),
        "pay_period": _match_field(lines, txt, "pay_period", (re.compile(r"(?:Pay\s*Period|Month|Salary\s*Month)[ \t]*[:#-]?[ \t]*([A-Za-z0-9 ,-]{4,25})", re.I), re.compile(_DATE_PAT, re.I)), base, transform=_norm_date),
        "gross_salary_pkr": _match_field(lines, txt, "gross_salary_pkr", (re.compile(rf"(?:Gross\s*Salary|Gross\s*Pay|Total\s*Earnings)\s*[:=]?\s*{_AMT_PAT}", re.I),), base, transform=lambda s: str(_dec(s) or s)),
        "income_tax_149_pkr": _match_field(lines, txt, "income_tax_149_pkr", (re.compile(rf"(?:Income\s*Tax(?:\s*\(?Sec\s*149\)?)?|Tax\s*Deducted|WHT\s*149)\s*[:=]?\s*{_AMT_PAT}", re.I),), base, transform=lambda s: str(_dec(s) or s)),
        "other_deductions_pkr": _match_field(lines, txt, "other_deductions_pkr", (re.compile(rf"(?:Other\s*Deductions?|EOBI\s*/?\s*PF|Provident\s*Fund)\s*[:=]?\s*{_AMT_PAT}", re.I),), base, transform=lambda s: str(_dec(s) or s)),
        "net_salary_pkr": _match_field(lines, txt, "net_salary_pkr", (re.compile(rf"(?:Net\s*Salary|Net\s*Pay(?:able)?|Take\s*Home)\s*[:=]?\s*{_AMT_PAT}", re.I),), base, transform=lambda s: str(_dec(s) or s)),
    }

    issues: list[str] = []
    gross = _dec(fields["gross_salary_pkr"].value)
    tax149 = _dec(fields["income_tax_149_pkr"].value) or ZERO
    other_ded = _dec(fields["other_deductions_pkr"].value) or ZERO
    net = _dec(fields["net_salary_pkr"].value)

    if gross is not None and net is not None:
        expected_net = q2(gross - tax149 - other_ded)
        if abs(expected_net - net) > Decimal("2.00"):
            issues.append(
                f"Salary arithmetic mismatch: Gross ({gross:,.2f}) - Tax ({tax149:,.2f}) - Other ({other_ded:,.2f}) "
                f"= PKR {expected_net:,.2f}, but Net Salary states PKR {net:,.2f}."
            )

    confs = [f.confidence for f in fields.values() if f.value is not None]
    overall = round(sum(confs) / len(confs), 4) if confs else 0.0
    if issues:
        overall = round(max(0.1, overall * 0.75), 4)

    suggested = None
    if gross is not None and gross > ZERO:
        suggested = {
            "tx_date": "2026-11-28",
            "bank_or_wallet": "Payroll Bank",
            "raw_narration": f"SALARY SLIP {fields['employer_name'].value or 'EMPLOYER'} SEC 149",
            "amount_pkr": float(gross),
            "direction": "CREDIT",
            "category": "SALARY",
            "tax_section": "149",
            "wht_amount_pkr": float(tax149),
            "sbp_purpose_code": None,
        }

    return DocumentExtractionResult(
        detected_doc_type="SALARY_SLIP",
        fields=fields,
        overall_confidence=overall,
        arithmetic_valid=len(issues) == 0,
        arithmetic_issues=issues,
        suggested_transaction=suggested,
    )


def _extract_utility_or_telecom(ocr: OCRResult, doc_type: Literal["UTILITY_BILL", "TELECOM_BILL"]) -> DocumentExtractionResult:
    txt = ocr.full_text
    lines = ocr.lines
    base = ocr.mean_confidence

    if doc_type == "UTILITY_BILL":
        fields = {
            "provider": _match_field(lines, txt, "provider", (re.compile(r"\b(LESCO|K-?ELECTRIC|IESCO|MEPCO|GEPCO|FESCO|PESCO|SNGPL|SSGC)\b", re.I),), base, transform=lambda s: s.upper()),
            "consumer_reference": _match_field(lines, txt, "consumer_reference", (re.compile(r"(?:Reference\s*No\.?|Consumer\s*(?:No|ID)|Account\s*No)\s*[:#-]?\s*([A-Z0-9-]{6,22})", re.I),), base),
            "billing_month": _match_field(lines, txt, "billing_month", (re.compile(r"(?:Billing\s*Month|Bill\s*Month|Period)\s*[:#-]?\s*([A-Za-z]{3,9}[-\s]?\d{2,4}|\d{4}-\d{2})", re.I),), base),
            "due_date": _match_field(lines, txt, "due_date", (re.compile(rf"(?:Due\s*Date|Issue\s*Date)\s*[:#-]?\s*{_DATE_PAT}", re.I), re.compile(_DATE_PAT, re.I)), base, transform=_norm_date),
            "bill_amount_before_tax_pkr": _match_field(lines, txt, "bill_amount_before_tax_pkr", (re.compile(rf"(?:Cost\s*of\s*Electricity|Energy\s*Charges|Subtotal|Bill\s*Before\s*Tax)\s*[:=]?\s*{_AMT_PAT}", re.I),), base, transform=lambda s: str(_dec(s) or s)),
            "income_tax_235_pkr": _match_field(lines, txt, "income_tax_235_pkr", (re.compile(rf"(?:Income\s*Tax(?:\s*(?:u/s|Sec)\s*235)?|Adv\.?\s*Tax(?:\s*(?:u/s|Sec)\s*)?235|Advance\s*Tax\s*235)\s*[:=]?\s*{_AMT_PAT}", re.I),), base, transform=lambda s: str(_dec(s) or s)),
            "total_payable_pkr": _match_field(lines, txt, "total_payable_pkr", (re.compile(rf"(?:Payable\s*Within\s*Due\s*Date|Total\s*Payable|Total\s*Bill|Grand\s*Total)\s*[:=]?\s*{_AMT_PAT}", re.I),), base, transform=lambda s: str(_dec(s) or s)),
        }
        sub = _dec(fields["bill_amount_before_tax_pkr"].value)
        tax = _dec(fields["income_tax_235_pkr"].value)
        tot = _dec(fields["total_payable_pkr"].value)
        cat, sec, label = "UTILITY_BILL_235", "235", fields["provider"].value or "UTILITY"
        date_val = fields["due_date"].value
    else:
        fields = {
            "provider": _match_field(lines, txt, "provider", (re.compile(r"\b(PTCL|STORMFIBER|NAYATEL|TRANSWORLD|JAZZ|ZONG|UFONE|TELENOR)\b", re.I),), base, transform=lambda s: s.upper()),
            "billing_period": _match_field(lines, txt, "billing_period", (re.compile(r"(?:Billing\s*Period|Bill\s*Month|Date)[ \t]*[:#-]?[ \t]*([A-Za-z0-9 ,-]{4,24})", re.I), re.compile(_DATE_PAT, re.I)), base, transform=_norm_date),
            "service_charges_pkr": _match_field(lines, txt, "service_charges_pkr", (re.compile(rf"(?:Service\s*Charges|Line\s*Rent|Package\s*Charges|Subtotal)\s*[:=]?\s*{_AMT_PAT}", re.I),), base, transform=lambda s: str(_dec(s) or s)),
            "advance_tax_236_pkr": _match_field(lines, txt, "advance_tax_236_pkr", (re.compile(rf"(?:Adv(?:ance)?\.?\s*Tax(?:\s*(?:u/s|Sec)\s*236)?|WHT\s*236|Income\s*Tax\s*236)\s*[:=]?\s*{_AMT_PAT}", re.I),), base, transform=lambda s: str(_dec(s) or s)),
            "total_amount_pkr": _match_field(lines, txt, "total_amount_pkr", (re.compile(rf"(?:Total\s*Payable|Total\s*Amount|Amount\s*Payable|Grand\s*Total)\s*[:=]?\s*{_AMT_PAT}", re.I),), base, transform=lambda s: str(_dec(s) or s)),
        }
        sub = _dec(fields["service_charges_pkr"].value)
        tax = _dec(fields["advance_tax_236_pkr"].value)
        tot = _dec(fields["total_amount_pkr"].value)
        cat, sec, label = "TELECOM_BILL_236", "236", fields["provider"].value or "TELECOM"
        date_val = fields["billing_period"].value if fields["billing_period"].value and re.match(r"^\d{4}-\d{2}-\d{2}$", fields["billing_period"].value) else None

    issues: list[str] = []
    if tot is not None and tax is not None and tax > tot:
        issues.append(f"Withholding tax ({tax:,.2f}) exceeds total bill amount ({tot:,.2f}).")
    if sub is not None and tax is not None and tot is not None:
        if q2(sub + tax) > tot + Decimal("2.00"):
            issues.append(
                f"Bill arithmetic mismatch: Subtotal ({sub:,.2f}) + Sec {sec} Tax ({tax:,.2f}) "
                f"= PKR {q2(sub + tax):,.2f} exceeds Total Payable PKR {tot:,.2f}."
            )

    confs = [f.confidence for f in fields.values() if f.value is not None]
    overall = round(sum(confs) / len(confs), 4) if confs else 0.0
    if issues:
        overall = round(max(0.1, overall * 0.75), 4)

    suggested = None
    if tot is not None and tot > ZERO:
        suggested = {
            "tx_date": date_val or "2026-11-15",
            "bank_or_wallet": "1LINK",
            "raw_narration": f"BILL PMT {label} ADV TAX {sec}",
            "amount_pkr": float(tot),
            "direction": "DEBIT",
            "category": cat,
            "tax_section": sec,
            "wht_amount_pkr": float(tax or ZERO),
            "sbp_purpose_code": None,
        }

    return DocumentExtractionResult(
        detected_doc_type=doc_type,
        fields=fields,
        overall_confidence=overall,
        arithmetic_valid=len(issues) == 0,
        arithmetic_issues=issues,
        suggested_transaction=suggested,
    )


def _extract_receipt_or_credit_doc(
    ocr: OCRResult,
    doc_type: Literal["DONATION_RECEIPT", "VPS_STATEMENT", "RECEIPT", "UNKNOWN"],
) -> DocumentExtractionResult:
    txt = ocr.full_text
    lines = ocr.lines
    base = ocr.mean_confidence

    fields = {
        "vendor_or_institution": _match_field(lines, txt, "vendor_or_institution", (re.compile(r"(?:Institution|Vendor|Merchant|Fund|NPO|Payee)\s*[:#-]?\s*([A-Za-z0-9 &.,()-]{3,60})", re.I), re.compile(r"^([A-Za-z0-9 &.,()-]{4,50})$", re.M)), base),
        "receipt_date": _match_field(lines, txt, "receipt_date", (re.compile(rf"(?:Date|Dated)\s*[:#-]?\s*{_DATE_PAT}", re.I), re.compile(_DATE_PAT, re.I)), base, transform=_norm_date),
        "subtotal_pkr": _match_field(lines, txt, "subtotal_pkr", (re.compile(rf"(?:Subtotal|Amount\s*Excl\.?\s*Tax|Contribution)\s*[:=]?\s*{_AMT_PAT}", re.I),), base, transform=lambda s: str(_dec(s) or s)),
        "tax_pkr": _match_field(lines, txt, "tax_pkr", (re.compile(rf"(?:Tax|GST|WHT)\s*[:=]?\s*{_AMT_PAT}", re.I),), base, transform=lambda s: str(_dec(s) or s)),
        "total_pkr": _match_field(lines, txt, "total_pkr", (re.compile(rf"(?:Total\s*Paid|Total\s*Amount|Grand\s*Total|Total|Amount)\s*[:=]?\s*{_AMT_PAT}", re.I),), base, transform=lambda s: str(_dec(s) or s)),
    }

    issues: list[str] = []
    sub = _dec(fields["subtotal_pkr"].value)
    tax = _dec(fields["tax_pkr"].value)
    tot = _dec(fields["total_pkr"].value)
    if sub is not None and tax is not None and tot is not None:
        expected = q2(sub + tax)
        if abs(expected - tot) > Decimal("2.00"):
            issues.append(
                f"Receipt arithmetic mismatch: Subtotal ({sub:,.2f}) + Tax ({tax:,.2f}) "
                f"= PKR {expected:,.2f}, but Total states PKR {tot:,.2f}."
            )

    confs = [f.confidence for f in fields.values() if f.value is not None]
    overall = round(sum(confs) / len(confs), 4) if confs else round(base, 4)
    if issues:
        overall = round(max(0.1, overall * 0.75), 4)

    if doc_type == "DONATION_RECEIPT":
        cat, sec = "CHARITABLE_DONATION_61", "61"
    elif doc_type == "VPS_STATEMENT":
        cat, sec = "VPS_PENSION_63", "63"
    else:
        cat, sec = "BUSINESS_EXPENSE", "DEDUCTIBLE_18"

    suggested = None
    if tot is not None and tot > ZERO:
        inst = fields["vendor_or_institution"].value or doc_type
        suggested = {
            "tx_date": fields["receipt_date"].value or "2026-11-15",
            "bank_or_wallet": "Bank/Card",
            "raw_narration": f"{doc_type} {inst} SEC {sec}",
            "amount_pkr": float(tot),
            "direction": "DEBIT",
            "category": cat,
            "tax_section": sec,
            "wht_amount_pkr": 0.0,
            "sbp_purpose_code": None,
        }

    return DocumentExtractionResult(
        detected_doc_type=doc_type,
        fields=fields,
        overall_confidence=overall,
        arithmetic_valid=len(issues) == 0,
        arithmetic_issues=issues,
        suggested_transaction=suggested,
    )


def extract_structured_document(
    ocr: OCRResult,
    *,
    filename: str = "",
    requested_type: str = "AUTO",
) -> DocumentExtractionResult:
    doc_type = detect_doc_type(ocr.full_text, filename=filename, requested_type=requested_type)
    if doc_type == "PRC":
        return _extract_prc(ocr)
    if doc_type == "SALARY_SLIP":
        return _extract_salary_slip(ocr)
    if doc_type in {"UTILITY_BILL", "TELECOM_BILL"}:
        return _extract_utility_or_telecom(ocr, doc_type)
    return _extract_receipt_or_credit_doc(
        ocr,
        doc_type if doc_type in {"DONATION_RECEIPT", "VPS_STATEMENT", "RECEIPT"} else "UNKNOWN",
    )
