from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import joblib
import numpy as np
from pydantic import BaseModel, Field

_ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"

_RULE_METADATA: dict[str, tuple[str, str, str, float]] = {
    "SEC116_UNEXPLAINED_WEALTH_GAP": (
        "HIGH",
        "Sec 116 / Sec 111",
        "Reconcile closing assets against documented inflows or report omitted income before filing.",
        38.0,
    ),
    "SEC116_EXPENSE_PLUG_BELOW_BANK_FLOOR": (
        "HIGH",
        "Sec 116(1)(d) & Annex-F",
        "Declared personal expenses are significantly lower than verified bank living/utility outflows.",
        36.0,
    ),
    "SEC154A_MISSING_OR_UNMATCHED_PRC": (
        "HIGH",
        "Sec 154A & SBP e-PRC",
        "Obtain bank e-PRCs confirming export realization for all claimed Sec 154A receipts.",
        32.0,
    ),
    "SBP_9471_HOME_REMITTANCE_MISCLASSIFICATION": (
        "HIGH",
        "Sec 154A / SBP Purpose Code 9186 vs 9471",
        "Bank tagged freelance IT exports under Home Remittance (9471) with 0% tax; request bank code correction to 9186.",
        35.0,
    ),
    "EXPIRED_PSEB_CLAIMED_025_RATE": (
        "HIGH",
        "Sec 154A(1)(a) & Div IVA",
        "Renew PSEB registration immediately or apply 1% rate for period without valid PSEB certificate.",
        34.0,
    ),
    "SEC154B_MISROUTED_AS_FTR": (
        "HIGH",
        "Sec 154B(3)(a) (Finance Act 2026)",
        "Resident social media creator payouts are Minimum Tax under normal slabs, not 0.25%/1% Sec 154A FTR.",
        34.0,
    ),
    "MISSING_WHT_EVIDENCE_CERTIFICATE": (
        "MEDIUM",
        "Sec 164 / Ch XII",
        "Upload bank/employer/utility withholding tax certificates before claiming tax credits.",
        20.0,
    ),
    "ABNORMAL_BUSINESS_EXPENSE_RATIO": (
        "MEDIUM",
        "Sec 18 / Sec 21 / Sec 174",
        "Ensure supporting vouchers and banking-channel proofs exist for high claimed business expenses.",
        24.0,
    ),
    "EXCESSIVE_CASH_WITHDRAWAL_RATIO": (
        "MEDIUM",
        "Sec 231AB & Sec 21(l)",
        "High cash withdrawals increase Sec 116 audit scrutiny; shift vendor/personal payments to banking channels.",
        22.0,
    ),
    "SEC165AB_CENTRAL_DATA_HUB_100M_THRESHOLD": (
        "HIGH",
        "Sec 165AB (Finance Act 2026)",
        "Half-year bank deposits/withdrawals >= Rs 100M trigger automated PRAL Central Data Hub matching.",
        28.0,
    ),
}


class RiskScoreInput(BaseModel):
    tax_year: Literal[2026, 2027] = 2027
    segment: Literal["FREELANCER_IT", "SALARIED", "SOLO_BUSINESS_MIXED", "CREATOR"] = "FREELANCER_IT"
    expense_to_revenue_ratio: float = Field(default=0.15, ge=0.0, le=5.0)
    cash_withdrawal_to_income_ratio: float = Field(default=0.10, ge=0.0, le=5.0)
    sec116_declared_gap_ratio: float = Field(default=0.0, ge=0.0, le=5.0)
    bank_floor_plug_ratio: float = Field(default=0.0, ge=0.0, le=5.0)
    wht_to_total_tax_ratio: float = Field(default=0.90, ge=0.0, le=5.0)
    monthly_inflow_cv: float = Field(default=0.18, ge=0.0, le=5.0)
    fx_to_total_income_ratio: float = Field(default=0.80, ge=0.0, le=1.0)
    unmatched_prc_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    round_number_tx_ratio: float = Field(default=0.15, ge=0.0, le=1.0)
    half_year_turnover_to_100m_ratio: float = Field(default=0.05, ge=0.0, le=20.0)

    has_sbp_9471_code: bool = False
    expired_pseb_claimed_025: bool = False
    sec154b_misrouted_ftr: bool = False
    missing_wht_evidence_flag: bool = False


class FeatureAttribution(BaseModel):
    feature: str
    value: float
    peer_median: float
    robust_z_score: float
    direction: Literal["ELEVATED", "NORMAL", "LOW"]


class StatutoryRedFlag(BaseModel):
    flag_code: str
    severity: Literal["HIGH", "MEDIUM", "LOW"]
    statutory_ref: str
    remediation: str
    points: float


class RiskScoreResult(BaseModel):
    tax_year: int
    overall_score: float
    risk_band: Literal["LOW", "MEDIUM", "HIGH"]
    ml_anomaly_score: float
    rule_risk_score: float
    methodology_note: str
    ml_attributions: list[FeatureAttribution]
    statutory_red_flags: list[StatutoryRedFlag]


@lru_cache(maxsize=1)
def _load_anomaly_bundle() -> dict[str, Any]:
    path = _ARTIFACTS_DIR / "anomaly_model.joblib"
    if not path.exists():
        raise FileNotFoundError(f"Anomaly model artifact not found at {path}. Run ml/training/train_anomaly.py first.")
    return joblib.load(path)


