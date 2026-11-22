from decimal import Decimal

import pytest

from app.tax_engine.calculator import TaxComputationInput, calculate_tax


@pytest.mark.parametrize(
    ("salary", "expected_tax"),
    [
        (Decimal("1"), Decimal("0.00")),
        (Decimal("600000"), Decimal("0.00")),
        (Decimal("600001"), Decimal("0.01")),
        (Decimal("1200000"), Decimal("6000.00")),
        (Decimal("2200000"), Decimal("116000.00")),
        (Decimal("3200000"), Decimal("316000.00")),   # FA2026: 116k + 20% * 1M
        (Decimal("4100000"), Decimal("541000.00")),   # FA2026: 316k + 25% * 900k
        (Decimal("5600000"), Decimal("976000.00")),   # FA2026: 541k + 29% * 1.5M
        (Decimal("7000000"), Decimal("1424000.00")),  # FA2026: 976k + 32% * 1.4M
        (Decimal("12000000"), Decimal("3174000.00")), # FA2026: 1424k + 35% * 5M
    ],
)
def test_ty2027_salaried_8_slabs_and_zero_surcharge(salary: Decimal, expected_tax: Decimal):
    res = calculate_tax(TaxComputationInput(tax_year=2027, salary_income_pkr=salary))
    assert res.taxpayer_classification == "SALARIED"
    assert res.normal_slab_tax_pkr == expected_tax
    assert res.surcharge_4ab_pkr == Decimal("0.00")


def test_ty2027_zero_income_and_slab_headroom():
    zero_res = calculate_tax(TaxComputationInput(tax_year=2027))
    assert zero_res.total_tax_chargeable_pkr == Decimal("0.00")
    assert zero_res.slab_headroom.distance_to_next_slab_pkr == Decimal("600000")

    near_jump = calculate_tax(TaxComputationInput(tax_year=2027, salary_income_pkr=Decimal("2150000")))
    assert near_jump.slab_headroom.distance_to_next_slab_pkr == Decimal("50000.00")
    assert near_jump.slab_headroom.next_marginal_rate == Decimal("0.20")


def test_ty2027_non_salaried_10_percent_surcharge_remains():
    res = calculate_tax(
        TaxComputationInput(tax_year=2027, local_business_other_gross_pkr=Decimal("12000000"))
    )
    assert res.taxpayer_classification == "NON_SALARIED"
    assert res.normal_slab_tax_pkr == Decimal("4490000.00")
    assert res.surcharge_4ab_pkr == Decimal("449000.00")


def test_75_percent_salaried_threshold_boundary():
    # Exactly 75.00% -> NON_SALARIED ("exceeds 75%")
    exact_75 = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            salary_income_pkr=Decimal("750000"),
            other_taxable_income_pkr=Decimal("250000"),
        )
    )
    assert exact_75.taxpayer_classification == "NON_SALARIED"

    # 75.01% -> SALARIED
    above_75 = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            salary_income_pkr=Decimal("750100"),
            other_taxable_income_pkr=Decimal("249900"),
        )
    )
    assert above_75.taxpayer_classification == "SALARIED"


def test_sec154a_pseb_vs_non_pseb_and_tenth_schedule_exemption():
    pseb = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            is_pseb_registered=True,
            is_atl_filer=False,  # Tenth Schedule Rule 10(ca) exempts Sec 154A
            exports_it_fx_pkr=Decimal("10000000"),
        )
    )
    assert pseb.ftr_154a_tax_pkr == Decimal("25000.00")
    assert pseb.total_wht_and_advance_paid_pkr == Decimal("25000.00")
    assert pseb.admitted_tax_payable_pkr == Decimal("0.00")

    non_pseb = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            is_pseb_registered=False,
            exports_it_fx_pkr=Decimal("10000000"),
        )
    )
    assert non_pseb.ftr_154a_tax_pkr == Decimal("100000.00")


