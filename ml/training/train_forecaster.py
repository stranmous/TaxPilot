from __future__ import annotations

import json
import math
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.model_selection import KFold
from sklearn.preprocessing import StandardScaler

from app.tax_engine.calculator import TaxComputationInput, calculate_tax
from ml.data_gen.schema import SEGMENTS


def _build_tax_input(
    segment: str,
    annual_income: float,
    tax_year: int,
    is_atl: bool,
    is_pseb: bool,
) -> TaxComputationInput:
    amt = Decimal(str(round(max(0.0, annual_income), 2)))
    if segment == "SALARIED":
        return TaxComputationInput(tax_year=tax_year, is_atl_filer=is_atl, salary_income_pkr=amt)
    if segment == "FREELANCER_IT":
        return TaxComputationInput(
            tax_year=tax_year,
            is_atl_filer=is_atl,
            is_pseb_registered=is_pseb,
            exports_it_fx_pkr=amt,
        )
    if segment == "SOLO_BUSINESS_MIXED":
        exp = (amt * Decimal("0.20")).quantize(Decimal("0.01"))
        return TaxComputationInput(
            tax_year=tax_year,
            is_atl_filer=is_atl,
            local_services_153_gross_pkr=amt,
            local_business_expenses_pkr=exp,
        )
    # CREATOR
    exp = (amt * Decimal("0.15")).quantize(Decimal("0.01"))
    return TaxComputationInput(
        tax_year=tax_year,
        is_atl_filer=is_atl,
        creator_income_154b_gross_pkr=amt,
        creator_expenses_pkr=exp,
    )


def _featurize_cutoff(
    ytd_series: np.ndarray,
    segment: str,
    cutoff_m: int,
    seasonal_cum: dict[str, dict[int, float]],
    is_atl: int,
    is_pseb: int,
) -> tuple[np.ndarray, float]:
    ytd_sum = float(np.sum(ytd_series))
    cum_share = seasonal_cum[segment][cutoff_m]
    seasonal_est = max(1.0, ytd_sum / max(0.05, cum_share))

    mean_m = float(np.mean(ytd_series)) if len(ytd_series) else 1.0
    cv_ytd = float(np.std(ytd_series) / max(1.0, mean_m))
    if len(ytd_series) >= 4:
        trend = (float(np.mean(ytd_series[-2:])) - float(np.mean(ytd_series[:2]))) / max(1.0, mean_m)
    elif len(ytd_series) >= 2:
        trend = (float(ytd_series[-1]) - float(ytd_series[0])) / max(1.0, mean_m)
    else:
        trend = 0.0
    last_ratio = float(ytd_series[-1]) / max(1.0, mean_m)

    seg_onehot = [1.0 if segment == s else 0.0 for s in SEGMENTS]
    feats = np.array(
        [
            math.log1p(max(0.0, seasonal_est)),
            cv_ytd,
            trend,
            last_ratio,
            float(is_atl),
            float(is_pseb),
            *seg_onehot,
        ],
        dtype=float,
    )
    return feats, seasonal_est


def _compute_seasonal_shares(train_ty26: pd.DataFrame) -> dict[str, dict[int, float]]:
    shares: dict[str, dict[int, float]] = {}
    cum_shares: dict[str, dict[int, float]] = {}
    for seg in SEGMENTS:
        seg_df = train_ty26[train_ty26["segment"] == seg]
        prof_totals = seg_df.groupby("profile_id")["total_inflow_pkr"].transform("sum")
        tmp = seg_df.copy()
        tmp["share"] = tmp["total_inflow_pkr"] / prof_totals.clip(lower=1.0)
        m_means = tmp.groupby("fiscal_month")["share"].mean().to_dict()
        total = sum(m_means.get(m, 1.0 / 12.0) for m in range(1, 13))
        norm = {m: float(m_means.get(m, 1.0 / 12.0) / total) for m in range(1, 13)}
        shares[seg] = norm
        running = 0.0
        cum_shares[seg] = {}
        for m in range(1, 13):
            running += norm[m]
            cum_shares[seg][m] = round(running, 6)
    return {"monthly_shares": shares, "cumulative_shares": cum_shares}  # type: ignore[return-value]


