from decimal import Decimal

from app.tax_engine.wealth_solver import WealthReconciliationInput, reconcile_wealth


def test_wealth_reconciles_cleanly():
    res = reconcile_wealth(
        WealthReconciliationInput(
            tax_year=2027,
            opening_assets_pkr=Decimal("5000000"),
            opening_liabilities_pkr=Decimal("500000"),   # Opening net = 4,500,000
            closing_assets_pkr=Decimal("7700000"),
            closing_liabilities_pkr=Decimal("200000"),   # Closing net = 7,500,000 (+3,000,000)
            inflow_ftr_income_7033_pkr=Decimal("4800000"),
            declared_personal_expenses_7089_pkr=Decimal("1788000"),
            tax_paid_outflow_pkr=Decimal("12000"),
            bank_inferred_expense_floor_pkr=Decimal("1750000"),
        )
    )
    assert res.opening_net_wealth_pkr == Decimal("4500000.00")
    assert res.closing_net_wealth_pkr == Decimal("7500000.00")
    assert res.net_wealth_change_pkr == Decimal("3000000.00")
    assert res.unreconciled_amount_pkr == Decimal("0.00")
    assert res.reconciliation_status == "RECONCILED"
    assert res.expense_underdeclaration_flag is False
    assert res.stress_tested_status == "RECONCILED"


def test_wealth_detects_unexplained_wealth_accretion_sec111():
    res = reconcile_wealth(
        WealthReconciliationInput(
            tax_year=2027,
            opening_assets_pkr=Decimal("2000000"),
            closing_assets_pkr=Decimal("6000000"),  # +4,000,000 growth
            inflow_normal_income_7031_pkr=Decimal("3000000"),
            declared_personal_expenses_7089_pkr=Decimal("1000000"),
        )
    )
    # Inflows - Outflows = 2M, Wealth Change = 4M -> -2M Sec 111 risk
    assert res.unreconciled_amount_pkr == Decimal("-2000000.00")
    assert res.reconciliation_status == "UNEXPLAINED_WEALTH_GAIN_SEC111_RISK"


def test_wealth_detects_unaccounted_outflow_or_missing_asset():
    res = reconcile_wealth(
        WealthReconciliationInput(
            tax_year=2027,
            opening_assets_pkr=Decimal("2000000"),
            closing_assets_pkr=Decimal("2500000"),  # +500k
            inflow_normal_income_7031_pkr=Decimal("3000000"),
            declared_personal_expenses_7089_pkr=Decimal("1000000"),  # Net disposable = 2M
        )
    )
    assert res.unreconciled_amount_pkr == Decimal("1500000.00")
    assert res.reconciliation_status == "UNACCOUNTED_OUTFLOW_OR_MISSING_ASSET"


def test_wealth_anti_plug_exposes_underdeclared_personal_expenses():
    # Taxpayer forces declared reconciliation to 0 by plugging fake low expenses (300k),
    # while ML bank classification proves Rs 1,200,000 of real living & utility outflows!
    res = reconcile_wealth(
        WealthReconciliationInput(
            tax_year=2027,
            opening_assets_pkr=Decimal("1000000"),
            closing_assets_pkr=Decimal("3700000"),  # +2,700,000
            inflow_ftr_income_7033_pkr=Decimal("3000000"),
            declared_personal_expenses_7089_pkr=Decimal("300000"),  # Artificially plugged to match!
            bank_inferred_expense_floor_pkr=Decimal("1200000"),
        )
    )
    assert res.unreconciled_amount_pkr == Decimal("0.00")
    assert res.reconciliation_status == "RECONCILED"
    assert res.expense_underdeclaration_flag is True
    assert res.expense_floor_shortfall_pkr == Decimal("900000.00")
    assert res.stress_tested_unreconciled_pkr == Decimal("-900000.00")
    assert res.stress_tested_status == "UNEXPLAINED_WEALTH_GAIN_SEC111_RISK"
    assert any("Anti-Plug Alert" in w for w in res.warnings)


def test_wealth_within_one_rupee_rounding_tolerance():
    res = reconcile_wealth(
        WealthReconciliationInput(
            tax_year=2027,
            opening_assets_pkr=Decimal("1000000"),
            closing_assets_pkr=Decimal("1500000.50"),
            inflow_normal_income_7031_pkr=Decimal("1000000"),
            declared_personal_expenses_7089_pkr=Decimal("500000"),
        )
    )
    assert res.reconciliation_status == "RECONCILED"
