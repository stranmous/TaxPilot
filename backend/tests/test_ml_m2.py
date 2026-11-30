import csv
import json
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.db.models import RiskAssessment
from app.ml.classifier_runtime import TxClassifyInput, classify_transactions
from app.ml.forecaster import TaxForecastRequest, forecast_year_end_tax
from app.ml.risk_scorer import RiskScoreInput, score_compliance_risk
from app.tax_engine.calculator import TaxComputationInput, calculate_tax

_ROOT = Path(__file__).resolve().parents[2]
_EVAL_DIR = _ROOT / "ml" / "eval_reports"


def test_ml_eval_reports_exist_and_pass_gates():
    cls_rep = json.loads((_EVAL_DIR / "classifier_metrics.json").read_text(encoding="utf-8"))
    fc_rep = json.loads((_EVAL_DIR / "forecaster_metrics.json").read_text(encoding="utf-8"))
    anom_rep = json.loads((_EVAL_DIR / "anomaly_metrics.json").read_text(encoding="utf-8"))

    assert all(cls_rep["gates"].values()), f"Classifier gates failed: {cls_rep['gates']}"
    assert all(fc_rep["gates"].values()), f"Forecaster gates failed: {fc_rep['gates']}"
    assert all(anom_rep["gates"].values()), f"Anomaly gates failed: {anom_rep['gates']}"


def test_classifier_runtime_id_and_noisy_narrations():
    samples = [
        TxClassifyInput(
            raw_narration="SALARY CREDIT SYSTEMS LIMITED PAYROLL LHR TX123456",
            amount_pkr=350000,
            direction="CREDIT",
            tx_date="2026-11-01",
            bank_or_wallet="HBL",
        ),
        TxClassifyInput(
            raw_narration="INWARD FX REMITTANCE PAYONEER PRC SBP-9186 USD 2500",
            amount_pkr=700000,
            direction="CREDIT",
            tx_date="2026-11-12",
            bank_or_wallet="Meezan Bank",
        ),
        TxClassifyInput(
            raw_narration="1LINK UTILITY BILL LESCO ELECTRICITY ADV TAX 235",
            amount_pkr=18500,
            direction="DEBIT",
            tx_date="2026-11-18",
            bank_or_wallet="HBL",
        ),
        TxClassifyInput(
            raw_narration="VPS PENSION CONTRIBUTION AL-MEEZAN MEEZAN TAHAFFUZ SEC 63",
            amount_pkr=100000,
            direction="DEBIT",
            tx_date="2026-11-20",
            bank_or_wallet="Meezan Bank",
        ),
        TxClassifyInput(
            raw_narration="PYNR*REM9186 FREELANCE SOFTWARE EXP",
            amount_pkr=520000,
            direction="CREDIT",
            tx_date="2026-11-14",
            bank_or_wallet="BankIslami",
        ),
    ]
    preds = classify_transactions(samples)
    assert len(preds) == 5
    assert preds[0].predicted_category == "SALARY"
    assert preds[1].predicted_category == "IT_EXPORT_FX_154A"
    assert preds[2].predicted_category == "UTILITY_BILL_235"
    assert preds[3].predicted_category == "VPS_PENSION_63"
    assert preds[4].predicted_category == "IT_EXPORT_FX_154A"
    assert all(0.0 <= p.confidence <= 1.0 and len(p.top_3) == 3 for p in preds)


def test_forecaster_monotonicity_deterministic_tax_and_slab_jump():
    # Salaried earner at 380k/mo for 5 months (YTD = 1.9M -> 11% slab), projected ~4.56M -> 29% slab!
    req = TaxForecastRequest(
        tax_year=2027,
        segment="SALARIED",
        ytd_monthly_inflows_pkr=[380000, 380000, 380000, 380000, 380000],
        tax_already_paid_or_withheld_pkr=120000,
    )
    fc = forecast_year_end_tax(req)

    assert fc.months_observed == 5
    assert fc.months_remaining == 7
    assert fc.projected_income_p025_pkr <= fc.projected_income_p10_pkr <= fc.projected_income_p50_pkr
    assert fc.projected_income_p50_pkr <= fc.projected_income_p90_pkr <= fc.projected_income_p975_pkr
    assert fc.projected_tax_p10_pkr <= fc.projected_tax_p50_pkr <= fc.projected_tax_p90_pkr
    assert fc.slab_jump_warning is True
    assert fc.projected_p50_marginal_rate > fc.ytd_marginal_rate

    # Verify zero LLM tax math: matches deterministic calculator identically
    det = calculate_tax(
        TaxComputationInput(tax_year=2027, salary_income_pkr=fc.projected_income_p50_pkr)
    )
    assert fc.projected_tax_p50_pkr == det.total_tax_chargeable_pkr


