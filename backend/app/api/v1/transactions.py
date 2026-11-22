from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Document, Transaction, User
from app.db.session import get_db
from app.ml.classifier_runtime import CATEGORY_TO_TAX_SECTION, TxClassifyInput, classify_transactions
from app.security.audit_chain import append_audit_event
from app.security.auth import get_current_user
from app.tax_engine.calculator import ZERO, q2
from app.tax_engine.rules import RULES_BY_TAX_YEAR

router = APIRouter(prefix="/transactions", tags=["transactions"])

TaxCategoryLiteral = Literal[
    "SALARY",
    "IT_EXPORT_FX_154A",
    "CREATOR_INCOME_154B",
    "LOCAL_SERVICE_153",
    "PROFIT_ON_DEBT_151",
    "BUSINESS_EXPENSE",
    "PERSONAL_LIVING_EXPENSE",
    "UTILITY_BILL_235",
    "TELECOM_BILL_236",
    "CASH_WITHDRAWAL_231AB",
    "CHARITABLE_DONATION_61",
    "VPS_PENSION_63",
]


class TransactionCreate(BaseModel):
    tax_year: Literal[2026, 2027] = 2027
    tx_date: date
    bank_or_wallet: str = Field(min_length=1, max_length=80)
    raw_narration: str = Field(min_length=1, max_length=1000)
    amount_pkr: Decimal = Field(gt=ZERO)
    direction: Literal["CREDIT", "DEBIT"]
    user_confirmed_category: TaxCategoryLiteral | None = None
    wht_amount_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    sbp_purpose_code: str | None = Field(default=None, max_length=16)

    @field_validator("direction", mode="before")
    @classmethod
    def _norm_dir(cls, v: Any) -> Any:
        return v.strip().upper() if isinstance(v, str) else v


class TransactionPatch(BaseModel):
    user_confirmed_category: TaxCategoryLiteral | None = None
    tax_section: str | None = Field(default=None, max_length=24)
    wht_amount_pkr: Decimal | None = Field(default=None, ge=ZERO)
    sbp_purpose_code: str | None = Field(default=None, max_length=16)
    linked_prc_doc_id: str | None = Field(default=None, max_length=36)


class TransactionOut(BaseModel):
    id: str
    tax_year: int
    source_doc_id: str | None
    tx_date: date
    bank_or_wallet: str
    raw_narration: str
    amount_pkr: Decimal
    direction: str
    predicted_category: str | None
    prediction_confidence: float | None
    user_confirmed_category: str | None
    effective_category: str | None
    needs_review: bool
    tax_section: str
    wht_amount_pkr: Decimal
    sbp_purpose_code: str | None
    linked_prc_doc_id: str | None
    created_at: datetime


class TransactionSummaryOut(BaseModel):
    tax_year: int
    total_transactions: int
    needs_review_count: int
    total_credits_pkr: Decimal
    total_debits_pkr: Decimal
    total_wht_recorded_pkr: Decimal
    bank_inferred_personal_expense_floor_pkr: Decimal
    unmatched_fx_export_count: int
    sbp_9471_warning_count: int
    category_totals_pkr: dict[str, Decimal]


def _serialize_tx(tx: Transaction) -> TransactionOut:
    conf = float(tx.prediction_confidence) if tx.prediction_confidence is not None else None
    eff = tx.user_confirmed_category or tx.predicted_category
    needs_rev = tx.user_confirmed_category is None and (conf is None or conf < 0.72)
    return TransactionOut(
        id=tx.id,
        tax_year=tx.tax_year,
        source_doc_id=tx.source_doc_id,
        tx_date=tx.tx_date,
        bank_or_wallet=tx.bank_or_wallet,
        raw_narration=tx.raw_narration,
        amount_pkr=tx.amount_pkr,
        direction=tx.direction,
        predicted_category=tx.predicted_category,
        prediction_confidence=conf,
        user_confirmed_category=tx.user_confirmed_category,
        effective_category=eff,
        needs_review=needs_rev,
        tax_section=tx.tax_section,
        wht_amount_pkr=tx.wht_amount_pkr,
        sbp_purpose_code=tx.sbp_purpose_code,
        linked_prc_doc_id=tx.linked_prc_doc_id,
        created_at=tx.created_at,
    )


@router.get("", response_model=list[TransactionOut])
@router.get("/", response_model=list[TransactionOut], include_in_schema=False)
def list_transactions(
    tax_year: int | None = Query(default=None),
    category: str | None = Query(default=None),
    direction: Literal["CREDIT", "DEBIT"] | None = Query(default=None),
    needs_review_only: bool = Query(default=False),
    search: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TransactionOut]:
    stmt = select(Transaction).where(Transaction.user_id == current_user.id)
    if tax_year is not None:
        stmt = stmt.where(Transaction.tax_year == tax_year)
    if direction is not None:
        stmt = stmt.where(Transaction.direction == direction)
    if search and search.strip():
        stmt = stmt.where(Transaction.raw_narration.ilike(f"%{search.strip()}%"))

    rows = db.execute(stmt.order_by(Transaction.tx_date.desc(), Transaction.created_at.desc())).scalars().all()
    items = [_serialize_tx(r) for r in rows]
    if category and category.strip():
        cat_u = category.strip().upper()
        items = [it for it in items if it.effective_category == cat_u]
    if needs_review_only:
        items = [it for it in items if it.needs_review]
    return items[offset: offset + limit]


