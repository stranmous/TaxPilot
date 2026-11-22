from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Document, Transaction, User
from app.db.session import get_db
from app.doc_ai.bank_csv_parser import parse_bank_csv
from app.doc_ai.duplicates import DuplicateCheckResult, check_duplicate_document
from app.doc_ai.extractors import detect_doc_type, extract_structured_document
from app.doc_ai.ocr_engine import extract_text_from_bytes
from app.doc_ai.vault import delete_encrypted_blob, load_encrypted_blob, store_encrypted_blob
from app.ml.classifier_runtime import CATEGORY_TO_TAX_SECTION, TxClassifyInput, classify_transactions
from app.security.audit_chain import append_audit_event
from app.security.auth import get_current_user
from app.security.crypto import sha256_bytes
from app.tax_engine.calculator import ZERO, q2
from app.tax_engine.rules import RULES_BY_TAX_YEAR

router = APIRouter(prefix="/documents", tags=["documents"])


class DocumentOut(BaseModel):
    id: str
    tax_year: int
    doc_type: str
    original_filename: str
    mime_type: str
    sha256_hash: str
    ocr_status: str
    overall_confidence: float | None
    extracted_json: dict[str, Any] | None
    arithmetic_valid: bool
    arithmetic_issues: list[str]
    is_duplicate_of: str | None
    duplicate_info: DuplicateCheckResult | None = None
    transactions_created: int = 0
    created_at: datetime


def _sanitize_filename(raw_name: str | None) -> str:
    base = Path((raw_name or "upload.bin").replace("\\", "/")).name
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "_", base).strip(" .")
    if not cleaned:
        cleaned = "upload.bin"
    return cleaned[:180]


def _serialize_doc(doc: Document, *, tx_created: int = 0) -> DocumentOut:
    ext_json = doc.extracted_json or {}
    dup_raw = ext_json.get("duplicate_check")
    dup_info = DuplicateCheckResult(**dup_raw) if isinstance(dup_raw, dict) else None
    return DocumentOut(
        id=doc.id,
        tax_year=doc.tax_year,
        doc_type=doc.doc_type,
        original_filename=doc.original_filename,
        mime_type=doc.mime_type,
        sha256_hash=doc.sha256_hash,
        ocr_status=doc.ocr_status,
        overall_confidence=float(doc.overall_confidence) if doc.overall_confidence is not None else None,
        extracted_json=doc.extracted_json,
        arithmetic_valid=doc.arithmetic_valid,
        arithmetic_issues=list(doc.arithmetic_issues_json or []),
        is_duplicate_of=doc.is_duplicate_of,
        duplicate_info=dup_info,
        transactions_created=tx_created,
        created_at=doc.created_at,
    )