def test_sec154a_sales_tax_condition_waived_for_pseb_only_and_opt_out():
    # PSEB IT exporter remains FTR even if sales_tax_compliant_flag=False (Sec 154A(2)(c) proviso)
    pseb = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            is_pseb_registered=True,
            sales_tax_compliant_flag=False,
            exports_it_fx_pkr=Decimal("4000000"),
        )
    )
    assert pseb.ftr_154a_income_pkr == Decimal("4000000.00")
    assert pseb.normal_taxable_income_pkr == Decimal("0.00")

    # Non-PSEB exporter with sales_tax_compliant_flag=False loses FTR -> Normal regime
    disqualified = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            is_pseb_registered=False,
            sales_tax_compliant_flag=False,
            exports_it_fx_pkr=Decimal("4000000"),
            exports_expenses_pkr=Decimal("1000000"),
        )
    )
    assert disqualified.ftr_154a_income_pkr == Decimal("0.00")
    assert disqualified.normal_taxable_income_pkr == Decimal("3000000.00")

    # Explicit Sec 154A(3) opt-out routes into normal regime with 0.25% WHT adjustable
    opted_out = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            is_pseb_registered=True,
            opt_out_154a_ftr=True,
            exports_it_fx_pkr=Decimal("4000000"),
            exports_expenses_pkr=Decimal("3500000"),  # net 500k <= 600k -> 0 slab tax -> refund of 10k!
        )
    )
    assert opted_out.normal_taxable_income_pkr == Decimal("500000.00")
    assert opted_out.normal_slab_tax_pkr == Decimal("0.00")
    assert opted_out.refundable_tax_pkr == Decimal("10000.00")


def test_sec154b_creator_resident_minimum_tax_vs_non_resident_ftr():
    # Resident with high expenses: normal tax (30k) < 5% WHT (100k) -> NO false refund!
    low_margin = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            is_resident=True,
            is_atl_filer=True,
            creator_income_154b_gross_pkr=Decimal("2000000"),
            creator_expenses_pkr=Decimal("1200000"),  # Net 800k -> 15% of 200k = 30k
        )
    )
    assert low_margin.normal_taxable_income_pkr == Decimal("800000.00")
    assert low_margin.normal_slab_tax_pkr == Decimal("30000.00")
    assert low_margin.min_tax_excess_154b_pkr == Decimal("70000.00")
    assert low_margin.total_tax_chargeable_pkr == Decimal("100000.00")
    assert low_margin.refundable_tax_pkr == Decimal("0.00")
    assert low_margin.admitted_tax_payable_pkr == Decimal("0.00")

    # Resident with low expenses: normal tax (770k) > 5% WHT (200k) -> pays 570k top-up
    high_margin = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            is_resident=True,
            is_atl_filer=True,
            creator_income_154b_gross_pkr=Decimal("4000000"),
            creator_expenses_pkr=Decimal("500000"),  # Net 3.5M -> 650k + 40%*300k = 770k
        )
    )
    assert high_margin.normal_slab_tax_pkr == Decimal("770000.00")
    assert high_margin.min_tax_excess_154b_pkr == Decimal("0.00")
    assert high_margin.admitted_tax_payable_pkr == Decimal("570000.00")

    # Resident Non-ATL -> 10% WHT
    non_atl = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            is_resident=True,
            is_atl_filer=False,
            creator_income_154b_gross_pkr=Decimal("2000000"),
            creator_expenses_pkr=Decimal("1200000"),
        )
    )
    assert non_atl.wht_breakdown_pkr["sec_154b_creator"] == Decimal("200000.00")
    assert non_atl.total_tax_chargeable_pkr == Decimal("200000.00")

    # Non-resident without PE -> 5% Final Tax
    non_res = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            is_resident=False,
            is_atl_filer=True,
            creator_income_154b_gross_pkr=Decimal("4000000"),
        )
    )
    assert non_res.ftr_154b_nonresident_income_pkr == Decimal("4000000.00")
    assert non_res.ftr_154b_nonresident_tax_pkr == Decimal("200000.00")
    assert non_res.normal_taxable_income_pkr == Decimal("0.00")