def test_risk_scorer_clean_vs_injected_red_flags():
    clean = score_compliance_risk(
        RiskScoreInput(
            tax_year=2027,
            segment="FREELANCER_IT",
            expense_to_revenue_ratio=0.12,
            cash_withdrawal_to_income_ratio=0.08,
            sec116_declared_gap_ratio=0.0,
            bank_floor_plug_ratio=0.0,
            wht_to_total_tax_ratio=1.0,
            monthly_inflow_cv=0.15,
            fx_to_total_income_ratio=0.95,
            unmatched_prc_ratio=0.0,
            round_number_tx_ratio=0.10,
            half_year_turnover_to_100m_ratio=0.05,
        )
    )
    assert clean.risk_band == "LOW"
    assert len(clean.statutory_red_flags) == 0

    risky = score_compliance_risk(
        RiskScoreInput(
            tax_year=2027,
            segment="FREELANCER_IT",
            expense_to_revenue_ratio=0.72,
            cash_withdrawal_to_income_ratio=0.45,
            sec116_declared_gap_ratio=0.28,
            bank_floor_plug_ratio=0.35,
            wht_to_total_tax_ratio=0.15,
            monthly_inflow_cv=0.80,
            fx_to_total_income_ratio=0.90,
            unmatched_prc_ratio=0.75,
            round_number_tx_ratio=0.65,
            half_year_turnover_to_100m_ratio=1.25,
            has_sbp_9471_code=True,
            expired_pseb_claimed_025=True,
        )
    )
    assert risky.risk_band == "HIGH"
    assert risky.overall_score >= 70.0
    flag_codes = {f.flag_code for f in risky.statutory_red_flags}
    assert "SBP_9471_HOME_REMITTANCE_MISCLASSIFICATION" in flag_codes
    assert "SEC116_EXPENSE_PLUG_BELOW_BANK_FLOOR" in flag_codes
    assert "SEC165AB_CENTRAL_DATA_HUB_100M_THRESHOLD" in flag_codes
    assert len(risky.ml_attributions) > 0


def test_analytics_api_endpoints(client):
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "mluser@example.pk",
            "password": "StrongPassword123!",
            "full_name": "Zainab Noor",
        },
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    c_resp = client.post(
        "/api/v1/analytics/classify",
        headers=headers,
        json={
            "transactions": [
                {
                    "raw_narration": "IBFT CR UPWORK ESCROW SBP-9186 USD 1500",
                    "amount_pkr": 420000,
                    "direction": "CREDIT",
                    "tx_date": "2026-11-10",
                    "bank_or_wallet": "Meezan Bank",
                }
            ]
        },
    )
    assert c_resp.status_code == 200
    assert c_resp.json()[0]["predicted_category"] == "IT_EXPORT_FX_154A"

    f_resp = client.post(
        "/api/v1/analytics/forecast",
        headers=headers,
        json={
            "tax_year": 2027,
            "segment": "FREELANCER_IT",
            "ytd_monthly_inflows_pkr": [450000, 480000, 420000, 510000, 490000],
            "is_pseb_registered": True,
        },
    )
    assert f_resp.status_code == 200
    assert Decimal(f_resp.json()["projected_income_p50_pkr"]) > Decimal("4000000")

    r_resp = client.post(
        "/api/v1/analytics/risk-score",
        headers=headers,
        json={
            "tax_year": 2027,
            "segment": "FREELANCER_IT",
            "has_sbp_9471_code": True,
            "unmatched_prc_ratio": 0.6,
            "fx_to_total_income_ratio": 0.9,
        },
    )
    assert r_resp.status_code == 200
    assert r_resp.json()["risk_band"] in ("MEDIUM", "HIGH")

    ev_resp = client.get("/api/v1/analytics/eval-metrics", headers=headers)
    assert ev_resp.status_code == 200
    assert ev_resp.json()["classifier"] is not None
    assert ev_resp.json()["forecaster"] is not None
    assert ev_resp.json()["anomaly_scorer"] is not None

    verify = client.get("/api/v1/security/audit-log/verify", headers=headers)
    assert verify.status_code == 200
    assert verify.json()["valid"] is True