def score_compliance_risk(inp: RiskScoreInput) -> RiskScoreResult:
    bundle = _load_anomaly_bundle()
    feat_names: list[str] = bundle["feature_names"]
    iso = bundle["isolation_forest"]
    base_low = float(bundle["base_low"])
    base_high = float(bundle["base_high"])
    seg_stats = bundle["segment_stats"][inp.segment]

    vec = np.array([[getattr(inp, name) for name in feat_names]], dtype=float)
    meds_arr = np.asarray(seg_stats["median"], dtype=float)
    iqrs_arr = np.maximum(np.asarray(seg_stats["iqr"], dtype=float), 0.05)
    clip_low = np.asarray(bundle.get("clip_low", [-10.0] * len(feat_names)), dtype=float)
    clip_high = np.asarray(bundle.get("clip_high", [15.0] * len(feat_names)), dtype=float)
    z_vec = np.clip((vec - meds_arr) / iqrs_arr, clip_low, clip_high)
    raw_ml = float(-iso.decision_function(z_vec)[0])
    ml_score = float(np.clip(((raw_ml - base_low) / max(1e-6, base_high - base_low)) * 65.0, 0.0, 100.0))

    # Feature attributions via segment robust z-scores
    meds = seg_stats["median"]
    iqrs = seg_stats["iqr"]
    attributions: list[FeatureAttribution] = []
    for idx, fname in enumerate(feat_names):
        val = float(vec[0, idx])
        med = float(meds[idx])
        z = (val - med) / max(0.05, float(iqrs[idx]))
        direction: Literal["ELEVATED", "NORMAL", "LOW"] = (
            "ELEVATED" if z >= 1.5 else ("LOW" if z <= -1.5 else "NORMAL")
        )
        attributions.append(
            FeatureAttribution(
                feature=fname,
                value=round(val, 4),
                peer_median=round(med, 4),
                robust_z_score=round(float(z), 2),
                direction=direction,
            )
        )
    attributions.sort(key=lambda a: abs(a.robust_z_score), reverse=True)

    # Deterministic statutory red flags
    triggered_codes: list[str] = []
    if inp.sec116_declared_gap_ratio >= 0.05:
        triggered_codes.append("SEC116_UNEXPLAINED_WEALTH_GAP")
    if inp.bank_floor_plug_ratio >= 0.15:
        triggered_codes.append("SEC116_EXPENSE_PLUG_BELOW_BANK_FLOOR")
    if inp.unmatched_prc_ratio >= 0.25 and inp.fx_to_total_income_ratio >= 0.25:
        triggered_codes.append("SEC154A_MISSING_OR_UNMATCHED_PRC")
    if inp.has_sbp_9471_code:
        triggered_codes.append("SBP_9471_HOME_REMITTANCE_MISCLASSIFICATION")
    if inp.expired_pseb_claimed_025:
        triggered_codes.append("EXPIRED_PSEB_CLAIMED_025_RATE")
    if inp.sec154b_misrouted_ftr:
        triggered_codes.append("SEC154B_MISROUTED_AS_FTR")
    if inp.missing_wht_evidence_flag:
        triggered_codes.append("MISSING_WHT_EVIDENCE_CERTIFICATE")
    if inp.expense_to_revenue_ratio >= 0.65:
        triggered_codes.append("ABNORMAL_BUSINESS_EXPENSE_RATIO")
    if inp.cash_withdrawal_to_income_ratio >= 0.40:
        triggered_codes.append("EXCESSIVE_CASH_WITHDRAWAL_RATIO")
    if inp.half_year_turnover_to_100m_ratio >= 1.0:
        triggered_codes.append("SEC165AB_CENTRAL_DATA_HUB_100M_THRESHOLD")

    red_flags: list[StatutoryRedFlag] = []
    rule_score_raw = 0.0
    for code in triggered_codes:
        sev, ref, rem, pts = _RULE_METADATA[code]
        rule_score_raw += pts
        red_flags.append(
            StatutoryRedFlag(
                flag_code=code,
                severity=sev,  # type: ignore[arg-type]
                statutory_ref=ref,
                remediation=rem,
                points=pts,
            )
        )
    rule_score = min(100.0, rule_score_raw)
    overall = round(float(np.clip(0.40 * ml_score + 0.60 * rule_score, 0.0, 100.0)), 2)

    band: Literal["LOW", "MEDIUM", "HIGH"] = (
        "HIGH" if overall >= 50.0 else ("MEDIUM" if overall >= 25.0 else "LOW")
    )

    return RiskScoreResult(
        tax_year=inp.tax_year,
        overall_score=overall,
        risk_band=band,
        ml_anomaly_score=round(ml_score, 2),
        rule_risk_score=round(rule_score, 2),
        methodology_note=(
            "Compliance & Anomaly Risk Score combining unsupervised IsolationForest + peer-segment robust z-scores "
            "with deterministic FBR statutory checks (evaluated on injected anomalies; FBR audit labels are private)."
        ),
        ml_attributions=attributions[:6],
        statutory_red_flags=red_flags,
    )
