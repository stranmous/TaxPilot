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
        (Decimal("3200000"), Decimal("346000.00")),  # 116k + 23% * 1M (FA 2025)
        (Decimal("4100000"), Decimal("616000.00")),  # 346k + 30% * 900k (FA 2025)
        (Decimal("5000000"), Decimal("931000.00")),  # 616k + 35% * 900k
    ],
)
def test_ty2026_salaried_slab_boundaries(salary: Decimal, expected_tax: Decimal):
    res = calculate_tax(TaxComputationInput(tax_year=2026, salary_income_pkr=salary))
    assert res.taxpayer_classification == "SALARIED"
    assert res.normal_slab_tax_pkr == expected_tax
    assert res.surcharge_4ab_pkr == Decimal("0.00")


def test_ty2026_zero_income_returns_zero_tax():
    res = calculate_tax(TaxComputationInput(tax_year=2026))
    assert res.total_tax_chargeable_pkr == Decimal("0.00")
    assert res.effective_tax_rate_percent == Decimal("0.00")


def test_ty2026_salaried_surcharge_9_percent_above_10m():
    # At exact 10M threshold: 0 surcharge
    at_10m = calculate_tax(TaxComputationInput(tax_year=2026, salary_income_pkr=Decimal("10000000")))
    assert at_10m.surcharge_4ab_pkr == Decimal("0.00")

    # Above 10M (12M): slab = 616,000 + 35%*(12M - 4.1M) = 3,381,000; 9% surcharge = 304,290
    at_12m = calculate_tax(TaxComputationInput(tax_year=2026, salary_income_pkr=Decimal("12000000")))
    assert at_12m.normal_slab_tax_pkr == Decimal("3381000.00")
    assert at_12m.surcharge_4ab_pkr == Decimal("304290.00")
    assert at_12m.normal_tax_before_credits_pkr == Decimal("3685290.00")


@pytest.mark.parametrize(
    ("biz_income", "expected_slab", "expected_surcharge"),
    [
        (Decimal("600000"), Decimal("0.00"), Decimal("0.00")),
        (Decimal("1200000"), Decimal("90000.00"), Decimal("0.00")),
        (Decimal("1600000"), Decimal("170000.00"), Decimal("0.00")),
        (Decimal("3200000"), Decimal("650000.00"), Decimal("0.00")),
        (Decimal("5600000"), Decimal("1610000.00"), Decimal("0.00")),
        (Decimal("12000000"), Decimal("4490000.00"), Decimal("449000.00")),  # 10% surcharge > 10M
    ],
)
def test_ty2026_non_salaried_slabs_and_surcharge(
    biz_income: Decimal, expected_slab: Decimal, expected_surcharge: Decimal
):
    res = calculate_tax(
        TaxComputationInput(tax_year=2026, local_business_other_gross_pkr=biz_income)
    )
    assert res.taxpayer_classification == "NON_SALARIED"
    assert res.normal_slab_tax_pkr == expected_slab
    assert res.surcharge_4ab_pkr == expected_surcharge


def test_ty2026_sec154b_disabled_and_sec236y_5_percent():
    res = calculate_tax(
        TaxComputationInput(
            tax_year=2026,
            creator_income_154b_gross_pkr=Decimal("2000000"),
            foreign_card_spend_pkr=Decimal("100000"),
        )
    )
    assert res.wht_breakdown_pkr["sec_154b_creator"] == Decimal("0.00")
    assert any("Sec 154B was introduced in Finance Act 2026" in w for w in res.warnings)
    # 5% in TY2026 (prior to FA2026 0.5% cut)
    assert res.adjustable_wht_breakdown_pkr["sec_236y_foreign_card"] == Decimal("5000.00")


def test_ty2026_sec182a_late_atl_surcharge_is_1000():
    res = calculate_tax(TaxComputationInput(tax_year=2026, is_atl_filer=False))
    assert res.sec182a_late_atl_surcharge_risk_pkr == Decimal("1000.00")


def test_ty2026_non_resident_creator_routes_to_normal_regime():
    res = calculate_tax(
        TaxComputationInput(
            tax_year=2026,
            is_resident=False,
            creator_income_154b_gross_pkr=Decimal("2000000"),
        )
    )
    assert res.ftr_154b_nonresident_income_pkr == Decimal("0.00")
    assert res.ftr_154b_nonresident_tax_pkr == Decimal("0.00")
    assert res.normal_taxable_income_pkr == Decimal("2000000.00")
    assert res.normal_slab_tax_pkr == Decimal("290000.00")