def test_sec7b_and_sec151_profit_on_debt_5m_cliff_and_rates():
    # Exactly 5,000,000 bank profit -> 20% Final Tax = 1,000,000
    at_5m = calculate_tax(
        TaxComputationInput(tax_year=2027, profit_on_debt_bank_pkr=Decimal("5000000"))
    )
    assert at_5m.ftr_7b_profit_on_debt_pkr == Decimal("5000000.00")
    assert at_5m.ftr_7b_tax_pkr == Decimal("1000000.00")
    assert at_5m.normal_taxable_income_pkr == Decimal("0.00")

    # 5,000,001 bank profit -> exits Sec 7B, enters normal slabs + Sec 151 minimum tax
    over_5m = calculate_tax(
        TaxComputationInput(tax_year=2027, profit_on_debt_bank_pkr=Decimal("5000001"))
    )
    assert over_5m.ftr_7b_profit_on_debt_pkr == Decimal("0.00")
    assert over_5m.normal_taxable_income_pkr == Decimal("5000001.00")
    assert over_5m.wht_breakdown_pkr["sec_151_profit_on_debt"] == Decimal("1000000.20")

    # Non-ATL bank profit <= 5M -> 40%, other/NSS <= 5M -> 30% (ATL 15%)
    non_atl_pod = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            is_atl_filer=False,
            profit_on_debt_bank_pkr=Decimal("1000000"),
            profit_on_debt_other_pkr=Decimal("1000000"),
        )
    )
    assert non_atl_pod.ftr_7b_tax_pkr == Decimal("700000.00")  # 400k + 300k


def test_sec153_independent_software_dev_15pct_and_non_atl_30pct():
    atl = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            is_atl_filer=True,
            local_services_153_gross_pkr=Decimal("2000000"),
            local_services_153_category="IND_PROF",
            local_business_expenses_pkr=Decimal("1000000"),  # Net 1M -> slab 60k < 300k WHT
        )
    )
    assert atl.wht_breakdown_pkr["sec_153_local_services"] == Decimal("300000.00")
    assert atl.min_tax_excess_153_pkr == Decimal("240000.00")
    assert atl.refundable_tax_pkr == Decimal("0.00")

    non_atl = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            is_atl_filer=False,
            local_services_153_gross_pkr=Decimal("1000000"),
            local_services_153_category="IND_PROF",
        )
    )
    assert non_atl.wht_breakdown_pkr["sec_153_local_services"] == Decimal("300000.00")


def test_sec231ab_sec235_sec236_sec236y_rules():
    # ATL: 0% cash withdrawal, 0.5% foreign card, 15% telecom adjustable
    atl = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            is_atl_filer=True,
            salary_income_pkr=Decimal("2200000"),  # slab tax = 116,000
            cash_withdrawn_excess_50k_days_pkr=Decimal("1000000"),
            foreign_card_spend_pkr=Decimal("200000"),
            wht_236_telecom_paid_pkr=Decimal("15000"),
            wht_235_electricity_min_pkr=Decimal("20000"),
            wht_235_electricity_adj_pkr=Decimal("5000"),
        )
    )
    assert atl.adjustable_wht_breakdown_pkr["sec_231ab_cash_withdrawal"] == Decimal("0.00")
    assert atl.adjustable_wht_breakdown_pkr["sec_236y_foreign_card"] == Decimal("1000.00")
    assert atl.adjustable_wht_breakdown_pkr["sec_236_telecom"] == Decimal("15000.00")
    assert atl.min_tax_excess_235_pkr == Decimal("0.00")

    # Non-ATL: 0.8% cash withdrawal (no doubling), 1.0% foreign card
    non_atl = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            is_atl_filer=False,
            cash_withdrawn_excess_50k_days_pkr=Decimal("1000000"),
            foreign_card_spend_pkr=Decimal("200000"),
        )
    )
    assert non_atl.adjustable_wht_breakdown_pkr["sec_231ab_cash_withdrawal"] == Decimal("8000.00")
    assert non_atl.adjustable_wht_breakdown_pkr["sec_236y_foreign_card"] == Decimal("2000.00")
    assert non_atl.sec182a_late_atl_surcharge_risk_pkr == Decimal("25000.00")


def test_sec61_and_sec63_tax_credits_and_caps():
    # Salary 3,200,000 -> tax before credits = 316,000; avg rate = 316,000 / 3,200,000 = 0.09875
    # Sec 63 VPS cap = 20% * 3,200,000 = 640,000 (given 800,000 -> capped at 640,000 -> credit = 63,200.00)
    # Sec 61 Donation cap = 30% * 3,200,000 = 960,000 (or 15% = 480,000 if associate -> credit = 47,400.00)
    res_general = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            salary_income_pkr=Decimal("3200000"),
            vps_contribution_63_pkr=Decimal("800000"),
            charitable_donations_61_pkr=Decimal("1000000"),
            donation_to_associate=False,
        )
    )
    assert res_general.sec63_vps_credit_pkr == Decimal("63200.00")
    assert res_general.sec61_donation_credit_pkr == Decimal("94800.00")
    assert res_general.normal_tax_after_credits_pkr == Decimal("158000.00")

    res_assoc = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            salary_income_pkr=Decimal("3200000"),
            charitable_donations_61_pkr=Decimal("1000000"),
            donation_to_associate=True,
        )
    )
    assert res_assoc.sec61_donation_credit_pkr == Decimal("47400.00")


