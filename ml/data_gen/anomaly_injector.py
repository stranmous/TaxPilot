from __future__ import annotations

import csv
import random
from pathlib import Path

from ml.data_gen.schema import SEGMENTS

ANOMALY_FEATURE_NAMES: tuple[str, ...] = (
    "expense_to_revenue_ratio",
    "cash_withdrawal_to_income_ratio",
    "sec116_declared_gap_ratio",
    "bank_floor_plug_ratio",
    "wht_to_total_tax_ratio",
    "monthly_inflow_cv",
    "fx_to_total_income_ratio",
    "unmatched_prc_ratio",
    "round_number_tx_ratio",
    "half_year_turnover_to_100m_ratio",
)


def _sample_clean_profile(rng: random.Random, idx: int) -> dict[str, object]:
    seg = rng.choice(SEGMENTS)
    exp_ratio = rng.uniform(0.05, 0.35) if seg != "SALARIED" else rng.uniform(0.0, 0.04)
    fx_ratio = rng.uniform(0.65, 1.0) if seg == "FREELANCER_IT" else (rng.uniform(0.0, 0.25) if seg != "SALARIED" else 0.0)
    return {
        "case_id": f"ANOM-CLEAN-{idx:04d}",
        "segment": seg,
        "is_anomaly": 0,
        "anomaly_type": "CLEAN",
        "expense_to_revenue_ratio": round(exp_ratio, 4),
        "cash_withdrawal_to_income_ratio": round(rng.uniform(0.03, 0.24), 4),
        "sec116_declared_gap_ratio": round(rng.uniform(0.0, 0.015), 4),
        "bank_floor_plug_ratio": round(rng.uniform(0.0, 0.06), 4),
        "wht_to_total_tax_ratio": round(rng.uniform(0.60, 1.05), 4),
        "monthly_inflow_cv": round(rng.uniform(0.05, 0.32), 4),
        "fx_to_total_income_ratio": round(fx_ratio, 4),
        "unmatched_prc_ratio": round(rng.uniform(0.0, 0.04) if fx_ratio > 0 else 0.0, 4),
        "round_number_tx_ratio": round(rng.uniform(0.05, 0.28), 4),
        "half_year_turnover_to_100m_ratio": round(rng.uniform(0.01, 0.25), 4),
        # Deterministic statutory red-flag context fields
        "has_sbp_9471_code": 0,
        "expired_pseb_claimed_025": 0,
        "sec154b_misrouted_ftr": 0,
        "missing_wht_evidence_flag": 0,
    }


def _sample_injected_anomaly(rng: random.Random, idx: int) -> dict[str, object]:
    row = _sample_clean_profile(rng, idx)
    row["case_id"] = f"ANOM-INJ-{idx:04d}"
    row["is_anomaly"] = 1
    mode = rng.choice([
        "SEC116_WEALTH_GAP",
        "EXPENSE_PLUG_BELOW_BANK_FLOOR",
        "MISSING_PRC_OR_9471_TRAP",
        "INFLATED_BUSINESS_EXPENSE_AND_CASH",
        "MISROUTED_154B_AND_EXPIRED_PSEB",
        "SEC165AB_HIGH_TURNOVER_MISMATCH",
    ])
    row["anomaly_type"] = mode

    if mode == "SEC116_WEALTH_GAP":
        row["sec116_declared_gap_ratio"] = round(rng.uniform(0.18, 0.68), 4)
        row["cash_withdrawal_to_income_ratio"] = round(rng.uniform(0.30, 0.65), 4)
    elif mode == "EXPENSE_PLUG_BELOW_BANK_FLOOR":
        row["bank_floor_plug_ratio"] = round(rng.uniform(0.28, 0.72), 4)
        row["round_number_tx_ratio"] = round(rng.uniform(0.45, 0.85), 4)
    elif mode == "MISSING_PRC_OR_9471_TRAP":
        row["fx_to_total_income_ratio"] = round(rng.uniform(0.65, 1.0), 4)
        row["unmatched_prc_ratio"] = round(rng.uniform(0.40, 1.0), 4)
        row["has_sbp_9471_code"] = 1
    elif mode == "INFLATED_BUSINESS_EXPENSE_AND_CASH":
        row["segment"] = "SOLO_BUSINESS_MIXED"
        row["expense_to_revenue_ratio"] = round(rng.uniform(0.76, 0.96), 4)
        row["cash_withdrawal_to_income_ratio"] = round(rng.uniform(0.48, 0.82), 4)
        row["round_number_tx_ratio"] = round(rng.uniform(0.55, 0.90), 4)
    elif mode == "MISROUTED_154B_AND_EXPIRED_PSEB":
        row["segment"] = "CREATOR"
        row["expired_pseb_claimed_025"] = 1
        row["sec154b_misrouted_ftr"] = 1
        row["wht_to_total_tax_ratio"] = round(rng.uniform(0.05, 0.25), 4)
        row["missing_wht_evidence_flag"] = 1
    else:  # SEC165AB_HIGH_TURNOVER_MISMATCH
        row["half_year_turnover_to_100m_ratio"] = round(rng.uniform(1.05, 2.40), 4)
        row["sec116_declared_gap_ratio"] = round(rng.uniform(0.12, 0.45), 4)
        row["monthly_inflow_cv"] = round(rng.uniform(0.65, 1.35), 4)

    return row


def generate_anomaly_dataset(
    output_path: str | Path,
    *,
    num_clean: int = 500,
    num_anomalies: int = 150,
    seed: int = 101,
) -> Path:
    rng = random.Random(seed)
    rows = [_sample_clean_profile(rng, i + 1) for i in range(num_clean)]
    rows.extend(_sample_injected_anomaly(rng, i + 1) for i in range(num_anomalies))
    rng.shuffle(rows)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return out


if __name__ == "__main__":
    p = Path(__file__).resolve().parent / "output" / "anomaly_benchmark.csv"
    generate_anomaly_dataset(p)
    print("Generated anomaly benchmark:", p)
