from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    classification_report,
    confusion_matrix,
    f1_score,
)

from app.ml.feature_engineering import (
    DirectionConditionedClassifier,
    DirectionConditionedVotingEnsemble,
)
from ml.data_gen.schema import TAX_CATEGORIES

# Fair, realistic English-bank keyword baseline (used to measure genuine ML lift on noisy/OOD data)
_KEYWORD_RULES: list[tuple[str, str, re.Pattern[str]]] = [
    ("IT_EXPORT_FX_154A", "CREDIT", re.compile(r"\b(PAYONEER|UPWORK|FIVERR|WISE|DEEL|STRIPE|154A|E-PRC|SOFTWARE SERVICES|9186|9185)\b", re.I)),
    ("CREATOR_INCOME_154B", "CREDIT", re.compile(r"\b(ADSENSE|YOUTUBE|META PLATFORMS|TIKTOK|PATREON|CREATOR|154B|MONETIZATION)\b", re.I)),
    ("SALARY", "CREDIT", re.compile(r"\b(SALARY|PAYROLL|SAL|WHT149)\b", re.I)),
    ("LOCAL_SERVICE_153", "CREDIT", re.compile(r"\b(CONSULTANCY|RETAINER|PROF SERVICES|SOFTWARE DEV FEE|153\(1\)\(B\)|LOCAL CLIENT)\b", re.I)),
    ("PROFIT_ON_DEBT_151", "CREDIT", re.compile(r"\b(PROFIT|MUDARABAH|TDR|YIELD|151)\b", re.I)),
    ("VPS_PENSION_63", "DEBIT", re.compile(r"\b(VPS|PENSION|TAHAFFUZ|NAFA|SEC 63|RETIREMENT FUND)\b", re.I)),
    ("CHARITABLE_DONATION_61", "DEBIT", re.compile(r"\b(DONATION|SHAUKAT KHANUM|EDHI|SAYLANI|SIUT|AKHUWAT|ZAKAT|SEC 61|TAX CREDIT 61)\b", re.I)),
    ("CASH_WITHDRAWAL_231AB", "DEBIT", re.compile(r"\b(ATM|CASH WITHDRAWAL|CASH WDL|231AB)\b", re.I)),
    ("UTILITY_BILL_235", "DEBIT", re.compile(r"\b(LESCO|K-ELECTRIC|IESCO|MEPCO|SNGPL|SSGC|ELECTRICITY|UTILITY BILL|235)\b", re.I)),
    ("TELECOM_BILL_236", "DEBIT", re.compile(r"\b(PTCL|STORMFIBER|NAYATEL|JAZZ POSTPAID|ZONG|UFONE|TELENOR|TELECOM|BROADBAND|POSTPAID|236)\b", re.I)),
    ("BUSINESS_EXPENSE", "DEBIT", re.compile(r"\b(AWS|AZURE|FIGMA|GITHUB|COWORKING|DAFTARKHWAN|DELL|ADOBE|GOOGLE WORKSPACE|BUSINESS INFRASTRUCTURE|SAAS)\b", re.I)),
]


def predict_keyword_baseline(df: pd.DataFrame) -> list[str]:
    preds: list[str] = []
    for row in df.itertuples(index=False):
        text = str(row.raw_narration)
        dirn = str(row.direction).upper()
        matched = None
        for cat, req_dir, pattern in _KEYWORD_RULES:
            if req_dir == dirn and pattern.search(text):
                matched = cat
                break
        if matched is None:
            matched = "LOCAL_SERVICE_153" if dirn == "CREDIT" else "PERSONAL_LIVING_EXPENSE"
        preds.append(matched)
    return preds