def test_zero_ood_leakage_in_datasets_and_features():
    import sys

    if str(_ROOT) not in sys.path:
        sys.path.insert(0, str(_ROOT))
    from ml.data_gen import ood_stress_gen, pakistan_profiles

    entity_pairs = [
        (pakistan_profiles.ID_BANKS, ood_stress_gen.OOD_BANKS),
        (pakistan_profiles.EMPLOYERS, ood_stress_gen.OOD_EMPLOYERS),
        (pakistan_profiles.FX_PLATFORMS, ood_stress_gen.OOD_FX),
        (pakistan_profiles.CREATOR_PLATFORMS, ood_stress_gen.OOD_CREATOR),
        (pakistan_profiles.LOCAL_CLIENTS, ood_stress_gen.OOD_CLIENTS),
        (pakistan_profiles.UTILITY_PROVIDERS, ood_stress_gen.OOD_UTILITY),
        (pakistan_profiles.TELCO_PROVIDERS, ood_stress_gen.OOD_TELCO),
        (pakistan_profiles.LIVING_MERCHANTS, ood_stress_gen.OOD_LIVING),
        (pakistan_profiles.BIZ_VENDORS, ood_stress_gen.OOD_BIZ),
        (pakistan_profiles.NPOS, ood_stress_gen.OOD_NPOS),
        (pakistan_profiles.VPS_FUNDS, ood_stress_gen.OOD_VPS),
    ]
    for id_list, ood_list in entity_pairs:
        id_norm = {s.upper().strip() for s in id_list}
        ood_norm = {s.upper().strip() for s in ood_list}
        assert id_norm.isdisjoint(ood_norm), f"Entity overlap found: {id_norm & ood_norm}"

    fe_source = (_ROOT / "backend" / "app" / "ml" / "feature_engineering.py").read_text(encoding="utf-8")
    for leaked_tok in ("PYNR", "UPWK", "FVRR", "BAHR", "zindigi", "upaisa"):
        assert leaked_tok not in fe_source, f"OOD-specific token {leaked_tok} leaked into feature_engineering.py"

    # Profile IDs must be strictly disjoint across splits, and OOD narrations disjoint from train+val
    id_csv = _ROOT / "ml" / "data_gen" / "output" / "pakistan_transactions.csv"
    ood_csv = _ROOT / "ml" / "data_gen" / "output" / "ood_stress_transactions.csv"
    split_profiles: dict[str, set[str]] = {"train": set(), "val": set(), "id_test": set()}
    train_narrations: set[str] = set()
    with id_csv.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            split_profiles[row["split"]].add(row["profile_id"])
            if row["split"] in ("train", "val"):
                train_narrations.add(row["raw_narration"].strip().lower())

    assert split_profiles["train"].isdisjoint(split_profiles["val"])
    assert split_profiles["train"].isdisjoint(split_profiles["id_test"])
    assert split_profiles["val"].isdisjoint(split_profiles["id_test"])

    with ood_csv.open("r", encoding="utf-8") as f:
        ood_narrations = {row["raw_narration"].strip().lower() for row in csv.DictReader(f)}
    assert train_narrations.isdisjoint(ood_narrations)


def test_ml_runtime_edge_cases_and_validation():
    # Empty batch & lowercase direction & invalid direction
    assert classify_transactions([]) == []
    lower_res = classify_transactions([
        TxClassifyInput(
            raw_narration="INWARD FX REMITTANCE PAYONEER PRC SBP-9186 USD 1000",
            amount_pkr=280000,
            direction="credit",
        )
    ])
    assert lower_res[0].predicted_category == "IT_EXPORT_FX_154A"

    with pytest.raises(ValidationError):
        TxClassifyInput(raw_narration="TEST", amount_pkr=100, direction="INVALID")

    # Forecaster k=1, k=12, all-zero inflows, non-PSEB IT freelancer, and negative/NaN rejection
    fc_1 = forecast_year_end_tax(TaxForecastRequest(tax_year=2027, segment="SALARIED", ytd_monthly_inflows_pkr=[250000]))
    assert fc_1.months_observed == 1
    assert fc_1.months_remaining == 11
    assert fc_1.projected_income_p10_pkr <= fc_1.projected_income_p50_pkr <= fc_1.projected_income_p90_pkr

    fc_12 = forecast_year_end_tax(TaxForecastRequest(tax_year=2027, segment="SALARIED", ytd_monthly_inflows_pkr=[250000] * 12))
    assert fc_12.months_remaining == 0
    assert fc_12.projected_income_p50_pkr == Decimal("3000000.00")
    assert fc_12.projected_income_p10_pkr == fc_12.projected_income_p90_pkr == Decimal("3000000.00")

    fc_zero = forecast_year_end_tax(TaxForecastRequest(tax_year=2027, segment="SALARIED", ytd_monthly_inflows_pkr=[0, 0, 0]))
    assert fc_zero.projected_income_p50_pkr == Decimal("0.00")
    assert fc_zero.projected_tax_p50_pkr == Decimal("0.00")

    fc_non_pseb = forecast_year_end_tax(
        TaxForecastRequest(
            tax_year=2027,
            segment="FREELANCER_IT",
            is_pseb_registered=False,
            ytd_monthly_inflows_pkr=[400000, 400000, 400000, 400000, 400000],
        )
    )
    assert fc_non_pseb.slab_jump_warning is False
    assert "1.0% (Non-PSEB)" in fc_non_pseb.slab_jump_message

    with pytest.raises(ValidationError):
        TaxForecastRequest(tax_year=2027, segment="SALARIED", ytd_monthly_inflows_pkr=[-5000, 100000])
    with pytest.raises(ValidationError):
        TaxForecastRequest(tax_year=2027, segment="SALARIED", ytd_monthly_inflows_pkr=[float("nan")])