def train_and_backtest_forecaster(
    monthly_csv: str | Path,
    artifact_out: str | Path,
    report_out: str | Path,
) -> dict[str, Any]:
    df = pd.read_csv(monthly_csv)
    ty26 = df[df["tax_year"] == 2026].copy()

    train_ty26 = ty26[ty26["split"].isin(["train", "val"])].copy()
    test_ty26 = ty26[ty26["split"] == "id_test"].copy()

    seasonal_tables = _compute_seasonal_shares(ty26[ty26["split"] == "train"])
    cum_shares = seasonal_tables["cumulative_shares"]

    # Build profile-level matrices
    def _build_cutoff_dataset(sub_df: pd.DataFrame, k: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[dict[str, Any]]]:
        X_list, y_log_ratio, seasonal_ests, meta = [], [], [], []
        for pid, grp in sub_df.groupby("profile_id"):
            grp = grp.sort_values("fiscal_month")
            vals = grp["total_inflow_pkr"].to_numpy(dtype=float)
            if len(vals) < 12:
                continue
            seg = str(grp["segment"].iloc[0])
            is_atl = int(grp["is_atl"].iloc[0])
            is_pseb = int(grp["is_pseb"].iloc[0])
            actual_annual = float(np.sum(vals))
            ytd = vals[:k]
            feats, seas_est = _featurize_cutoff(ytd, seg, k, cum_shares, is_atl, is_pseb)
            ratio = actual_annual / max(1.0, seas_est)
            X_list.append(feats)
            y_log_ratio.append(math.log(max(0.25, min(4.0, ratio))))
            seasonal_ests.append(seas_est)
            meta.append({
                "profile_id": pid,
                "segment": seg,
                "is_atl": bool(is_atl),
                "is_pseb": bool(is_pseb),
                "ytd_sum": float(np.sum(ytd)),
                "actual_annual": actual_annual,
            })
        return np.vstack(X_list), np.array(y_log_ratio), np.array(seasonal_ests), meta

    horizon_models: dict[str, Any] = {}
    backtest_summary: dict[str, Any] = {}

    for k in (5, 8):
        X_tr, y_tr, seas_tr, meta_tr = _build_cutoff_dataset(train_ty26, k)
        X_te, _, seas_te, meta_te = _build_cutoff_dataset(test_ty26, k)

        # 5-fold OOF residuals on train+val for split-conformal prediction intervals
        kf = KFold(n_splits=5, shuffle=True, random_state=42)
        oof_rel_res = np.zeros(len(X_tr), dtype=float)
        for tr_i, va_i in kf.split(X_tr):
            sc = StandardScaler().fit(X_tr[tr_i])
            reg = Ridge(alpha=5.0).fit(sc.transform(X_tr[tr_i]), y_tr[tr_i])
            pred_va = seas_tr[va_i] * np.exp(np.clip(reg.predict(sc.transform(X_tr[va_i])), -0.6, 0.6))
            actual_va = np.array([m["actual_annual"] for m in np.array(meta_tr)[va_i]], dtype=float)
            oof_rel_res[va_i] = np.abs(actual_va - pred_va) / np.maximum(1.0, pred_va)

        n_cal = len(oof_rel_res)
        q80 = float(np.quantile(oof_rel_res, min(1.0, math.ceil((n_cal + 1) * 0.80) / n_cal)))
        q95 = float(np.quantile(oof_rel_res, min(1.0, math.ceil((n_cal + 1) * 0.95) / n_cal)))

        # Fit final Ridge on all train+val
        final_scaler = StandardScaler().fit(X_tr)
        final_ridge = Ridge(alpha=5.0).fit(final_scaler.transform(X_tr), y_tr)

        # Evaluate on held-out id_test profiles
        pred_p50 = seas_te * np.exp(np.clip(final_ridge.predict(final_scaler.transform(X_te)), -0.6, 0.6))
        pred_p10 = pred_p50 * max(0.05, 1.0 - q80)
        pred_p90 = pred_p50 * (1.0 + q80)
        pred_p025 = pred_p50 * max(0.05, 1.0 - q95)
        pred_p975 = pred_p50 * (1.0 + q95)

        actuals = np.array([m["actual_annual"] for m in meta_te], dtype=float)
        naive_preds = np.array([m["ytd_sum"] * (12.0 / k) for m in meta_te], dtype=float)

        model_mape = float(np.mean(np.abs(actuals - pred_p50) / np.maximum(1.0, actuals)) * 100.0)
        naive_mape = float(np.mean(np.abs(actuals - naive_preds) / np.maximum(1.0, actuals)) * 100.0)
        model_smape = float(np.mean(2.0 * np.abs(actuals - pred_p50) / (np.abs(actuals) + np.abs(pred_p50))) * 100.0)
        cov80 = float(np.mean((actuals >= pred_p10) & (actuals <= pred_p90)))
        cov95 = float(np.mean((actuals >= pred_p025) & (actuals <= pred_p975)))

        # Route through deterministic FBR tax engine for Tax MAPE & Slab-Jump Precision/Recall
        tax_errs_model = []
        tax_errs_naive = []
        jump_tp = jump_fp = jump_fn = jump_tn = 0
        for idx, m in enumerate(meta_te):
            seg = m["segment"]
            atl = m["is_atl"]
            pseb = m["is_pseb"]
            actual_tax = float(calculate_tax(_build_tax_input(seg, actuals[idx], 2026, atl, pseb)).total_tax_chargeable_pkr)
            p50_tax = float(calculate_tax(_build_tax_input(seg, float(pred_p50[idx]), 2026, atl, pseb)).total_tax_chargeable_pkr)
            nv_tax = float(calculate_tax(_build_tax_input(seg, float(naive_preds[idx]), 2026, atl, pseb)).total_tax_chargeable_pkr)

            if actual_tax > 100.0:
                tax_errs_model.append(abs(actual_tax - p50_tax) / actual_tax * 100.0)
                tax_errs_naive.append(abs(actual_tax - nv_tax) / actual_tax * 100.0)

            # Slab-jump evaluation on normal-slab taxpayers
            if seg != "FREELANCER_IT":
                ytd_res = calculate_tax(_build_tax_input(seg, m["ytd_sum"], 2026, atl, pseb))
                act_res = calculate_tax(_build_tax_input(seg, actuals[idx], 2026, atl, pseb))
                p90_res = calculate_tax(_build_tax_input(seg, float(pred_p90[idx]), 2026, atl, pseb))
                actual_jumped = act_res.slab_headroom.current_marginal_rate > ytd_res.slab_headroom.current_marginal_rate
                warned_jump = p90_res.slab_headroom.current_marginal_rate > ytd_res.slab_headroom.current_marginal_rate
                if actual_jumped and warned_jump:
                    jump_tp += 1
                elif not actual_jumped and warned_jump:
                    jump_fp += 1
                elif actual_jumped and not warned_jump:
                    jump_fn += 1
                else:
                    jump_tn += 1

        jump_prec = jump_tp / max(1, jump_tp + jump_fp)
        jump_rec = jump_tp / max(1, jump_tp + jump_fn)

        horizon_models[str(k)] = {
            "cutoff_month": k,
            "scaler_mean": final_scaler.mean_.tolist(),
            "scaler_scale": final_scaler.scale_.tolist(),
            "ridge_coef": final_ridge.coef_.tolist(),
            "ridge_intercept": float(final_ridge.intercept_),
            "conformal_q80_rel": round(q80, 6),
            "conformal_q95_rel": round(q95, 6),
        }

        backtest_summary[f"month_{k}_cutoff"] = {
            "num_test_profiles": len(meta_te),
            "naive_income_mape_pct": round(naive_mape, 2),
            "model_income_mape_pct": round(model_mape, 2),
            "model_income_smape_pct": round(model_smape, 2),
            "naive_tax_mape_pct": round(float(np.mean(tax_errs_naive)), 2),
            "model_tax_mape_pct": round(float(np.mean(tax_errs_model)), 2),
            "coverage_80_nominal": 0.80,
            "coverage_80_empirical": round(cov80, 4),
            "coverage_95_nominal": 0.95,
            "coverage_95_empirical": round(cov95, 4),
            "slab_jump_precision": round(jump_prec, 4),
            "slab_jump_recall": round(jump_rec, 4),
            "slab_jump_counts": {"tp": jump_tp, "fp": jump_fp, "fn": jump_fn, "tn": jump_tn},
        }

    m5 = backtest_summary["month_5_cutoff"]
    m8 = backtest_summary["month_8_cutoff"]
    gates = {
        "beats_naive_mape_m5": m5["model_income_mape_pct"] < m5["naive_income_mape_pct"],
        "beats_naive_mape_m8": m8["model_income_mape_pct"] < m8["naive_income_mape_pct"],
        "cov80_within_8pct_m5": abs(m5["coverage_80_empirical"] - 0.80) <= 0.08,
        "cov95_within_8pct_m5": abs(m5["coverage_95_empirical"] - 0.95) <= 0.08,
        "cov80_within_8pct_m8": abs(m8["coverage_80_empirical"] - 0.80) <= 0.08,
        "cov95_within_8pct_m8": abs(m8["coverage_95_empirical"] - 0.95) <= 0.08,
    }

    artifact_payload = {
        "version": "forecaster-ty2026-conformal-ridge-v1",
        "segments": list(SEGMENTS),
        "monthly_shares": seasonal_tables["monthly_shares"],
        "cumulative_shares": seasonal_tables["cumulative_shares"],
        "horizon_models": horizon_models,
    }
    art = Path(artifact_out)
    art.parent.mkdir(parents=True, exist_ok=True)
    art.write_text(json.dumps(artifact_payload, indent=2), encoding="utf-8")

    report_payload = {
        "methodology": "Segment-seasonal trend + Ridge regression with 5-fold split-conformal prediction intervals, routed into deterministic FBR tax engine.",
        "backtest_ty2026": backtest_summary,
        "gates": gates,
    }
    rep = Path(report_out)
    rep.parent.mkdir(parents=True, exist_ok=True)
    rep.write_text(json.dumps(report_payload, indent=2), encoding="utf-8")
    return report_payload


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    rep = train_and_backtest_forecaster(
        monthly_csv=root / "ml" / "data_gen" / "output" / "pakistan_monthly_inflows.csv",
        artifact_out=root / "backend" / "app" / "ml" / "artifacts" / "forecaster_model.json",
        report_out=root / "ml" / "eval_reports" / "forecaster_metrics.json",
    )
    print(json.dumps(rep, indent=2))