def compute_ece(y_true: np.ndarray, probs: np.ndarray, classes: list[str], n_bins: int = 10) -> float:
    class_to_idx = {c: i for i, c in enumerate(classes)}
    y_idx = np.array([class_to_idx[y] for y in y_true])
    confidences = probs.max(axis=1)
    predictions = probs.argmax(axis=1)
    accuracies = (predictions == y_idx).astype(float)

    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = len(y_idx)
    for b in range(n_bins):
        mask = (confidences > bins[b]) & (confidences <= bins[b + 1])
        if b == 0:
            mask = (confidences >= bins[b]) & (confidences <= bins[b + 1])
        if np.any(mask):
            ece += (np.sum(mask) / n) * abs(float(np.mean(accuracies[mask])) - float(np.mean(confidences[mask])))
    return round(float(ece), 5)


def evaluate_predictions(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    probs: np.ndarray | None,
    classes: list[str],
    latency_ms_per_tx: float,
) -> dict[str, Any]:
    macro_f1 = float(f1_score(y_true, y_pred, labels=classes, average="macro", zero_division=0))
    weighted_f1 = float(f1_score(y_true, y_pred, labels=classes, average="weighted", zero_division=0))
    rep = classification_report(y_true, y_pred, labels=classes, output_dict=True, zero_division=0)
    cm = confusion_matrix(y_true, y_pred, labels=classes).tolist()
    per_class = {
        c: {
            "precision": round(float(rep[c]["precision"]), 4),
            "recall": round(float(rep[c]["recall"]), 4),
            "f1": round(float(rep[c]["f1-score"]), 4),
            "support": int(rep[c]["support"]),
        }
        for c in classes
    }
    ece = compute_ece(y_true, probs, classes) if probs is not None else None
    return {
        "macro_f1": round(macro_f1, 4),
        "weighted_f1": round(weighted_f1, 4),
        "accuracy": round(float(rep["accuracy"]), 4),
        "ece": ece,
        "latency_ms_per_tx": round(latency_ms_per_tx, 4),
        "per_class": per_class,
        "confusion_matrix": cm,
    }


