from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import average_precision_score, roc_auc_score

from ml.data_gen.anomaly_injector import ANOMALY_FEATURE_NAMES
from ml.data_gen.schema import SEGMENTS


def evaluate_statutory_red_flags_row(row: dict[str, Any]) -> tuple[float, list[str]]:
    flags: list[str] = []
    score = 0.0
    if float(row.get("sec116_declared_gap_ratio", 0.0)) >= 0.05:
        flags.append("SEC116_UNEXPLAINED_WEALTH_GAP")
        score += 38.0
    if float(row.get("bank_floor_plug_ratio", 0.0)) >= 0.15:
        flags.append("SEC116_EXPENSE_PLUG_BELOW_BANK_FLOOR")
        score += 36.0
    if float(row.get("unmatched_prc_ratio", 0.0)) >= 0.25 and float(row.get("fx_to_total_income_ratio", 0.0)) >= 0.25:
        flags.append("SEC154A_MISSING_OR_UNMATCHED_PRC")
        score += 32.0
    if int(row.get("has_sbp_9471_code", 0)) == 1:
        flags.append("SBP_9471_HOME_REMITTANCE_MISCLASSIFICATION")
        score += 35.0
    if int(row.get("expired_pseb_claimed_025", 0)) == 1:
        flags.append("EXPIRED_PSEB_CLAIMED_025_RATE")
        score += 34.0
    if int(row.get("sec154b_misrouted_ftr", 0)) == 1:
        flags.append("SEC154B_MISROUTED_AS_FTR")
        score += 34.0
    if int(row.get("missing_wht_evidence_flag", 0)) == 1:
        flags.append("MISSING_WHT_EVIDENCE_CERTIFICATE")
        score += 20.0
    if float(row.get("expense_to_revenue_ratio", 0.0)) >= 0.65:
        flags.append("ABNORMAL_BUSINESS_EXPENSE_RATIO")
        score += 24.0
    if float(row.get("cash_withdrawal_to_income_ratio", 0.0)) >= 0.40:
        flags.append("EXCESSIVE_CASH_WITHDRAWAL_RATIO")
        score += 22.0
    if float(row.get("half_year_turnover_to_100m_ratio", 0.0)) >= 1.0:
        flags.append("SEC165AB_CENTRAL_DATA_HUB_100M_THRESHOLD")
        score += 28.0
    return min(100.0, score), flags