def test_analytics_api_auth_validation_and_persist_false(client, db_session):
    # Unauthenticated requests rejected with 401
    assert client.post("/api/v1/analytics/classify", json={"transactions": []}).status_code == 401
    assert client.post("/api/v1/analytics/forecast", json={"ytd_monthly_inflows_pkr": [100000]}).status_code == 401
    assert client.post("/api/v1/analytics/risk-score", json={}).status_code == 401
    assert client.get("/api/v1/analytics/eval-metrics").status_code == 401

    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "mlaudit@example.pk",
            "password": "StrongPassword123!",
            "full_name": "Bilal Raza",
        },
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # Validation checks (422)
    assert client.post(
        "/api/v1/analytics/classify",
        headers=headers,
        json={"transactions": [{"raw_narration": "X", "amount_pkr": 100, "direction": "CR"}]},
    ).status_code == 422
    assert client.post(
        "/api/v1/analytics/classify",
        headers=headers,
        json={"transactions": [], "review_threshold": 1.5},
    ).status_code == 422
    assert client.post(
        "/api/v1/analytics/classify",
        headers=headers,
        json={"transactions": [{"raw_narration": "X", "amount_pkr": 10, "direction": "DEBIT"}] * 501},
    ).status_code == 422
    assert client.post(
        "/api/v1/analytics/forecast",
        headers=headers,
        json={"tax_year": 2025, "ytd_monthly_inflows_pkr": [100000]},
    ).status_code == 422
    assert client.post(
        "/api/v1/analytics/risk-score",
        headers=headers,
        json={"tax_year": 2025},
    ).status_code == 422

    # persist=false on /risk-score writes neither RiskAssessment nor AuditLog row
    before_audit = len(client.get("/api/v1/security/audit-log", headers=headers).json())
    r_np = client.post("/api/v1/analytics/risk-score?persist=false", headers=headers, json={"tax_year": 2027})
    assert r_np.status_code == 200
    after_audit = len(client.get("/api/v1/security/audit-log", headers=headers).json())
    assert after_audit == before_audit
    assert db_session.query(RiskAssessment).count() == 0

    # /classify logs TX_CLASSIFIED audit event cleanly without storing raw narration
    c_resp = client.post(
        "/api/v1/analytics/classify",
        headers=headers,
        json={"transactions": [{"raw_narration": "ATM CASH WITHDRAWAL HBL LHR", "amount_pkr": 25000, "direction": "DEBIT"}]},
    )
    assert c_resp.status_code == 200
    logs = client.get("/api/v1/security/audit-log", headers=headers).json()
    assert logs[0]["action"] == "TX_CLASSIFIED"


def test_retail_living_expense_guard_prevents_231ab_misclassification():
    preds = classify_transactions([
        TxClassifyInput(raw_narration="CARREFOUR & FAMILY LIVING EXPENSES LAHORE", amount_pkr=185000, direction="DEBIT"),
        TxClassifyInput(raw_narration="METRO CASH & CARRY GROCERIES HOUSEHOLD LHR", amount_pkr=65000, direction="DEBIT"),
        TxClassifyInput(raw_narration="NAHEED SUPERMARKET & FAMILY LIVING KHI", amount_pkr=240000, direction="DEBIT"),
        TxClassifyInput(raw_narration="SAFA GOLD MALL & HOUSEHOLD EXPENSES ISB", amount_pkr=210000, direction="DEBIT"),
        TxClassifyInput(raw_narration="ATM CASH WITHDRAWAL HBL GULBERG LHR", amount_pkr=185000, direction="DEBIT"),
    ])
    for i in range(4):
        assert preds[i].predicted_category == "PERSONAL_LIVING_EXPENSE"
        assert preds[i].suggested_tax_section == "WEALTH_7089"
    assert preds[4].predicted_category == "CASH_WITHDRAWAL_231AB"