@router.post("", response_model=TransactionOut, status_code=status.HTTP_201_CREATED)
@router.post("/", response_model=TransactionOut, status_code=status.HTTP_201_CREATED, include_in_schema=False)
def create_transaction(
    payload: TransactionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TransactionOut:
    pred = classify_transactions([
        TxClassifyInput(
            raw_narration=payload.raw_narration,
            amount_pkr=float(payload.amount_pkr),
            direction=payload.direction,
            tx_date=payload.tx_date.isoformat(),
            bank_or_wallet=payload.bank_or_wallet,
        )
    ])[0]

    confirmed = payload.user_confirmed_category
    eff_cat = confirmed or pred.predicted_category
    tx = Transaction(
        user_id=current_user.id,
        tax_year=payload.tax_year,
        tx_date=payload.tx_date,
        bank_or_wallet=payload.bank_or_wallet.strip(),
        raw_narration=payload.raw_narration.strip(),
        amount_pkr=q2(payload.amount_pkr),
        direction=payload.direction,
        predicted_category=pred.predicted_category,
        prediction_confidence=Decimal(str(round(pred.confidence, 4))),
        user_confirmed_category=confirmed,
        tax_section=CATEGORY_TO_TAX_SECTION.get(eff_cat, "NONE"),
        wht_amount_pkr=q2(payload.wht_amount_pkr),
        sbp_purpose_code=payload.sbp_purpose_code,
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)

    append_audit_event(
        db,
        user_id=current_user.id,
        action="TX_CREATED",
        resource_type="transaction",
        resource_id=tx.id,
        payload={"tax_year": payload.tax_year, "category": eff_cat, "direction": payload.direction},
    )
    return _serialize_tx(tx)


@router.patch("/{tx_id}", response_model=TransactionOut)
def update_transaction(
    tx_id: str,
    payload: TransactionPatch,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TransactionOut:
    tx = db.execute(
        select(Transaction).where(Transaction.id == tx_id, Transaction.user_id == current_user.id)
    ).scalar_one_or_none()
    if tx is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found.")

    if payload.linked_prc_doc_id is not None:
        prc_doc = db.execute(
            select(Document).where(Document.id == payload.linked_prc_doc_id, Document.user_id == current_user.id)
        ).scalar_one_or_none()
        if prc_doc is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Linked PRC document not found.")
        tx.linked_prc_doc_id = prc_doc.id

    if payload.user_confirmed_category is not None:
        tx.user_confirmed_category = payload.user_confirmed_category
        if payload.tax_section is None:
            tx.tax_section = CATEGORY_TO_TAX_SECTION.get(payload.user_confirmed_category, "NONE")
    if payload.tax_section is not None:
        tx.tax_section = payload.tax_section.strip().upper()
    if payload.wht_amount_pkr is not None:
        tx.wht_amount_pkr = q2(payload.wht_amount_pkr)
    if payload.sbp_purpose_code is not None:
        tx.sbp_purpose_code = payload.sbp_purpose_code.strip() or None

    db.commit()
    db.refresh(tx)

    append_audit_event(
        db,
        user_id=current_user.id,
        action="TX_UPDATED",
        resource_type="transaction",
        resource_id=tx.id,
        payload={
            "effective_category": tx.user_confirmed_category or tx.predicted_category,
            "tax_section": tx.tax_section,
        },
    )
    return _serialize_tx(tx)


@router.get("/summary", response_model=TransactionSummaryOut)
def summarize_transactions(
    tax_year: int = Query(default=2027),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TransactionSummaryOut:
    if tax_year not in RULES_BY_TAX_YEAR:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported tax year {tax_year}. Supported: {sorted(RULES_BY_TAX_YEAR)}.",
        )

    rows = (
        db.execute(
            select(Transaction).where(Transaction.user_id == current_user.id, Transaction.tax_year == tax_year)
        )
        .scalars()
        .all()
    )

    cat_totals: dict[str, Decimal] = {}
    total_cr = ZERO
    total_dr = ZERO
    total_wht = ZERO
    personal_floor = ZERO
    unmatched_fx = 0
    sbp_9471 = 0
    needs_review = 0

    for tx in rows:
        ser = _serialize_tx(tx)
        eff = ser.effective_category or "UNKNOWN"
        cat_totals[eff] = q2(cat_totals.get(eff, ZERO) + tx.amount_pkr)
        if tx.direction == "CREDIT":
            total_cr = q2(total_cr + tx.amount_pkr)
        else:
            total_dr = q2(total_dr + tx.amount_pkr)
        total_wht = q2(total_wht + tx.wht_amount_pkr)
        if eff in {"PERSONAL_LIVING_EXPENSE", "UTILITY_BILL_235", "TELECOM_BILL_236"}:
            personal_floor = q2(personal_floor + tx.amount_pkr)
        if eff == "IT_EXPORT_FX_154A" and not tx.linked_prc_doc_id:
            unmatched_fx += 1
        if tx.sbp_purpose_code == "9471":
            sbp_9471 += 1
        if ser.needs_review:
            needs_review += 1

    return TransactionSummaryOut(
        tax_year=tax_year,
        total_transactions=len(rows),
        needs_review_count=needs_review,
        total_credits_pkr=total_cr,
        total_debits_pkr=total_dr,
        total_wht_recorded_pkr=total_wht,
        bank_inferred_personal_expense_floor_pkr=personal_floor,
        unmatched_fx_export_count=unmatched_fx,
        sbp_9471_warning_count=sbp_9471,
        category_totals_pkr=cat_totals,
    )
