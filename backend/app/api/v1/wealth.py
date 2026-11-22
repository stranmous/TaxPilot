from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db.models import User, WealthItem
from app.db.session import get_db
from app.exports.packager import assemble_tax_input, assemble_wealth_input
from app.security.audit_chain import append_audit_event
from app.security.auth import get_current_user
from app.tax_engine.calculator import calculate_tax
from app.tax_engine.wealth_solver import (
    WealthReconciliationInput,
    WealthReconciliationResult,
    reconcile_wealth,
)

router = APIRouter(prefix="/wealth", tags=["wealth"])


@router.post("/reconcile", response_model=WealthReconciliationResult)
def reconcile_wealth_endpoint(
    payload: WealthReconciliationInput,
    persist: bool = Query(default=True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WealthReconciliationResult:
    try:
        result = reconcile_wealth(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if persist:
        db.execute(
            delete(WealthItem).where(
                WealthItem.user_id == current_user.id,
                WealthItem.tax_year == payload.tax_year,
                WealthItem.source == "RECONCILE_SNAPSHOT",
            )
        )
        snapshot_rows = [
            WealthItem(
                user_id=current_user.id,
                tax_year=payload.tax_year,
                iris_code="7049",
                item_type="INFLOW",
                label="Total Inflows (Sec 116)",
                amount_pkr=result.total_inflows_7049_pkr,
                source="RECONCILE_SNAPSHOT",
            ),
            WealthItem(
                user_id=current_user.id,
                tax_year=payload.tax_year,
                iris_code="7089",
                item_type="DECLARED_EXPENSE",
                label="Personal Expenses (Annex-F)",
                amount_pkr=result.declared_personal_expenses_7089_pkr,
                source="RECONCILE_SNAPSHOT",
            ),
            WealthItem(
                user_id=current_user.id,
                tax_year=payload.tax_year,
                iris_code="7090",
                item_type="CLOSING_ASSET",
                label="Closing Net Wealth",
                amount_pkr=result.closing_net_wealth_pkr,
                source="RECONCILE_SNAPSHOT",
            ),
        ]
        db.add_all(snapshot_rows)
        db.commit()

        append_audit_event(
            db,
            user_id=current_user.id,
            action="WEALTH_RECONCILED",
            resource_type="wealth_statement",
            resource_id=str(payload.tax_year),
            payload={
                "unreconciled_amount_pkr": str(result.unreconciled_amount_pkr),
                "expense_underdeclaration_flag": result.expense_underdeclaration_flag,
                "stress_tested_status": result.stress_tested_status,
            },
        )

    return result


class WealthSummaryResponse(BaseModel):
    tax_year: int
    wealth_input: WealthReconciliationInput
    wealth_result: WealthReconciliationResult
    items: list[dict[str, Any]]


@router.get("/summary", response_model=WealthSummaryResponse)
def get_wealth_summary(
    tax_year: int = Query(default=2027),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WealthSummaryResponse:
    try:
        tax_in = assemble_tax_input(db, user=current_user, tax_year=tax_year)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    tax_res = calculate_tax(tax_in)
    wealth_in, items = assemble_wealth_input(
        db,
        user=current_user,
        tax_year=tax_year,
        tax_result=tax_res,
    )
    wealth_res = reconcile_wealth(wealth_in)
    return WealthSummaryResponse(
        tax_year=tax_year,
        wealth_input=wealth_in,
        wealth_result=wealth_res,
        items=items,
    )