def train_and_evaluate_anomaly_scorer(
    benchmark_csv: str | Path,
    artifact_out: str | Path,
    report_out: str | Path,
) -> dict[str, Any]:
    df = pd.read_csv(benchmark_csv)
    clean_df = df[df["is_anomaly"] == 0].reset_index(drop=True)
    anom_df = df[df["is_anomaly"] == 1].reset_index(drop=True)

    # Strict holdout: fit only on first 350 clean profiles; test out-of-sample on remaining 150 clean + 150 anomalies
    fit_clean = clean_df.iloc[:350].copy()
    test_clean = clean_df.iloc[350:].copy()
    eval_df = pd.concat([test_clean, anom_df], ignore_index=True)

    feat_cols = list(ANOMALY_FEATURE_NAMES)

    # Per-segment medians and IQR scales computed strictly on fit_clean for peer normalization & attributions
    segment_stats: dict[str, dict[str, list[float]]] = {}
    for seg in SEGMENTS:
        sub = fit_clean[fit_clean["segment"] == seg][feat_cols].to_numpy(dtype=float)
        med = np.median(sub, axis=0)
        q75, q25 = np.percentile(sub, [75, 25], axis=0)
        iqr = np.maximum(q75 - q25, 0.05)
        segment_stats[seg] = {"median": med.tolist(), "iqr": iqr.tolist()}

    # Directional risk bounds per feature: upper-tail risk >=0, WHT coverage <=0 (shortfall), FX bidirectional.
    # Prevents hyper-compliant profiles (e.g. 0.0 wealth gap, 0.0 unmatched PRC, 100% WHT) from isolating as anomalies.
    low_bounds = np.array(
        [-10.0 if f in {"wht_to_total_tax_ratio", "fx_to_total_income_ratio"} else 0.0 for f in feat_cols],
        dtype=float,
    )
    high_bounds = np.array(
        [0.0 if f == "wht_to_total_tax_ratio" else 15.0 for f in feat_cols],
        dtype=float,
    )

    def _segment_z_matrix(sub_df: pd.DataFrame) -> np.ndarray:
        raw = sub_df[feat_cols].to_numpy(dtype=float)
        z = np.zeros_like(raw, dtype=float)
        segs = sub_df["segment"].to_numpy()
        for seg, stats in segment_stats.items():
            mask = segs == seg
            if np.any(mask):
                med = np.asarray(stats["median"], dtype=float)
                iqr = np.maximum(np.asarray(stats["iqr"], dtype=float), 0.05)
                z[mask] = np.clip((raw[mask] - med) / iqr, low_bounds, high_bounds)
        return z

    X_fit = _segment_z_matrix(fit_clean)

    iso = IsolationForest(n_estimators=250, contamination=0.04, random_state=42, n_jobs=-1)
    iso.fit(X_fit)

    # Calibrate raw decision_function range from clean fit distribution (p75 floor keeps normal peers near 0)
    raw_fit_scores = -iso.decision_function(X_fit)
    base_low = float(np.percentile(raw_fit_scores, 75))
    base_high = float(np.percentile(raw_fit_scores, 99))

    def _score_df(sub_df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[list[str]]]:
        X_s = _segment_z_matrix(sub_df)
        raw_ml = -iso.decision_function(X_s)
        ml_norm = np.clip(((raw_ml - base_low) / max(1e-6, base_high - base_low)) * 65.0, 0.0, 100.0)

        rule_scores = []
        rule_flags_all = []
        for rec in sub_df.to_dict(orient="records"):
            rs, fl = evaluate_statutory_red_flags_row(rec)
            rule_scores.append(rs)
            rule_flags_all.append(fl)
        rule_arr = np.array(rule_scores, dtype=float)
        hybrid = np.clip(0.40 * ml_norm + 0.60 * rule_arr, 0.0, 100.0)
        return hybrid, ml_norm, rule_arr, rule_flags_all

    oos_hybrid, oos_ml, oos_rule, oos_flags = _score_df(eval_df)
    y_eval = eval_df["is_anomaly"].to_numpy(dtype=int)

    full_hybrid, full_ml, full_rule, full_flags = _score_df(df)
    y_full = df["is_anomaly"].to_numpy(dtype=int)

    # Check recall on statutory red flags among injected anomalies
    inj_flags_triggered = sum(1 for fl, y in zip(oos_flags, y_eval) if y == 1 and len(fl) > 0)
    rule_recall_on_injected = inj_flags_triggered / max(1, int(np.sum(y_eval == 1)))

    # Top-150 precision/recall on full 650 set
    top150_idx = np.argsort(-full_hybrid)[:150]
    recall_at_150 = float(np.sum(y_full[top150_idx]) / max(1, int(np.sum(y_full == 1))))

    eval_report = {
        "disclaimer": (
            "Evaluated on injected synthetic anomalies (FBR does not publish taxpayer audit selection labels). "
            "Measures anomaly & statutory compliance risk, not real FBR audit probability."
        ),
        "dataset_counts": {
            "fit_clean": len(fit_clean),
            "oos_eval_clean": len(test_clean),
            "oos_eval_injected_anomalies": len(anom_df),
            "full_benchmark": len(df),
        },
        "oos_eval_metrics": {
            "hybrid_roc_auc": round(float(roc_auc_score(y_eval, oos_hybrid)), 4),
            "hybrid_pr_auc": round(float(average_precision_score(y_eval, oos_hybrid)), 4),
            "ml_only_roc_auc": round(float(roc_auc_score(y_eval, oos_ml)), 4),
            "ml_only_pr_auc": round(float(average_precision_score(y_eval, oos_ml)), 4),
            "statutory_rule_recall_on_injected": round(float(rule_recall_on_injected), 4),
        },
        "full_benchmark_metrics": {
            "hybrid_roc_auc": round(float(roc_auc_score(y_full, full_hybrid)), 4),
            "hybrid_pr_auc": round(float(average_precision_score(y_full, full_hybrid)), 4),
            "recall_at_top_150": round(recall_at_150, 4),
        },
        "gates": {
            "roc_auc_min_0_90": float(roc_auc_score(y_eval, oos_hybrid)) >= 0.90,
            "pr_auc_min_0_85": float(average_precision_score(y_eval, oos_hybrid)) >= 0.85,
            "ml_only_roc_auc_min_0_85": float(roc_auc_score(y_eval, oos_ml)) >= 0.85,
            "statutory_rule_recall_100pct": rule_recall_on_injected == 1.0,
        },
    }

    bundle = {
        "feature_names": feat_cols,
        "clip_low": low_bounds.tolist(),
        "clip_high": high_bounds.tolist(),
        "isolation_forest": iso,
        "base_low": base_low,
        "base_high": base_high,
        "segment_stats": segment_stats,
    }
    art = Path(artifact_out)
    art.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, art, compress=3)

    rep = Path(report_out)
    rep.parent.mkdir(parents=True, exist_ok=True)
    rep.write_text(json.dumps(eval_report, indent=2), encoding="utf-8")
    return eval_report


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    res = train_and_evaluate_anomaly_scorer(
        benchmark_csv=root / "ml" / "data_gen" / "output" / "anomaly_benchmark.csv",
        artifact_out=root / "backend" / "app" / "ml" / "artifacts" / "anomaly_model.joblib",
        report_out=root / "ml" / "eval_reports" / "anomaly_metrics.json",
    )
    print(json.dumps(res, indent=2))
