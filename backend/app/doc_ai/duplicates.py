from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Document


class DuplicateCheckResult(BaseModel):
    is_duplicate: bool
    duplicate_of_doc_id: str | None = None
    match_type: Literal["NONE", "EXACT_SHA256", "FUZZY_CONTENT"] = "NONE"
    reason: str | None = None


def _get_field_val(extracted_json: dict[str, Any] | None, key: str) -> str | None:
    if not extracted_json:
        return None
    fields = extracted_json.get("fields") or {}
    item = fields.get(key)
    if isinstance(item, dict):
        val = item.get("value")
        return str(val).strip() if val is not None else None
    return None


def _extract_primary_amount(doc_type: str, extracted_json: dict[str, Any] | None) -> Decimal | None:
    keys_by_type = {
        "PRC": ("pkr_amount", "foreign_amount"),
        "SALARY_SLIP": ("gross_salary_pkr", "net_salary_pkr"),
        "UTILITY_BILL": ("total_payable_pkr",),
        "TELECOM_BILL": ("total_amount_pkr",),
        "DONATION_RECEIPT": ("total_pkr", "subtotal_pkr"),
        "VPS_STATEMENT": ("total_pkr", "subtotal_pkr"),
        "RECEIPT": ("total_pkr",),
    }
    for k in keys_by_type.get(doc_type, ("total_pkr", "pkr_amount")):
        raw = _get_field_val(extracted_json, k)
        if raw:
            try:
                return Decimal(raw.replace(",", ""))
            except InvalidOperation:
                continue
    return None


def _extract_primary_date(extracted_json: dict[str, Any] | None) -> date | None:
    for k in ("issue_date", "due_date", "receipt_date", "billing_period", "pay_period"):
        raw = _get_field_val(extracted_json, k)
        if raw:
            try:
                return date.fromisoformat(raw[:10])
            except ValueError:
                continue
    return None


def _extract_primary_entity(extracted_json: dict[str, Any] | None) -> str:
    for k in ("bank_name", "employer_name", "provider", "vendor_or_institution"):
        raw = _get_field_val(extracted_json, k)
        if raw:
            return raw.lower().strip()
    return ""


def check_duplicate_document(
    db: Session,
    *,
    user_id: str,
    tax_year: int,
    doc_type: str,
    sha256_hash: str,
    extracted_json: dict[str, Any] | None,
) -> DuplicateCheckResult:
    """Detects exact SHA-256 byte duplicates and fuzzy re-photographed/re-exported duplicates."""
    exact = (
        db.execute(
            select(Document)
            .where(Document.user_id == user_id, Document.sha256_hash == sha256_hash)
            .order_by(Document.created_at.asc())
            .limit(1)
        )
        .scalar_one_or_none()
    )
    if exact is not None:
        return DuplicateCheckResult(
            is_duplicate=True,
            duplicate_of_doc_id=exact.id,
            match_type="EXACT_SHA256",
            reason=f"Exact SHA-256 file duplicate of '{exact.original_filename}'.",
        )

    candidates = (
        db.execute(
            select(Document).where(
                Document.user_id == user_id,
                Document.tax_year == tax_year,
                Document.doc_type == doc_type,
                Document.is_duplicate_of.is_(None),
            )
        )
        .scalars()
        .all()
    )
    if not candidates or not extracted_json:
        return DuplicateCheckResult(is_duplicate=False)

    new_prc = _get_field_val(extracted_json, "prc_number")
    new_ref = _get_field_val(extracted_json, "consumer_reference")
    new_month = _get_field_val(extracted_json, "billing_month")
    new_amt = _extract_primary_amount(doc_type, extracted_json)
    new_dt = _extract_primary_date(extracted_json)
    new_ent = _extract_primary_entity(extracted_json)

    for cand in candidates:
        cjson = cand.extracted_json
        if new_prc and _get_field_val(cjson, "prc_number") == new_prc:
            return DuplicateCheckResult(
                is_duplicate=True,
                duplicate_of_doc_id=cand.id,
                match_type="FUZZY_CONTENT",
                reason=f"Matching PRC reference '{new_prc}' already uploaded in '{cand.original_filename}'.",
            )
        if new_ref and new_month and _get_field_val(cjson, "consumer_reference") == new_ref and _get_field_val(cjson, "billing_month") == new_month:
            return DuplicateCheckResult(
                is_duplicate=True,
                duplicate_of_doc_id=cand.id,
                match_type="FUZZY_CONTENT",
                reason=f"Matching consumer ref '{new_ref}' for month '{new_month}' already exists.",
            )

        cand_amt = _extract_primary_amount(doc_type, cjson)
        if new_amt is not None and cand_amt is not None and abs(new_amt - cand_amt) <= Decimal("1.00"):
            cand_dt = _extract_primary_date(cjson)
            date_close = True
            if new_dt is not None and cand_dt is not None:
                date_close = abs((new_dt - cand_dt).days) <= 2
            cand_ent = _extract_primary_entity(cjson)
            ent_sim = 1.0 if (not new_ent or not cand_ent) else SequenceMatcher(None, new_ent, cand_ent).ratio()
            if date_close and ent_sim >= 0.78:
                return DuplicateCheckResult(
                    is_duplicate=True,
                    duplicate_of_doc_id=cand.id,
                    match_type="FUZZY_CONTENT",
                    reason=(
                        f"Likely re-scan/re-upload of '{cand.original_filename}': "
                        f"same amount PKR {new_amt:,.2f} and matching issuer/date."
                    ),
                )

    return DuplicateCheckResult(is_duplicate=False)
