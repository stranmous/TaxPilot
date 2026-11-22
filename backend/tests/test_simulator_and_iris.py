from decimal import Decimal

from app.tax_engine.calculator import TaxComputationInput, calculate_tax
from app.tax_engine.iris_mapper import build_iris_mapping
from app.tax_engine.simulator import SimulationParams, run_simulations
from app.tax_engine.wealth_solver import WealthReconciliationInput, reconcile_wealth


def test_simulator_pseb_registration_savings():
    inp = TaxComputationInput(
        tax_year=2027,
        is_pseb_registered=False,
        exports_it_fx_pkr=Decimal("8000000"),
    )
    batch = run_simulations(inp, SimulationParams(pseb_annual_fee_pkr=Decimal("1000"), scenarios=["pseb_registration"]))
    s = batch.scenarios[0]
    assert s.applicable is True
    assert s.tax_savings_pkr == Decimal("60000.00")      # 80,000 - 20,000
    assert s.net_cash_benefit_pkr == Decimal("59000.00") # minus Rs 1,000 PSEB fee


def test_simulator_sec154a_opt_out_when_high_expenses():
    inp = TaxComputationInput(
        tax_year=2027,
        is_pseb_registered=False,
        exports_it_fx_pkr=Decimal("5000000"),  # 1% FTR = 50,000
        exports_expenses_pkr=Decimal("4500000"),  # Net 500k -> 0 slab tax!
    )
    batch = run_simulations(inp, SimulationParams(scenarios=["sec154a_opt_out"]))
    s = batch.scenarios[0]
    assert s.applicable is True
    assert s.tax_savings_pkr == Decimal("50000.00")


def test_simulator_unclaimed_wht_and_sec61_sec63_and_atl():
    inp = TaxComputationInput(
        tax_year=2027,
        is_atl_filer=False,
        salary_income_pkr=Decimal("4100000"),
        profit_on_debt_bank_pkr=Decimal("1000000"),
        foreign_card_spend_pkr=Decimal("500000"),
    )
    batch = run_simulations(inp)
    by_id = {s.scenario_id: s for s in batch.scenarios}
    assert len(by_id) == 6
    assert by_id["sec63_vps_contribution"].tax_savings_pkr > Decimal("0")
    assert by_id["sec61_charitable_donation"].tax_savings_pkr > Decimal("0")
    assert by_id["unclaimed_wht_recovery"].tax_savings_pkr == Decimal("24000.00")
    assert by_id["atl_filer_status"].net_cash_benefit_pkr > Decimal("25000.00")
    assert batch.best_scenario_id is not None


def test_iris_mapper_outputs_verified_fbr_codes():
    tax_in = TaxComputationInput(
        tax_year=2027,
        is_pseb_registered=True,
        exports_it_fx_pkr=Decimal("6000000"),
        creator_income_154b_gross_pkr=Decimal("1000000"),
        creator_expenses_pkr=Decimal("200000"),
        wht_236_telecom_paid_pkr=Decimal("9000"),
    )
    tax_res = calculate_tax(tax_in)
    wealth_in = WealthReconciliationInput(
        tax_year=2027,
        opening_assets_pkr=Decimal("2000000"),
        closing_assets_pkr=Decimal("6500000"),
        inflow_ftr_income_7033_pkr=Decimal("6000000"),
        inflow_normal_income_7031_pkr=Decimal("800000"),
        declared_personal_expenses_7089_pkr=Decimal("2235000"),
        tax_paid_outflow_pkr=Decimal("65000"),
    )
    wealth_res = reconcile_wealth(wealth_in)

    iris = build_iris_mapping(tax_in, tax_res, wealth_in, wealth_res)
    income_codes = {item.iris_code: item.amount_pkr for item in iris.income_and_computation_lines}
    ftr_codes = {item.iris_code: item.amount_pkr for item in iris.ftr_and_wht_lines}
    wealth_codes = {item.iris_code: item.amount_pkr for item in iris.wealth_statement_lines}

    assert income_codes["9100"] == Decimal("800000.00")
    assert income_codes["923192"] == Decimal("20000.00")  # 50k WHT - 30k normal tax
    assert ftr_codes["64060290"] == Decimal("15000.00")    # 0.25% PSEB IT export
    assert ftr_codes["64150002"] == Decimal("9000.00")
    assert wealth_codes["7049"] == Decimal("6800000.00")
    assert wealth_codes["7089"] == Decimal("2235000.00")
    assert wealth_codes["7090-UNREC"] == Decimal("0.00")


def test_simulator_associate_donation_reports_15_percent_cap():
    inp = TaxComputationInput(
        tax_year=2027,
        salary_income_pkr=Decimal("4000000"),
        donation_to_associate=True,
    )
    batch = run_simulations(inp, SimulationParams(scenarios=["sec61_charitable_donation"]))
    s = batch.scenarios[0]
    assert s.applicable is True
    assert "15% cap" in s.action_summary


def test_iris_mapper_splits_mixed_154a_and_tracks_opt_out_revenue():
    mixed_in = TaxComputationInput(
        tax_year=2027,
        is_pseb_registered=True,
        exports_it_fx_pkr=Decimal("4000000"),
        exports_other_fx_pkr=Decimal("1000000"),
    )
    mixed_iris = build_iris_mapping(mixed_in, calculate_tax(mixed_in))
    ftr = {item.iris_code: item.amount_pkr for item in mixed_iris.ftr_and_wht_lines}
    assert ftr["64060290"] == Decimal("10000.00")
    assert ftr["64060285"] == Decimal("10000.00")

    opt_out_in = TaxComputationInput(
        tax_year=2027,
        opt_out_154a_ftr=True,
        exports_it_fx_pkr=Decimal("3000000"),
        exports_expenses_pkr=Decimal("1000000"),
    )
    opt_out_iris = build_iris_mapping(opt_out_in, calculate_tax(opt_out_in))
    inc = {item.iris_code: item.amount_pkr for item in opt_out_iris.income_and_computation_lines}
    assert inc["3009"] == Decimal("3000000.00")
