from decimal import Decimal

from pydantic import BaseModel

from app.tax_engine.calculator import ZERO, TaxComputationInput, TaxComputationResult, q2
from app.tax_engine.rules import get_rules_for_tax_year
from app.tax_engine.wealth_solver import WealthReconciliationInput, WealthReconciliationResult


class IrisLineItem(BaseModel):
    iris_code: str
    section_group: str
    description: str
    amount_pkr: Decimal
    statutory_ref: str
    verification_status: str  # VERIFIED_TY2024_TEMPLATE | EXTENDED_TY2027_STATUTORY


class IrisReturnMapping(BaseModel):
    tax_year: int
    alignment_note: str
    income_and_computation_lines: list[IrisLineItem]
    ftr_and_wht_lines: list[IrisLineItem]
    wealth_statement_lines: list[IrisLineItem]


def build_iris_mapping(
    tax_input: TaxComputationInput,
    tax_result: TaxComputationResult,
    wealth_input: WealthReconciliationInput | None = None,
    wealth_result: WealthReconciliationResult | None = None,
) -> IrisReturnMapping:
    rules = get_rules_for_tax_year(tax_input.tax_year)
    normal_exports_gross = max(
        ZERO,
        q2((tax_input.exports_it_fx_pkr + tax_input.exports_other_fx_pkr) - tax_result.ftr_154a_income_pkr),
    )
    include_creator_in_3009 = tax_input.is_resident or not rules.sec154b_enabled
    if tax_input.is_pseb_registered and tax_result.ftr_154a_income_pkr > ZERO:
        pseb_it_ftr_income = min(tax_input.exports_it_fx_pkr, tax_result.ftr_154a_income_pkr)
        pseb_025_tax = min(tax_result.ftr_154a_tax_pkr, q2(pseb_it_ftr_income * rules.sec154a_pseb_rate))
        other_100_tax = max(ZERO, q2(tax_result.ftr_154a_tax_pkr - pseb_025_tax))
    else:
        pseb_025_tax = ZERO
        other_100_tax = tax_result.ftr_154a_tax_pkr

    income_lines: list[IrisLineItem] = [
        IrisLineItem(
            iris_code="1000",
            section_group="Income from Salary",
            description="Pay, Wages or Other Remuneration (Sec 12)",
            amount_pkr=q2(tax_input.salary_income_pkr),
            statutory_ref="Sec 12",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="3009",
            section_group="Income from Business",
            description="Gross Revenue (Local Services Sec 153 + Local Business + Normal Creator/Exports)",
            amount_pkr=q2(
                tax_input.local_services_153_gross_pkr
                + tax_input.local_business_other_gross_pkr
                + normal_exports_gross
                + (tax_input.creator_income_154b_gross_pkr if include_creator_in_3009 else ZERO)
            ),
            statutory_ref="Sec 18 / 153 / 154B",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="5003",
            section_group="Other Sources",
            description="Profit on Debt (Taxable under Normal Regime if > Rs 5M)",
            amount_pkr=q2(
                tax_input.profit_on_debt_bank_pkr + tax_input.profit_on_debt_other_pkr
                if (tax_input.profit_on_debt_bank_pkr + tax_input.profit_on_debt_other_pkr) > Decimal("5000000")
                else ZERO
            ),
            statutory_ref="Sec 39 / 7B(3)(b)",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="9000",
            section_group="Computation Summary",
            description="Total Income (Normal Tax Regime)",
            amount_pkr=tax_result.normal_total_income_pkr,
            statutory_ref="Sec 10",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="9001",
            section_group="Deductible Allowances",
            description="Zakat u/s 60",
            amount_pkr=tax_result.deductible_allowances_pkr,
            statutory_ref="Sec 60",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="9100",
            section_group="Computation Summary",
            description="Taxable Income",
            amount_pkr=tax_result.normal_taxable_income_pkr,
            statutory_ref="Sec 9",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="920000",
            section_group="Tax Computation",
            description="Normal Income Tax Chargeable (Slab + Sec 4AB Surcharge)",
            amount_pkr=tax_result.normal_tax_before_credits_pkr,
            statutory_ref="First Sched. Pt I Div I & Sec 4AB",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="9329",
            section_group="Tax Computation",
            description="Tax Credits (Sec 61 Charitable Donations + Sec 63 VPS)",
            amount_pkr=tax_result.total_tax_credits_pkr,
            statutory_ref="Sec 61 & Sec 63",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="923192",
            section_group="Tax Computation",
            description="Difference of Minimum Tax Chargeable (Sec 153 / 154B / 151)",
            amount_pkr=q2(
                tax_result.min_tax_excess_153_pkr
                + tax_result.min_tax_excess_154b_pkr
                + tax_result.min_tax_excess_151_pkr
            ),
            statutory_ref="Sec 153(3) / 154B(3) / 151(3)",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="923193",
            section_group="Tax Computation",
            description="Difference of Minimum Tax Chargeable on Electricity Bill u/s 235",
            amount_pkr=tax_result.min_tax_excess_235_pkr,
            statutory_ref="Sec 235(4)",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="640001",
            section_group="Final / Fixed / Minimum Tax",
            description="Total Final / Fixed / Minimum Income Tax",
            amount_pkr=q2(tax_result.total_ftr_tax_pkr + tax_result.total_min_tax_excess_pkr),
            statutory_ref="Sec 169 / 154A / 7B",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="9200",
            section_group="Tax Computation",
            description="Total Tax Chargeable",
            amount_pkr=tax_result.total_tax_chargeable_pkr,
            statutory_ref="Sec 4",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="9202",
            section_group="Tax Payments & Credits",
            description="Advance & Withholding Income Tax Paid",
            amount_pkr=tax_result.total_wht_and_advance_paid_pkr,
            statutory_ref="Sec 147 & Ch XII",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="9204",
            section_group="Net Tax Position",
            description="Demanded / Admitted Income Tax Payable",
            amount_pkr=tax_result.admitted_tax_payable_pkr,
            statutory_ref="Sec 137",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="9210",
            section_group="Net Tax Position",
            description="Refundable Income Tax",
            amount_pkr=tax_result.refundable_tax_pkr,
            statutory_ref="Sec 170",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
    ]

    ftr_wht_lines: list[IrisLineItem] = [
        IrisLineItem(
            iris_code="64060290",
            section_group="Final Tax Regime (FTR)",
            description="Export of IT / ITeS Services u/s 154A @ 0.25% (PSEB)",
            amount_pkr=pseb_025_tax,
            statutory_ref="Sec 154A(1)(a) & Div IVA",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="64060285",
            section_group="Final Tax Regime (FTR)",
            description="Export of Services u/s 154A @ 1.0% (Non-PSEB / Other)",
            amount_pkr=other_100_tax,
            statutory_ref="Sec 154A(1)(b) & Div IVA",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="64070201-EXT",
            section_group="Withholding Tax (FA2026)",
            description="Revenues from Social Media Platforms u/s 154B (5% ATL / 10% Non-ATL)",
            amount_pkr=tax_result.wht_breakdown_pkr.get("sec_154b_creator", ZERO),
            statutory_ref="Sec 154B (FA 2026) & Div IIIAB",
            verification_status="EXTENDED_TY2027_STATUTORY",
        ),
        IrisLineItem(
            iris_code="64040005",
            section_group="Profit on Debt",
            description="Profit on Debt u/s 151 / Sec 7B",
            amount_pkr=tax_result.wht_breakdown_pkr.get("sec_151_profit_on_debt", ZERO),
            statutory_ref="Sec 151 & Sec 7B",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="64100101",
            section_group="Adjustable WHT (Annex-A)",
            description="Advance Tax on Cash Withdrawal u/s 231AB",
            amount_pkr=tax_result.adjustable_wht_breakdown_pkr.get("sec_231ab_cash_withdrawal", ZERO),
            statutory_ref="Sec 231AB",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="64140101",
            section_group="Electricity WHT",
            description="Advance Tax on Electricity Consumption u/s 235",
            amount_pkr=q2(
                tax_result.adjustable_wht_breakdown_pkr.get("sec_235_electricity_adjustable", ZERO)
                + tax_result.wht_breakdown_pkr.get("sec_235_electricity_minimum", ZERO)
            ),
            statutory_ref="Sec 235",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="64150002",
            section_group="Adjustable WHT (Annex-A)",
            description="Telephone / Cellphone / Internet Advance Tax u/s 236",
            amount_pkr=tax_result.adjustable_wht_breakdown_pkr.get("sec_236_telecom", ZERO),
            statutory_ref="Sec 236 & Div V",
            verification_status="VERIFIED_TY2024_TEMPLATE",
        ),
        IrisLineItem(
            iris_code="64152701-EXT",
            section_group="Adjustable WHT (Annex-A)",
            description="Advance Tax on Foreign Card Remittances u/s 236Y",
            amount_pkr=tax_result.adjustable_wht_breakdown_pkr.get("sec_236y_foreign_card", ZERO),
            statutory_ref="Sec 236Y & Div XXVII",
            verification_status="EXTENDED_TY2027_STATUTORY",
        ),
    ]

    wealth_lines: list[IrisLineItem] = []
    if wealth_input is not None and wealth_result is not None:
        wealth_lines = [
            IrisLineItem(
                iris_code="7002",
                section_group="Assets",
                description="Commercial / Industrial / Residential Property (Non-Business)",
                amount_pkr=q2(wealth_input.closing_property_7002_pkr),
                statutory_ref="Sec 116",
                verification_status="VERIFIED_TY2024_TEMPLATE",
            ),
            IrisLineItem(
                iris_code="7003",
                section_group="Assets",
                description="Business Capital",
                amount_pkr=q2(wealth_input.closing_business_capital_7003_pkr),
                statutory_ref="Sec 116",
                verification_status="VERIFIED_TY2024_TEMPLATE",
            ),
            IrisLineItem(
                iris_code="7006",
                section_group="Assets",
                description="Investments / Bank Accounts (Non-Business)",
                amount_pkr=q2(wealth_input.closing_investments_bank_7006_pkr),
                statutory_ref="Sec 116",
                verification_status="VERIFIED_TY2024_TEMPLATE",
            ),
            IrisLineItem(
                iris_code="7012",
                section_group="Assets",
                description="Cash (Non-Business)",
                amount_pkr=q2(wealth_input.closing_cash_7012_pkr),
                statutory_ref="Sec 116",
                verification_status="VERIFIED_TY2024_TEMPLATE",
            ),
            IrisLineItem(
                iris_code="7031",
                section_group="Inflows",
                description="Income Declared Subject to Normal Tax",
                amount_pkr=q2(wealth_input.inflow_normal_income_7031_pkr),
                statutory_ref="Sec 116(2)",
                verification_status="VERIFIED_TY2024_TEMPLATE",
            ),
            IrisLineItem(
                iris_code="7033",
                section_group="Inflows",
                description="Income Attributable to Final / Fixed Tax Receipts",
                amount_pkr=q2(wealth_input.inflow_ftr_income_7033_pkr),
                statutory_ref="Sec 116(2)",
                verification_status="VERIFIED_TY2024_TEMPLATE",
            ),
            IrisLineItem(
                iris_code="7035",
                section_group="Inflows",
                description="Foreign Remittance",
                amount_pkr=q2(wealth_input.inflow_foreign_remittance_7035_pkr),
                statutory_ref="Sec 116(2)",
                verification_status="VERIFIED_TY2024_TEMPLATE",
            ),
            IrisLineItem(
                iris_code="7049",
                section_group="Inflows",
                description="Total Inflows",
                amount_pkr=wealth_result.total_inflows_7049_pkr,
                statutory_ref="Sec 116(2)",
                verification_status="VERIFIED_TY2024_TEMPLATE",
            ),
            IrisLineItem(
                iris_code="7089",
                section_group="Outflows",
                description="Personal Expenses (Annex-F)",
                amount_pkr=wealth_result.declared_personal_expenses_7089_pkr,
                statutory_ref="Sec 116(1)(d)",
                verification_status="VERIFIED_TY2024_TEMPLATE",
            ),
            IrisLineItem(
                iris_code="7099",
                section_group="Outflows",
                description="Other Outflows (Gifts / Losses / Tax Paid / Other)",
                amount_pkr=q2(wealth_result.total_outflows_pkr - wealth_result.declared_personal_expenses_7089_pkr),
                statutory_ref="Sec 116",
                verification_status="VERIFIED_TY2024_TEMPLATE",
            ),
            IrisLineItem(
                iris_code="7090-REC",
                section_group="Reconciliation",
                description="Net Assets Current Year",
                amount_pkr=wealth_result.closing_net_wealth_pkr,
                statutory_ref="Sec 116(1)(e)",
                verification_status="VERIFIED_TY2024_TEMPLATE",
            ),
            IrisLineItem(
                iris_code="7090-UNREC",
                section_group="Reconciliation",
                description="Unreconciled Amount [(Inflows - Outflows) - Net Wealth Change]",
                amount_pkr=wealth_result.unreconciled_amount_pkr,
                statutory_ref="Sec 116 / Sec 111",
                verification_status="VERIFIED_TY2024_TEMPLATE",
            ),
        ]

    return IrisReturnMapping(
        tax_year=tax_result.tax_year,
        alignment_note=(
            "IRIS-code aligned to official FBR TY2024 Individual Return Template + "
            "TY2026/TY2027 statutory extensions (Sec 154B FA2026, Sec 236Y FA2026). "
            "Self-preparation package for user review and manual submission on FBR IRIS."
        ),
        income_and_computation_lines=income_lines,
        ftr_and_wht_lines=ftr_wht_lines,
        wealth_statement_lines=wealth_lines,
    )
