from decimal import Decimal

from app.tax_engine.rules.base import TaxSlab, TaxYearRules

# Primary source: Income Tax Ordinance, 2001 Amended up to 31.07.2025 (Finance Act 2025)
TY2026_RULES = TaxYearRules(
    tax_year=2026,
    rule_version="FBR-TY2026-FA2025-v1",
    finance_act="Finance Act, 2025",
    period_start="2025-07-01",
    period_end="2026-06-30",
    return_due_date="2026-09-30",
    salaried_threshold_ratio=Decimal("0.75"),
    # First Schedule, Part I, Division I, Clause (2) - Salaried (6 slabs, FA 2025)
    salaried_slabs=(
        TaxSlab(Decimal("0"), Decimal("600000"), Decimal("0"), Decimal("0.00"), "Up to Rs 600,000 (0%)"),
        TaxSlab(Decimal("600000"), Decimal("1200000"), Decimal("0"), Decimal("0.01"), "Rs 600,001 - 1,200,000 (1%)"),
        TaxSlab(Decimal("1200000"), Decimal("2200000"), Decimal("6000"), Decimal("0.11"), "Rs 1,200,001 - 2,200,000 (11%)"),
        TaxSlab(Decimal("2200000"), Decimal("3200000"), Decimal("116000"), Decimal("0.23"), "Rs 2,200,001 - 3,200,000 (23%)"),
        TaxSlab(Decimal("3200000"), Decimal("4100000"), Decimal("346000"), Decimal("0.30"), "Rs 3,200,001 - 4,100,000 (30%)"),
        TaxSlab(Decimal("4100000"), None, Decimal("616000"), Decimal("0.35"), "Above Rs 4,100,000 (35%)"),
    ),
    # First Schedule, Part I, Division I, Clause (1) - Non-Salaried / Business Individual (FA 2024+)
    non_salaried_slabs=(
        TaxSlab(Decimal("0"), Decimal("600000"), Decimal("0"), Decimal("0.00"), "Up to Rs 600,000 (0%)"),
        TaxSlab(Decimal("600000"), Decimal("1200000"), Decimal("0"), Decimal("0.15"), "Rs 600,001 - 1,200,000 (15%)"),
        TaxSlab(Decimal("1200000"), Decimal("1600000"), Decimal("90000"), Decimal("0.20"), "Rs 1,200,001 - 1,600,000 (20%)"),
        TaxSlab(Decimal("1600000"), Decimal("3200000"), Decimal("170000"), Decimal("0.30"), "Rs 1,600,001 - 3,200,000 (30%)"),
        TaxSlab(Decimal("3200000"), Decimal("5600000"), Decimal("650000"), Decimal("0.40"), "Rs 3,200,001 - 5,600,000 (40%)"),
        TaxSlab(Decimal("5600000"), None, Decimal("1610000"), Decimal("0.45"), "Above Rs 5,600,000 (45%)"),
    ),
    # Section 4AB Surcharge (FA 2025: 9% for salaried > 10M, 10% for non-salaried > 10M)
    salaried_surcharge_threshold=Decimal("10000000"),
    salaried_surcharge_rate=Decimal("0.09"),
    non_salaried_surcharge_threshold=Decimal("10000000"),
    non_salaried_surcharge_rate=Decimal("0.10"),
    # Section 154A
    sec154a_pseb_rate=Decimal("0.0025"),
    sec154a_non_pseb_rate=Decimal("0.01"),
    # Section 154B did not exist in TY2026 (inserted by Finance Act 2026)
    sec154b_enabled=False,
    sec154b_atl_rate=Decimal("0.00"),
    sec154b_non_atl_rate=Decimal("0.00"),
    # Section 7B / 151 (FA 2025 rates)
    sec7b_ftr_limit=Decimal("5000000"),
    sec151_bank_atl_rate=Decimal("0.20"),
    sec151_bank_non_atl_rate=Decimal("0.40"),
    sec151_other_atl_rate=Decimal("0.15"),
    sec151_other_non_atl_rate=Decimal("0.30"),
    # Section 153(1)(b)
    sec153_ind_prof_atl_rate=Decimal("0.15"),
    sec153_ind_prof_non_atl_rate=Decimal("0.30"),
    sec153_other_services_atl_rate=Decimal("0.11"),
    sec153_other_services_non_atl_rate=Decimal("0.22"),
    sec153_specified_services_atl_rate=Decimal("0.06"),
    sec153_specified_services_non_atl_rate=Decimal("0.12"),
    # Section 231AB Cash Withdrawal
    sec231ab_daily_threshold=Decimal("50000"),
    sec231ab_atl_rate=Decimal("0.00"),
    sec231ab_non_atl_rate=Decimal("0.008"),
    # Section 235 Electricity
    sec235_annual_min_bill_limit=Decimal("360000"),
    sec235_monthly_adj_threshold=Decimal("30000"),
    sec235_domestic_non_atl_threshold=Decimal("25000"),
    sec235_domestic_non_atl_rate=Decimal("0.075"),
    # Section 236 Telecom
    sec236_mobile_internet_rate=Decimal("0.15"),
    sec236_landline_threshold=Decimal("1000"),
    sec236_landline_rate=Decimal("0.10"),
    # Section 236Y Foreign Card (5% in TY2026 prior to FA 2026 cut to 0.5%)
    sec236y_atl_rate=Decimal("0.05"),
    sec236y_non_atl_rate=Decimal("0.10"),
    # Tax credits
    sec61_max_ratio=Decimal("0.30"),
    sec61_associate_max_ratio=Decimal("0.15"),
    sec63_max_ratio=Decimal("0.20"),
    # Section 147 & 182A
    sec147_income_threshold=Decimal("1000000"),
    sec147_due_dates=("2025-09-15", "2025-12-15", "2026-03-15", "2026-06-15"),
    sec182a_individual_surcharge=Decimal("1000"),
)
