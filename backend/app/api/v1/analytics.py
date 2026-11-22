import json
from datetime import datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import RiskAssessment, User
from app.db.session import get_db
from app.ml.classifier_runtime import TxClassifyInput, TxClassifyResult, classify_transactions
from app.ml.forecaster import TaxForecastRequest, TaxForecastResponse, forecast_year_end_tax
from app.ml.risk_scorer import (
    FeatureAttribution,
    RiskScoreInput,
    RiskScoreResult,
    StatutoryRedFlag,
    score_compliance_risk,
)
from app.security.audit_chain import append_audit_event
from app.security.auth import get_current_user
from app.tax_engine.rules import RULES_BY_TAX_YEAR

router = APIRouter(prefix="/analytics", tags=["analytics"])


class BatchClassifyRequest(BaseModel):
    transactions: list[TxClassifyInput] = Field(max_length=500)
    review_threshold: float = Field(default=0.72, ge=0.0, le=1.0)


@router.post("/classify", response_model=list[TxClassifyResult])
def classify_transactions_endpoint(
    payload: BatchClassifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TxClassifyResult]:
    try:
        results = classify_transactions(payload.transactions, review_threshold=payload.review_threshold)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    append_audit_event(
        db,
        user_id=current_user.id,
        action="TX_CLASSIFIED",
        resource_type="transaction_batch",
        resource_id=None,
        payload={
            "count": len(results),
            "needs_review_count": sum(1 for r in results if r.needs_review),
        },
    )
    return results


@router.post("/forecast", response_model=TaxForecastResponse)
def forecast_tax_endpoint(
    payload: TaxForecastRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TaxForecastResponse:
    try:
        res = forecast_year_end_tax(payload)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    append_audit_event(
        db,
        user_id=current_user.id,
        action="TAX_FORECASTED",
        resource_type="tax_forecast",
        resource_id=str(payload.tax_year),
        payload={
            "segment": payload.segment,
            "projected_income_p50_pkr": str(res.projected_income_p50_pkr),
            "projected_tax_p50_pkr": str(res.projected_tax_p50_pkr),
            "slab_jump_warning": res.slab_jump_warning,
        },
    )
    return res


@router.post("/risk-score", response_model=RiskScoreResult)
def risk_score_endpoint(
    payload: RiskScoreInput,
    persist: bool = Query(default=True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RiskScoreResult:
    try:
        res = score_compliance_risk(payload)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    if persist:
        rec = RiskAssessment(
            user_id=current_user.id,
            tax_year=payload.tax_year,
            overall_score=Decimal(str(res.overall_score)),
            ml_anomaly_score=Decimal(str(res.ml_anomaly_score)),
            rule_risk_score=Decimal(str(res.rule_risk_score)),
            attributions_json=[
                *[a.model_dump(mode="json") for a in res.ml_attributions],
                *[f.model_dump(mode="json") for f in res.statutory_red_flags],
            ],
        )
        db.add(rec)
        db.commit()
        db.refresh(rec)

        append_audit_event(
            db,
            user_id=current_user.id,
            action="RISK_ASSESSED",
            resource_type="risk_assessment",
            resource_id=rec.id,
            payload={
                "tax_year": payload.tax_year,
                "overall_score": res.overall_score,
                "risk_band": res.risk_band,
                "num_flags": len(res.statutory_red_flags),
            },
        )

    return res


@router.get("/eval-metrics")
def get_ml_eval_metrics(_current_user: User = Depends(get_current_user)) -> dict:
    eval_dir = get_settings().eval_reports_path
    out: dict[str, object] = {}
    for key, filename in (
        ("classifier", "classifier_metrics.json"),
        ("forecaster", "forecaster_metrics.json"),
        ("anomaly_scorer", "anomaly_metrics.json"),
        ("rag", "rag_metrics.json"),
    ):
        p = eval_dir / filename
        if not p.exists():
            out[key] = None
        else:
            out[key] = json.loads(p.read_text(encoding="utf-8"))
    return out


class LatestRiskAssessmentOut(BaseModel):
    id: str
    tax_year: int
    overall_score: float
    ml_anomaly_score: float
    rule_risk_score: float
    risk_band: str
    attributions: list[FeatureAttribution]
    statutory_red_flags: list[StatutoryRedFlag]
    computed_at: datetime


@router.get("/risk-score/latest", response_model=LatestRiskAssessmentOut | None)
def get_latest_risk_score(
    tax_year: int = Query(default=2027),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LatestRiskAssessmentOut | None:
    if tax_year not in RULES_BY_TAX_YEAR:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported tax year {tax_year}. Supported: {sorted(RULES_BY_TAX_YEAR)}.",
        )
    rec = db.execute(
        select(RiskAssessment)
        .where(
            RiskAssessment.user_id == current_user.id,
            RiskAssessment.tax_year == tax_year,
        )
        .order_by(RiskAssessment.computed_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if rec is None:
        return None

    overall = float(rec.overall_score)
    band = "HIGH" if overall >= 50.0 else ("MEDIUM" if overall >= 25.0 else "LOW")
    attrs: list[FeatureAttribution] = []
    flags: list[StatutoryRedFlag] = []
    for raw in rec.attributions_json or []:
        if not isinstance(raw, dict):
            continue
        if "flag_code" in raw:
            flags.append(StatutoryRedFlag(**raw))
        elif "feature" in raw:
            attrs.append(FeatureAttribution(**raw))

    return LatestRiskAssessmentOut(
        id=rec.id,
        tax_year=rec.tax_year,
        overall_score=overall,
        ml_anomaly_score=float(rec.ml_anomaly_score),
        rule_risk_score=float(rec.rule_risk_score),
        risk_band=band,
        attributions=attrs,
        statutory_red_flags=flags,
        computed_at=rec.computed_at,
    )
