from __future__ import annotations

import json
import math
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, Field, field_validator

from app.tax_engine.calculator import TaxComputationInput, TaxComputationResult, calculate_tax, q2

_ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"
_SEGMENTS = ("FREELANCER_IT", "SALARIED", "SOLO_BUSINESS_MIXED", "CREATOR")


class TaxForecastRequest(BaseModel):
    tax_year: Literal[2026, 2027] = 2027
    segment: Literal["FREELANCER_IT", "SALARIED", "SOLO_BUSINESS_MIXED", "CREATOR"] = "FREELANCER_IT"
    ytd_monthly_inflows_pkr: list[float] = Field(min_length=1, max_length=12)
    is_atl_filer: bool = True
    is_pseb_registered: bool = False
    is_resident: bool = True
    annualized_expense_ratio: float = Field(default=0.15, ge=0.0, le=0.80)
    tax_already_paid_or_withheld_pkr: float = Field(default=0.0, ge=0.0)

    @field_validator("ytd_monthly_inflows_pkr")
    @classmethod
    def _validate_inflows(cls, v: list[float]) -> list[float]:
        for x in v:
            if not math.isfinite(x) or x < 0.0:
                raise ValueError("All monthly inflow amounts must be finite numbers >= 0.")
        return v


class TaxForecastResponse(BaseModel):
    tax_year: int
    segment: str
    months_observed: int
    months_remaining: int
    ytd_inflow_pkr: Decimal

    projected_income_p025_pkr: Decimal
    projected_income_p10_pkr: Decimal
    projected_income_p50_pkr: Decimal
    projected_income_p90_pkr: Decimal
    projected_income_p975_pkr: Decimal

    projected_tax_p10_pkr: Decimal
    projected_tax_p50_pkr: Decimal
    projected_tax_p90_pkr: Decimal

    ytd_marginal_rate: Decimal
    projected_p50_marginal_rate: Decimal
    projected_p90_marginal_rate: Decimal
    slab_jump_warning: bool
    slab_jump_message: str
    distance_to_next_slab_pkr: Decimal | None

    recommended_monthly_reserve_pkr: Decimal
    model_version: str
    p50_tax_breakdown: TaxComputationResult


@lru_cache(maxsize=1)
def _load_forecaster_model() -> dict[str, Any]:
    path = _ARTIFACTS_DIR / "forecaster_model.json"
    if not path.exists():
        raise FileNotFoundError(f"Forecaster artifact not found at {path}. Run ml/training/train_forecaster.py first.")
    return json.loads(path.read_text(encoding="utf-8"))


def _segment_tax_input(
    req: TaxForecastRequest,
    projected_income_pkr: float,
) -> TaxComputationInput:
    amt = Decimal(str(round(max(0.0, projected_income_pkr), 2)))
    exp_ratio = Decimal(str(req.annualized_expense_ratio))
    if req.segment == "SALARIED":
        return TaxComputationInput(
            tax_year=req.tax_year,
            is_atl_filer=req.is_atl_filer,
            is_resident=req.is_resident,
            salary_income_pkr=amt,
        )
    if req.segment == "FREELANCER_IT":
        return TaxComputationInput(
            tax_year=req.tax_year,
            is_atl_filer=req.is_atl_filer,
            is_resident=req.is_resident,
            is_pseb_registered=req.is_pseb_registered,
            exports_it_fx_pkr=amt,
            exports_expenses_pkr=q2(amt * exp_ratio),
        )
    if req.segment == "SOLO_BUSINESS_MIXED":
        return TaxComputationInput(
            tax_year=req.tax_year,
            is_atl_filer=req.is_atl_filer,
            is_resident=req.is_resident,
            local_services_153_gross_pkr=amt,
            local_business_expenses_pkr=q2(amt * exp_ratio),
        )
    return TaxComputationInput(
        tax_year=req.tax_year,
        is_atl_filer=req.is_atl_filer,
        is_resident=req.is_resident,
        creator_income_154b_gross_pkr=amt,
        creator_expenses_pkr=q2(amt * exp_ratio),
    )