@router.post("/upload", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    tax_year: int = Form(2027),
    doc_type: str = Form("AUTO"),
    bank_or_wallet: str = Form("Unknown"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentOut:
    if tax_year not in RULES_BY_TAX_YEAR:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported tax year {tax_year}. Supported: {sorted(RULES_BY_TAX_YEAR)}.",
        )

    settings = get_settings()
    max_bytes = max(1, settings.max_upload_size_mb) * 1024 * 1024
    raw_bytes = await file.read(max_bytes + 1)
    if not raw_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")
    if len(raw_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {settings.max_upload_size_mb} MB.",
        )

    safe_name = _sanitize_filename(file.filename)
    mime = (file.content_type or "application/octet-stream").split(";")[0].strip()[:120]

    try:
        ocr = extract_text_from_bytes(raw_bytes, safe_name, mime)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    sha256_hex = sha256_bytes(raw_bytes)
    resolved_type = detect_doc_type(ocr.full_text, filename=safe_name, requested_type=doc_type)

    tx_to_create: list[Transaction] = []
    arithmetic_valid = True
    arithmetic_issues: list[str] = []
    overall_conf = Decimal(str(round(ocr.mean_confidence, 4)))
    extracted_payload: dict[str, Any] = {}
    doc_id = str(uuid.uuid4())

    if resolved_type == "BANK_CSV" or ocr.method == "CSV_TEXT":
        resolved_type = "BANK_CSV"
        try:
            csv_res = parse_bank_csv(ocr.full_text, default_bank=bank_or_wallet, filename=safe_name)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        arithmetic_valid = csv_res.arithmetic_valid
        arithmetic_issues = list(csv_res.arithmetic_issues)
        dup = check_duplicate_document(
            db,
            user_id=current_user.id,
            tax_year=tax_year,
            doc_type="BANK_CSV",
            sha256_hash=sha256_hex,
            extracted_json=None,
        )
        extracted_payload = {
            "ocr_method": ocr.method,
            "detected_bank": csv_res.detected_bank,
            "parsed_row_count": len(csv_res.transactions),
            "skipped_rows": csv_res.skipped_rows,
            "duplicate_check": dup.model_dump(mode="json"),
        }
        overall_conf = Decimal("1.0000") if arithmetic_valid else Decimal("0.7500")
        ocr_status = "DUPLICATE" if dup.is_duplicate else ("VERIFIED" if arithmetic_valid else "NEEDS_REVIEW")

        if not dup.is_duplicate and csv_res.transactions:
            clf_inputs = [
                TxClassifyInput(
                    raw_narration=t.raw_narration,
                    amount_pkr=float(t.amount_pkr),
                    direction=t.direction,
                    tx_date=t.tx_date.isoformat(),
                    bank_or_wallet=t.bank_or_wallet,
                )
                for t in csv_res.transactions
            ]
            preds = classify_transactions(clf_inputs)
            for parsed_tx, pred in zip(csv_res.transactions, preds, strict=True):
                tx_to_create.append(
                    Transaction(
                        user_id=current_user.id,
                        tax_year=tax_year,
                        source_doc_id=doc_id,
                        tx_date=parsed_tx.tx_date,
                        bank_or_wallet=parsed_tx.bank_or_wallet,
                        raw_narration=parsed_tx.raw_narration,
                        amount_pkr=parsed_tx.amount_pkr,
                        direction=parsed_tx.direction,
                        predicted_category=pred.predicted_category,
                        prediction_confidence=Decimal(str(round(pred.confidence, 4))),
                        tax_section=pred.suggested_tax_section,
                        wht_amount_pkr=parsed_tx.wht_amount_pkr,
                        sbp_purpose_code=parsed_tx.sbp_purpose_code,
                    )
                )
    else:
        ext = extract_structured_document(ocr, filename=safe_name, requested_type=resolved_type)
        resolved_type = ext.detected_doc_type
        arithmetic_valid = ext.arithmetic_valid
        arithmetic_issues = list(ext.arithmetic_issues)
        overall_conf = Decimal(str(round(ext.overall_confidence, 4)))
        extracted_payload = {
            "ocr_method": ocr.method,
            "page_count": ocr.page_count,
            "ocr_mean_confidence": ocr.mean_confidence,
            "fields": {k: v.model_dump(mode="json") for k, v in ext.fields.items()},
            "statutory_warnings": ext.statutory_warnings,
            "suggested_transaction": ext.suggested_transaction,
        }
        dup = check_duplicate_document(
            db,
            user_id=current_user.id,
            tax_year=tax_year,
            doc_type=resolved_type,
            sha256_hash=sha256_hex,
            extracted_json=extracted_payload,
        )
        extracted_payload["duplicate_check"] = dup.model_dump(mode="json")
        if dup.is_duplicate:
            ocr_status = "DUPLICATE"
        elif ext.overall_confidence < 0.72 or not arithmetic_valid or bool(ext.statutory_warnings):
            ocr_status = "NEEDS_REVIEW"
        else:
            ocr_status = "VERIFIED"

        if not dup.is_duplicate and ext.suggested_transaction:
            st = ext.suggested_transaction
            try:
                tx_d = date.fromisoformat(str(st["tx_date"])[:10])
            except ValueError:
                tx_d = date(tax_year - 1, 11, 15)
            cat = str(st["category"])
            amt_dec = q2(Decimal(str(st["amount_pkr"])))
            if amt_dec > ZERO:
                tx_to_create.append(
                    Transaction(
                        user_id=current_user.id,
                        tax_year=tax_year,
                        source_doc_id=doc_id,
                        tx_date=tx_d,
                        bank_or_wallet=str(st["bank_or_wallet"]),
                        raw_narration=str(st["raw_narration"]),
                        amount_pkr=amt_dec,
                        direction=str(st["direction"]),
                        predicted_category=cat,
                        prediction_confidence=overall_conf,
                        tax_section=str(st.get("tax_section") or CATEGORY_TO_TAX_SECTION.get(cat, "NONE")),
                        wht_amount_pkr=q2(Decimal(str(st.get("wht_amount_pkr", 0)))),
                        sbp_purpose_code=st.get("sbp_purpose_code"),
                        linked_prc_doc_id=doc_id if resolved_type == "PRC" else None,
                    )
                )

    rel_blob_path = store_encrypted_blob(current_user.id, doc_id, raw_bytes)
    doc = Document(
        id=doc_id,
        user_id=current_user.id,
        tax_year=tax_year,
        doc_type=resolved_type,
        original_filename=safe_name,
        mime_type=mime,
        sha256_hash=sha256_hex,
        encrypted_blob_path=rel_blob_path,
        ocr_status=ocr_status,
        overall_confidence=overall_conf,
        extracted_json=extracted_payload,
        arithmetic_valid=arithmetic_valid,
        arithmetic_issues_json=arithmetic_issues,
        is_duplicate_of=dup.duplicate_of_doc_id if dup.is_duplicate else None,
    )

    try:
        db.add(doc)
        if tx_to_create:
            db.add_all(tx_to_create)
        db.commit()
        db.refresh(doc)
    except Exception:
        db.rollback()
        delete_encrypted_blob(rel_blob_path)
        raise

    append_audit_event(
        db,
        user_id=current_user.id,
        action="DOCUMENT_UPLOADED",
        resource_type="document",
        resource_id=doc.id,
        payload={
            "tax_year": tax_year,
            "doc_type": resolved_type,
            "sha256_prefix": sha256_hex[:12],
            "ocr_method": ocr.method,
            "arithmetic_valid": arithmetic_valid,
            "is_duplicate": dup.is_duplicate,
            "tx_created_count": len(tx_to_create),
        },
    )
    return _serialize_doc(doc, tx_created=len(tx_to_create))


@router.get("", response_model=list[DocumentOut])
@router.get("/", response_model=list[DocumentOut], include_in_schema=False)
def list_documents(
    tax_year: int | None = Query(default=None),
    doc_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentOut]:
    stmt = select(Document).where(Document.user_id == current_user.id)
    if tax_year is not None:
        stmt = stmt.where(Document.tax_year == tax_year)
    if doc_type is not None:
        stmt = stmt.where(Document.doc_type == doc_type.strip().upper())
    rows = db.execute(stmt.order_by(Document.created_at.desc()).limit(limit).offset(offset)).scalars().all()
    return [_serialize_doc(r) for r in rows]


@router.get("/{doc_id}", response_model=DocumentOut)
def get_document(
    doc_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentOut:
    doc = db.execute(
        select(Document).where(Document.id == doc_id, Document.user_id == current_user.id)
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    return _serialize_doc(doc)


@router.get("/{doc_id}/download")
def download_document(
    doc_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    doc = db.execute(
        select(Document).where(Document.id == doc_id, Document.user_id == current_user.id)
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    plain = load_encrypted_blob(current_user.id, doc.id, doc.encrypted_blob_path)
    safe_dl = _sanitize_filename(doc.original_filename).replace('"', "")
    return Response(
        content=plain,
        media_type=doc.mime_type,
        headers={"Content-Disposition": f'attachment; filename="{safe_dl}"'},
    )


@router.delete("/{doc_id}", status_code=status.HTTP_200_OK)
def delete_document(
    doc_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    doc = db.execute(
        select(Document).where(Document.id == doc_id, Document.user_id == current_user.id)
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    rel_path = doc.encrypted_blob_path
    doc_type_val = doc.doc_type
    db.execute(
        update(Transaction)
        .where(Transaction.linked_prc_doc_id == doc_id, Transaction.user_id == current_user.id)
        .values(linked_prc_doc_id=None)
    )
    db.execute(
        delete(Transaction)
        .where(Transaction.source_doc_id == doc_id, Transaction.user_id == current_user.id)
    )
    db.delete(doc)
    db.commit()
    delete_encrypted_blob(rel_path)

    append_audit_event(
        db,
        user_id=current_user.id,
        action="DOCUMENT_DELETED",
        resource_type="document",
        resource_id=doc_id,
        payload={"doc_type": doc_type_val},
    )
    return {"deleted": True, "id": doc_id}
