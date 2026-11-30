from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import TaxComputation, TaxProfile, User
from app.db.session import get_db
from app.exports.packager import assemble_tax_input
from app.security.audit_chain import append_audit_event
from app.security.auth import get_current_user
from app.tax_engine.calculator import TaxComputationInput, TaxComputationResult, calculate_tax
from app.tax_engine.iris_mapper import IrisReturnMapping, build_iris_mapping
from app.tax_engine.rules import RULES_BY_TAX_YEAR, get_rules_for_tax_year
from app.tax_engine.simulator import SimulationBatchResult, SimulationParams, run_simulations
from app.tax_engine.wealth_solver import WealthReconciliationInput, reconcile_wealth

router = APIRouter(prefix="/tax", tags=["tax"])


class SimulationRequest(BaseModel):
    baseline_input: TaxComputationInput
    params: SimulationParams | None = None


class IrisMapRequest(BaseModel):
    tax_input: TaxComputationInput
    wealth_input: WealthReconciliationInput | None = None


@router.get("/rules/{tax_year}")
def get_tax_rules(tax_year: int) -> dict:
    try:
        rules = get_rules_for_tax_year(tax_year)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return rules.to_dict()


@router.post("/calculate", response_model=TaxComputationResult)
def calculate_tax_endpoint(
    payload: TaxComputationInput,
    persist: bool = Query(default=True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TaxComputationResult:
    try:
        result = calculate_tax(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if persist:
        profile = db.execute(
            select(TaxProfile).where(
                TaxProfile.user_id == current_user.id,
                TaxProfile.tax_year == payload.tax_year,
            )
        ).scalar_one_or_none()
        if profile is not None:
            profile.is_atl_filer = payload.is_atl_filer
            profile.is_pseb_registered = payload.is_pseb_registered
            profile.opt_out_154a_ftr = payload.opt_out_154a_ftr
            profile.is_resident = payload.is_resident
            profile.sales_tax_compliant_flag = payload.sales_tax_compliant_flag

        record = TaxComputation(
            user_id=current_user.id,
            tax_year=payload.tax_year,
            rule_version=result.rule_version,
            input_snapshot_json=payload.model_dump(mode="json"),
            result_json=result.model_dump(mode="json", exclude={"trace"}),
            trace_json=[t.model_dump(mode="json") for t in result.trace],
        )
        db.add(record)
        db.commit()
        db.refresh(record)

        append_audit_event(
            db,
            user_id=current_user.id,
            action="TAX_CALCULATED",
            resource_type="tax_computation",
            resource_id=record.id,
            payload={
                "tax_year": payload.tax_year,
                "rule_version": result.rule_version,
                "total_tax_chargeable_pkr": str(result.total_tax_chargeable_pkr),
            },
        )

    return result


@router.post("/simulate", response_model=SimulationBatchResult)
def simulate_tax_endpoint(
    payload: SimulationRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SimulationBatchResult:
    try:
        result = run_simulations(payload.baseline_input, payload.params)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    append_audit_event(
        db,
        user_id=current_user.id,
        action="TAX_SIMULATED",
        resource_type="tax_simulation",
        resource_id=str(payload.baseline_input.tax_year),
        payload={
            "best_scenario_id": result.best_scenario_id,
            "total_identified_savings_pkr": str(result.total_identified_savings_pkr),
        },
    )
    return result


@router.post("/iris-map", response_model=IrisReturnMapping)
def iris_map_endpoint(
    payload: IrisMapRequest,
    current_user: User = Depends(get_current_user),
) -> IrisReturnMapping:
    try:
        tax_res = calculate_tax(payload.tax_input)
        wealth_res = reconcile_wealth(payload.wealth_input) if payload.wealth_input else None
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return build_iris_mapping(
        tax_input=payload.tax_input,
        tax_result=tax_res,
        wealth_input=payload.wealth_input,
        wealth_result=wealth_res,
    )


class TaxSummaryResponse(BaseModel):
    tax_year: int
    has_saved_computation: bool
    computed_at: str | None = None
    tax_input: TaxComputationInput
    tax_result: TaxComputationResult
    iris_mapping: IrisReturnMapping


@router.get("/summary", response_model=TaxSummaryResponse)
def get_tax_summary(
    tax_year: int = Query(default=2027),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TaxSummaryResponse:
    if tax_year not in RULES_BY_TAX_YEAR:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported tax year {tax_year}. Supported: {sorted(RULES_BY_TAX_YEAR)}.",
        )
    latest_comp = db.execute(
        select(TaxComputation)
        .where(TaxComputation.user_id == current_user.id, TaxComputation.tax_year == tax_year)
        .order_by(TaxComputation.computed_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    tax_in = assemble_tax_input(db, user=current_user, tax_year=tax_year)
    tax_res = calculate_tax(tax_in)
    iris_map = build_iris_mapping(tax_input=tax_in, tax_result=tax_res)
    return TaxSummaryResponse(
        tax_year=tax_year,
        has_saved_computation=latest_comp is not None,
        computed_at=latest_comp.computed_at.isoformat() if latest_comp else None,
        tax_input=tax_in,
        tax_result=tax_res,
        iris_mapping=iris_map,
    )