def forecast_year_end_tax(req: TaxForecastRequest) -> TaxForecastResponse:
    model = _load_forecaster_model()
    k = len(req.ytd_monthly_inflows_pkr)
    ytd_arr = np.array(req.ytd_monthly_inflows_pkr, dtype=float)
    ytd_sum = float(np.sum(ytd_arr))

    if k == 12 or ytd_sum == 0.0:
        p50 = p10 = p90 = p025 = p975 = ytd_sum
    else:
        cum_shares = model["cumulative_shares"][req.segment]
        cum_share = float(cum_shares[str(k)])
        seas_est = max(1.0, ytd_sum / max(0.05, cum_share))

        # Select nearest calibrated horizon model (5 or 8)
        horizon_key = "5" if abs(k - 5) <= abs(k - 8) else "8"
        hm = model["horizon_models"][horizon_key]

        mean_m = float(np.mean(ytd_arr))
        cv_ytd = float(np.std(ytd_arr) / max(1.0, mean_m))
        if k >= 4:
            trend = (float(np.mean(ytd_arr[-2:])) - float(np.mean(ytd_arr[:2]))) / max(1.0, mean_m)
        elif k >= 2:
            trend = (float(ytd_arr[-1]) - float(ytd_arr[0])) / max(1.0, mean_m)
        else:
            trend = 0.0
        last_ratio = float(ytd_arr[-1]) / max(1.0, mean_m)
        seg_onehot = [1.0 if req.segment == s else 0.0 for s in _SEGMENTS]
        feats = np.array(
            [
                math.log1p(max(0.0, seas_est)),
                cv_ytd,
                trend,
                last_ratio,
                float(int(req.is_atl_filer)),
                float(int(req.is_pseb_registered)),
                *seg_onehot,
            ],
            dtype=float,
        )
        sc_mean = np.array(hm["scaler_mean"], dtype=float)
        sc_scale = np.array(hm["scaler_scale"], dtype=float)
        coef = np.array(hm["ridge_coef"], dtype=float)
        intercept = float(hm["ridge_intercept"])
        x_std = (feats - sc_mean) / np.maximum(sc_scale, 1e-8)
        log_adj = float(np.clip(np.dot(x_std, coef) + intercept, -0.6, 0.6))

        p50 = seas_est * math.exp(log_adj)
        # Scale conformal uncertainty cleanly with remaining fraction
        scale_factor = math.sqrt((12 - k) / max(1, 12 - int(horizon_key)))
        q80 = min(0.65, float(hm["conformal_q80_rel"]) * scale_factor)
        q95 = min(0.85, float(hm["conformal_q95_rel"]) * scale_factor)

        p10 = max(ytd_sum, p50 * (1.0 - q80))
        p90 = max(p50, p50 * (1.0 + q80))
        p025 = max(ytd_sum, p50 * (1.0 - q95))
        p975 = max(p90, p50 * (1.0 + q95))

    # Deterministic FBR Tax Engine Routing
    ytd_tax_res = calculate_tax(_segment_tax_input(req, ytd_sum))
    p10_tax_res = calculate_tax(_segment_tax_input(req, p10))
    p50_tax_res = calculate_tax(_segment_tax_input(req, p50))
    p90_tax_res = calculate_tax(_segment_tax_input(req, p90))

    ytd_rate = ytd_tax_res.slab_headroom.current_marginal_rate
    p50_rate = p50_tax_res.slab_headroom.current_marginal_rate
    p90_rate = p90_tax_res.slab_headroom.current_marginal_rate

    if req.segment == "FREELANCER_IT":
        ftr_pct = "0.25% (PSEB)" if req.is_pseb_registered else "1.0% (Non-PSEB)"
        slab_jump = False
        jump_msg = f"IT/ITeS exports under Sec 154A FTR stay at a flat {ftr_pct} rate (no progressive slab jump)."
    elif p50_rate > ytd_rate or p90_rate > ytd_rate:
        slab_jump = True
        target_rate = max(p50_rate, p90_rate) * Decimal("100")
        jump_msg = (
            f"Slab-Jump Alert: Projected June 30 inflows push your marginal FBR bracket from "
            f"{(ytd_rate*100):.0f}% to {target_rate:.0f}%. Consider Sec 63 VPS / Sec 61 credit optimization."
        )
    else:
        slab_jump = False
        jump_msg = f"Projected inflows stay within your current {(p50_rate*100):.0f}% marginal bracket."

    months_rem = max(0, 12 - k)
    paid_dec = Decimal(str(round(req.tax_already_paid_or_withheld_pkr, 2)))
    remaining_tax = max(Decimal("0.00"), q2(p50_tax_res.total_tax_chargeable_pkr - paid_dec))
    monthly_reserve = q2(remaining_tax / Decimal(str(months_rem))) if months_rem > 0 else remaining_tax

    return TaxForecastResponse(
        tax_year=req.tax_year,
        segment=req.segment,
        months_observed=k,
        months_remaining=months_rem,
        ytd_inflow_pkr=q2(Decimal(str(round(ytd_sum, 2)))),
        projected_income_p025_pkr=q2(Decimal(str(round(p025, 2)))),
        projected_income_p10_pkr=q2(Decimal(str(round(p10, 2)))),
        projected_income_p50_pkr=q2(Decimal(str(round(p50, 2)))),
        projected_income_p90_pkr=q2(Decimal(str(round(p90, 2)))),
        projected_income_p975_pkr=q2(Decimal(str(round(p975, 2)))),
        projected_tax_p10_pkr=p10_tax_res.total_tax_chargeable_pkr,
        projected_tax_p50_pkr=p50_tax_res.total_tax_chargeable_pkr,
        projected_tax_p90_pkr=p90_tax_res.total_tax_chargeable_pkr,
        ytd_marginal_rate=ytd_rate,
        projected_p50_marginal_rate=p50_rate,
        projected_p90_marginal_rate=p90_rate,
        slab_jump_warning=slab_jump,
        slab_jump_message=jump_msg,
        distance_to_next_slab_pkr=p50_tax_res.slab_headroom.distance_to_next_slab_pkr,
        recommended_monthly_reserve_pkr=monthly_reserve,
        model_version=str(model["version"]),
        p50_tax_breakdown=p50_tax_res,
    )