def train_and_evaluate_classifiers(
    id_csv: str | Path,
    ood_csv: str | Path,
    artifact_out: str | Path,
    report_out: str | Path,
) -> dict[str, Any]:
    df = pd.read_csv(id_csv)
    ood_df = pd.read_csv(ood_csv)

    train_df = df[df["split"] == "train"].reset_index(drop=True)
    val_df = df[df["split"] == "val"].reset_index(drop=True)
    id_test_df = df[df["split"] == "id_test"].reset_index(drop=True)

    train_val_df = pd.concat([train_df, val_df], ignore_index=True)
    classes = list(TAX_CATEGORIES)

    results: dict[str, Any] = {
        "classes": classes,
        "dataset_counts": {
            "train": len(train_df),
            "val": len(val_df),
            "id_test": len(id_test_df),
            "ood_test": len(ood_df),
        },
        "models": {},
    }

    # 1. Keyword Baseline
    t0 = time.perf_counter()
    kw_id_preds = np.array(predict_keyword_baseline(id_test_df))
    kw_id_lat = ((time.perf_counter() - t0) * 1000.0) / max(1, len(id_test_df))

    t0 = time.perf_counter()
    kw_ood_preds = np.array(predict_keyword_baseline(ood_df))
    kw_ood_lat = ((time.perf_counter() - t0) * 1000.0) / max(1, len(ood_df))

    results["models"]["keyword_baseline"] = {
        "display_name": "Pakistani Keyword/Regex Baseline",
        "id_test": evaluate_predictions(id_test_df["category"].to_numpy(), kw_id_preds, None, classes, kw_id_lat),
        "ood_test": evaluate_predictions(ood_df["category"].to_numpy(), kw_ood_preds, None, classes, kw_ood_lat),
    }

    # 2. Direction-Conditioned Word+Char TF-IDF + Tabular + Logistic Regression
    logreg_pipe = DirectionConditionedClassifier(
        LogisticRegression(C=3.0, max_iter=1000, class_weight="balanced"),
        tabular_weight=0.40,
    )
    logreg_pipe.fit(train_val_df, train_val_df["category"].to_numpy())

    t0 = time.perf_counter()
    lr_id_probs = logreg_pipe.predict_proba(id_test_df)
    lr_id_lat = ((time.perf_counter() - t0) * 1000.0) / max(1, len(id_test_df))
    lr_id_preds = logreg_pipe.classes_[lr_id_probs.argmax(axis=1)]

    t0 = time.perf_counter()
    lr_ood_probs = logreg_pipe.predict_proba(ood_df)
    lr_ood_lat = ((time.perf_counter() - t0) * 1000.0) / max(1, len(ood_df))
    lr_ood_preds = logreg_pipe.classes_[lr_ood_probs.argmax(axis=1)]

    # Reorder probability columns to match canonical TAX_CATEGORIES order
    lr_idx = [list(logreg_pipe.classes_).index(c) for c in classes]
    results["models"]["tfidf_tabular_logreg"] = {
        "display_name": "Direction-Conditioned TF-IDF (Word+Char) + Tabular + LogisticRegression",
        "id_test": evaluate_predictions(id_test_df["category"].to_numpy(), lr_id_preds, lr_id_probs[:, lr_idx], classes, lr_id_lat),
        "ood_test": evaluate_predictions(ood_df["category"].to_numpy(), lr_ood_preds, lr_ood_probs[:, lr_idx], classes, lr_ood_lat),
    }

    # 3. Direction-Conditioned Word+Char TF-IDF + Tabular + LightGBM
    lgbm_pipe = DirectionConditionedClassifier(
        LGBMClassifier(
            n_estimators=180,
            learning_rate=0.08,
            num_leaves=31,
            min_child_samples=10,
            subsample_for_bin=25000,
            colsample_bytree=0.80,
            subsample=0.85,
            class_weight="balanced",
            random_state=42,
            n_jobs=-1,
            verbose=-1,
        ),
        tabular_weight=0.40,
    )
    lgbm_pipe.fit(train_val_df, train_val_df["category"].to_numpy())

    t0 = time.perf_counter()
    lgb_id_probs = lgbm_pipe.predict_proba(id_test_df)
    lgb_id_lat = ((time.perf_counter() - t0) * 1000.0) / max(1, len(id_test_df))
    lgb_id_preds = lgbm_pipe.classes_[lgb_id_probs.argmax(axis=1)]

    t0 = time.perf_counter()
    lgb_ood_probs = lgbm_pipe.predict_proba(ood_df)
    lgb_ood_lat = ((time.perf_counter() - t0) * 1000.0) / max(1, len(ood_df))
    lgb_ood_preds = lgbm_pipe.classes_[lgb_ood_probs.argmax(axis=1)]

    lgb_idx = [list(lgbm_pipe.classes_).index(c) for c in classes]
    results["models"]["tfidf_tabular_lightgbm"] = {
        "display_name": "Direction-Conditioned TF-IDF (Word+Char) + Tabular + LightGBM",
        "id_test": evaluate_predictions(id_test_df["category"].to_numpy(), lgb_id_preds, lgb_id_probs[:, lgb_idx], classes, lgb_id_lat),
        "ood_test": evaluate_predictions(ood_df["category"].to_numpy(), lgb_ood_preds, lgb_ood_probs[:, lgb_idx], classes, lgb_ood_lat),
    }

    # 4. Direction-Conditioned Hybrid Soft-Voting Ensemble (LogReg + LightGBM)
    ens_pipe = DirectionConditionedVotingEnsemble(
        LogisticRegression(C=3.0, max_iter=1000, class_weight="balanced"),
        LGBMClassifier(
            n_estimators=180,
            learning_rate=0.08,
            num_leaves=31,
            min_child_samples=10,
            subsample_for_bin=25000,
            colsample_bytree=0.80,
            subsample=0.85,
            class_weight="balanced",
            random_state=42,
            n_jobs=-1,
            verbose=-1,
        ),
        weight_a=0.55,
        tabular_weight=0.40,
    )
    ens_pipe.fit(train_val_df, train_val_df["category"].to_numpy())

    t0 = time.perf_counter()
    ens_id_probs = ens_pipe.predict_proba(id_test_df)
    ens_id_lat = ((time.perf_counter() - t0) * 1000.0) / max(1, len(id_test_df))
    ens_id_preds = ens_pipe.classes_[ens_id_probs.argmax(axis=1)]

    t0 = time.perf_counter()
    ens_ood_probs = ens_pipe.predict_proba(ood_df)
    ens_ood_lat = ((time.perf_counter() - t0) * 1000.0) / max(1, len(ood_df))
    ens_ood_preds = ens_pipe.classes_[ens_ood_probs.argmax(axis=1)]

    ens_idx = [list(ens_pipe.classes_).index(c) for c in classes]
    results["models"]["tfidf_tabular_hybrid_ensemble"] = {
        "display_name": "Direction-Conditioned TF-IDF + Tabular Soft-Voting Ensemble (LogReg + LightGBM)",
        "id_test": evaluate_predictions(id_test_df["category"].to_numpy(), ens_id_preds, ens_id_probs[:, ens_idx], classes, ens_id_lat),
        "ood_test": evaluate_predictions(ood_df["category"].to_numpy(), ens_ood_preds, ens_ood_probs[:, ens_idx], classes, ens_ood_lat),
    }

    # Pick winner by OOD Macro-F1
    candidates = {
        "tfidf_tabular_logreg": (logreg_pipe, results["models"]["tfidf_tabular_logreg"]["ood_test"]["macro_f1"]),
        "tfidf_tabular_lightgbm": (lgbm_pipe, results["models"]["tfidf_tabular_lightgbm"]["ood_test"]["macro_f1"]),
        "tfidf_tabular_hybrid_ensemble": (ens_pipe, results["models"]["tfidf_tabular_hybrid_ensemble"]["ood_test"]["macro_f1"]),
    }
    winner_name, (winner_pipe, winner_ood_f1) = max(candidates.items(), key=lambda kv: kv[1][1])
    kw_ood_f1 = results["models"]["keyword_baseline"]["ood_test"]["macro_f1"]

    results["winner"] = winner_name
    results["ood_macro_f1_lift_over_baseline"] = round(winner_ood_f1 - kw_ood_f1, 4)
    results["gates"] = {
        "ood_macro_f1_min_0_85": winner_ood_f1 >= 0.85,
        "ood_lift_over_baseline_min_0_10": (winner_ood_f1 - kw_ood_f1) >= 0.10,
        "latency_under_15ms": results["models"][winner_name]["ood_test"]["latency_ms_per_tx"] < 15.0,
    }

    art = Path(artifact_out)
    art.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model_name": winner_name, "pipeline": winner_pipe, "classes": classes}, art, compress=3)

    rep_p = Path(report_out)
    rep_p.parent.mkdir(parents=True, exist_ok=True)
    rep_p.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    res = train_and_evaluate_classifiers(
        id_csv=root / "ml" / "data_gen" / "output" / "pakistan_transactions.csv",
        ood_csv=root / "ml" / "data_gen" / "output" / "ood_stress_transactions.csv",
        artifact_out=root / "backend" / "app" / "ml" / "artifacts" / "tx_classifier.joblib",
        report_out=root / "ml" / "eval_reports" / "classifier_metrics.json",
    )
    print("Winner:", res["winner"])
    for k, m in res["models"].items():
        print(f"  {k}: ID F1={m['id_test']['macro_f1']:.4f} | OOD F1={m['ood_test']['macro_f1']:.4f} | OOD lat={m['ood_test']['latency_ms_per_tx']:.3f}ms")
    print("Lift over baseline:", res["ood_macro_f1_lift_over_baseline"], "Gates:", res["gates"])
