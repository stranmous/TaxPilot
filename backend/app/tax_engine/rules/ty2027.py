from decimal import Decimal

from app.tax_engine.rules.base import TaxSlab, TaxYearRules

# Primary source: Finance Act, 2026 (Act XLIII of 2026) & ITO 2001 Amended up to 30.06.2026
TY2027_RULES = TaxYearRules(
    tax_year=2027,
    rule_version="FBR-TY2027-FA2026-v1",
    finance_act="Finance Act, 2026",
    period_start="2026-07-01",
    period_end="2027-06-30",
    return_due_date="2027-09-30",
    salaried_threshold_ratio=Decimal("0.75"),
    # First Schedule, Part I, Division I, Clause (2) - Salaried (8 slabs, Finance Act 2026)
    salaried_slabs=(
        TaxSlab(Decimal("0"), Decimal("600000"), Decimal("0"), Decimal("0.00"), "Up to Rs 600,000 (0%)"),
        TaxSlab(Decimal("600000"), Decimal("1200000"), Decimal("0"), Decimal("0.01"), "Rs 600,001 - 1,200,000 (1%)"),
        TaxSlab(Decimal("1200000"), Decimal("2200000"), Decimal("6000"), Decimal("0.11"), "Rs 1,200,001 - 2,200,000 (11%)"),
        TaxSlab(Decimal("2200000"), Decimal("3200000"), Decimal("116000"), Decimal("0.20"), "Rs 2,200,001 - 3,200,000 (20%)"),
        TaxSlab(Decimal("3200000"), Decimal("4100000"), Decimal("316000"), Decimal("0.25"), "Rs 3,200,001 - 4,100,000 (25%)"),
        TaxSlab(Decimal("4100000"), Decimal("5600000"), Decimal("541000"), Decimal("0.29"), "Rs 4,100,001 - 5,600,000 (29%)"),
        TaxSlab(Decimal("5600000"), Decimal("7000000"), Decimal("976000"), Decimal("0.32"), "Rs 5,600,001 - 7,000,000 (32%)"),
        TaxSlab(Decimal("7000000"), None, Decimal("1424000"), Decimal("0.35"), "Above Rs 7,000,000 (35%)"),
    ),
    # First Schedule, Part I, Division I, Clause (1) - Non-Salaried / Business Individual
    non_salaried_slabs=(
        TaxSlab(Decimal("0"), Decimal("600000"), Decimal("0"), Decimal("0.00"), "Up to Rs 600,000 (0%)"),
        TaxSlab(Decimal("600000"), Decimal("1200000"), Decimal("0"), Decimal("0.15"), "Rs 600,001 - 1,200,000 (15%)"),
        TaxSlab(Decimal("1200000"), Decimal("1600000"), Decimal("90000"), Decimal("0.20"), "Rs 1,200,001 - 1,600,000 (20%)"),
        TaxSlab(Decimal("1600000"), Decimal("3200000"), Decimal("170000"), Decimal("0.30"), "Rs 1,600,001 - 3,200,000 (30%)"),
        TaxSlab(Decimal("3200000"), Decimal("5600000"), Decimal("650000"), Decimal("0.40"), "Rs 3,200,001 - 5,600,000 (40%)"),
        TaxSlab(Decimal("5600000"), None, Decimal("1610000"), Decimal("0.45"), "Above Rs 5,600,000 (45%)"),
    ),
    # Section 4AB Surcharge (FA 2026: Salaried surcharge abolished -> 0%; Non-salaried 10% > 10M)
    salaried_surcharge_threshold=Decimal("10000000"),
    salaried_surcharge_rate=Decimal("0.00"),
    non_salaried_surcharge_threshold=Decimal("10000000"),
    non_salaried_surcharge_rate=Decimal("0.10"),
    # Section 154A (Div IVA extended up to TY2029; Rule 10(ca) exempt from non-ATL doubling)
    sec154a_pseb_rate=Decimal("0.0025"),
    sec154a_non_pseb_rate=Decimal("0.01"),
    # Section 154B Social Media Creators (Div IIIAB; Minimum for resident, Final for non-resident w/o PE)
    sec154b_enabled=True,
    sec154b_atl_rate=Decimal("0.05"),
    sec154b_non_atl_rate=Decimal("0.10"),
    # Section 7B / 151 Profit on Debt
    sec7b_ftr_limit=Decimal("5000000"),
    sec151_bank_atl_rate=Decimal("0.20"),
    sec151_bank_non_atl_rate=Decimal("0.40"),
    sec151_other_atl_rate=Decimal("0.15"),
    sec151_other_non_atl_rate=Decimal("0.30"),
    # Section 153(1)(b) Local Services (FA 2026: 15% ind pros incl. software devs, 14% other, 7% specified)
    sec153_ind_prof_atl_rate=Decimal("0.15"),
    sec153_ind_prof_non_atl_rate=Decimal("0.30"),
    sec153_other_services_atl_rate=Decimal("0.14"),
    sec153_other_services_non_atl_rate=Decimal("0.28"),
    sec153_specified_services_atl_rate=Decimal("0.07"),
    sec153_specified_services_non_atl_rate=Decimal("0.14"),
    # Section 231AB Cash Withdrawal > 50k/day (Rule 10(ga) exempt)
    sec231ab_daily_threshold=Decimal("50000"),
    sec231ab_atl_rate=Decimal("0.00"),
    sec231ab_non_atl_rate=Decimal("0.008"),
    # Section 235 Electricity
    sec235_annual_min_bill_limit=Decimal("360000"),
    sec235_monthly_adj_threshold=Decimal("30000"),
    sec235_domestic_non_atl_threshold=Decimal("25000"),
    sec235_domestic_non_atl_rate=Decimal("0.075"),
    # Section 236 Telecom (Rule 10(l) exempt)
    sec236_mobile_internet_rate=Decimal("0.15"),
    sec236_landline_threshold=Decimal("1000"),
    sec236_landline_rate=Decimal("0.10"),
    # Section 236Y Foreign Card Remittances (FA 2026 cut to 0.5% ATL / 1.0% non-ATL)
    sec236y_atl_rate=Decimal("0.005"),
    sec236y_non_atl_rate=Decimal("0.01"),
    # Tax Credits
    sec61_max_ratio=Decimal("0.30"),
    sec61_associate_max_ratio=Decimal("0.15"),
    sec63_max_ratio=Decimal("0.20"),
    # Section 147 Advance Tax & Section 182A ATL Surcharge (FA 2026 raised to Rs 25,000)
    sec147_income_threshold=Decimal("1000000"),
    sec147_due_dates=("2026-09-15", "2026-12-15", "2027-03-15", "2027-06-15"),
    sec182a_individual_surcharge=Decimal("25000"),
)