def test_sec147_quarterly_advance_tax_schedule():
    exempt = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            salary_income_pkr=Decimal("15000000"),
            prior_year_non_salary_taxable_income_pkr=Decimal("999999"),
            prior_year_assessed_tax_pkr=Decimal("400000"),
        )
    )
    assert exempt.advance_tax_schedule.applicable is False

    applicable = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            local_business_other_gross_pkr=Decimal("3000000"),
            prior_year_non_salary_taxable_income_pkr=Decimal("1000000"),
            prior_year_assessed_tax_pkr=Decimal("400000"),
        )
    )
    assert applicable.advance_tax_schedule.applicable is True
    assert len(applicable.advance_tax_schedule.installments) == 4
    assert [i.due_date for i in applicable.advance_tax_schedule.installments] == [
        "2026-09-15",
        "2026-12-15",
        "2027-03-15",
        "2027-06-15",
    ]
    assert all(i.estimated_amount_pkr == Decimal("100000.00") for i in applicable.advance_tax_schedule.installments)


@pytest.mark.parametrize(
    ("category", "is_atl", "expected_wht"),
    [
        ("IND_PROF", True, Decimal("150000.00")),
        ("IND_PROF", False, Decimal("300000.00")),
        ("OTHER_SERVICES", True, Decimal("140000.00")),
        ("OTHER_SERVICES", False, Decimal("280000.00")),
        ("SPECIFIED_SERVICES", True, Decimal("70000.00")),
        ("SPECIFIED_SERVICES", False, Decimal("140000.00")),
    ],
)
def test_sec153_all_service_categories_atl_and_non_atl(category: str, is_atl: bool, expected_wht: Decimal):
    res = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            is_atl_filer=is_atl,
            local_services_153_gross_pkr=Decimal("1000000"),
            local_services_153_category=category,  # type: ignore[arg-type]
        )
    )
    assert res.wht_breakdown_pkr["sec_153_local_services"] == expected_wht


def test_zakat_sec60_deduction_and_credit_combined_cap():
    res = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            salary_income_pkr=Decimal("2000000"),
            zakat_deductible_pkr=Decimal("200000"),  # Taxable = 1,800,000
            charitable_donations_61_pkr=Decimal("600000"),
            vps_contribution_63_pkr=Decimal("400000"),
        )
    )
    assert res.normal_taxable_income_pkr == Decimal("1800000.00")
    # Slab tax on 1.8M = 6,000 + 11% * 600k = 72,000
    assert res.normal_slab_tax_pkr == Decimal("72000.00")
    # Sum of credits <= 72,000 (30% + 20% = 50% of 72k = 36k -> no cap exceeded; both apply fully)
    assert res.total_tax_credits_pkr == Decimal("36000.00")
    assert res.normal_tax_after_credits_pkr == Decimal("36000.00")


def test_mixed_154a_and_154b_plus_adjustable_236_refund():
    # PSEB IT export (FTR) + Creator Sec 154B (min tax excess) + Adjustable Sec 236 -> ONLY Sec 236 refunded!
    res = calculate_tax(
        TaxComputationInput(
            tax_year=2027,
            is_pseb_registered=True,
            exports_it_fx_pkr=Decimal("4000000"),          # 10,000 FTR
            creator_income_154b_gross_pkr=Decimal("2000000"),
            creator_expenses_pkr=Decimal("1200000"),        # Net 800k -> normal tax 30k, WHT 100k -> 70k excess
            wht_236_telecom_paid_pkr=Decimal("5000"),       # Adjustable!
        )
    )
    assert res.total_tax_chargeable_pkr == Decimal("110000.00")  # 30k + 70k + 10k FTR
    assert res.total_wht_and_advance_paid_pkr == Decimal("115000.00")
    assert res.refundable_tax_pkr == Decimal("5000.00")

