from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.tax_engine.rules import get_rules_for_tax_year
from app.tax_engine.rules.base import TaxSlab, TaxYearRules

ZERO = Decimal("0.00")
CENT = Decimal("0.01")


def q2(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _coerce_decimal(v: Any) -> Decimal | None:
    if v is None:
        return None
    if isinstance(v, Decimal):
        return v
    if isinstance(v, bool):
        raise ValueError("Boolean is not a valid PKR decimal amount.")
    return Decimal(str(v))


class TraceStep(BaseModel):
    step_id: str
    label: str
    statutory_ref: str
    formula: str
    amount_pkr: Decimal
    notes: str = ""


class SlabHeadroom(BaseModel):
    current_slab_label: str
    current_marginal_rate: Decimal
    next_slab_threshold_pkr: Decimal | None
    distance_to_next_slab_pkr: Decimal | None
    next_marginal_rate: Decimal | None


class AdvanceTaxInstallment(BaseModel):
    quarter: str
    due_date: str
    estimated_amount_pkr: Decimal


class AdvanceTaxSchedule(BaseModel):
    applicable: bool
    reason: str
    annual_estimate_pkr: Decimal
    installments: list[AdvanceTaxInstallment] = Field(default_factory=list)


class TaxComputationInput(BaseModel):
    tax_year: int = 2027
    is_atl_filer: bool = True
    is_resident: bool = True
    is_pseb_registered: bool = False
    sales_tax_compliant_flag: bool = True
    sec154a_return_and_wht_filed: bool = True
    opt_out_154a_ftr: bool = False

    # Income streams (PKR)
    salary_income_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    exports_it_fx_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    exports_other_fx_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    exports_expenses_pkr: Decimal = Field(default=ZERO, ge=ZERO)

    creator_income_154b_gross_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    creator_expenses_pkr: Decimal = Field(default=ZERO, ge=ZERO)

    local_services_153_gross_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    local_services_153_category: Literal["IND_PROF", "OTHER_SERVICES", "SPECIFIED_SERVICES"] = "IND_PROF"
    local_business_other_gross_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    local_business_expenses_pkr: Decimal = Field(default=ZERO, ge=ZERO)

    profit_on_debt_bank_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    profit_on_debt_other_pkr: Decimal = Field(default=ZERO, ge=ZERO)

    other_taxable_income_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    exempt_income_pkr: Decimal = Field(default=ZERO, ge=ZERO)

    # Deductible allowances & tax credits
    zakat_deductible_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    charitable_donations_61_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    donation_to_associate: bool = False
    vps_contribution_63_pkr: Decimal = Field(default=ZERO, ge=ZERO)

    # Withholding / advance tax deducted (None = auto-compute statutory WHT at ATL/non-ATL rate)
    wht_149_salary_paid_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    wht_154a_paid_pkr: Decimal | None = Field(default=None, ge=ZERO)
    wht_154b_paid_pkr: Decimal | None = Field(default=None, ge=ZERO)
    wht_153_paid_pkr: Decimal | None = Field(default=None, ge=ZERO)
    wht_151_paid_pkr: Decimal | None = Field(default=None, ge=ZERO)

    wht_231ab_cash_paid_pkr: Decimal | None = Field(default=None, ge=ZERO)
    cash_withdrawn_excess_50k_days_pkr: Decimal = Field(default=ZERO, ge=ZERO)

    wht_235_electricity_min_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    wht_235_electricity_adj_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    wht_236_telecom_paid_pkr: Decimal = Field(default=ZERO, ge=ZERO)

    wht_236y_foreign_card_paid_pkr: Decimal | None = Field(default=None, ge=ZERO)
    foreign_card_spend_pkr: Decimal = Field(default=ZERO, ge=ZERO)

    advance_tax_147_paid_pkr: Decimal = Field(default=ZERO, ge=ZERO)

    # Prior year baseline for Sec 147 advance tax applicability
    prior_year_non_salary_taxable_income_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    prior_year_assessed_tax_pkr: Decimal = Field(default=ZERO, ge=ZERO)

    @field_validator("*", mode="before")
    @classmethod
    def _coerce_decimal_fields(cls, v: Any, info: Any) -> Any:
        if info.field_name and info.field_name.endswith("_pkr"):
            return _coerce_decimal(v)
        return v


class TaxComputationResult(BaseModel):
    tax_year: int
    rule_version: str
    finance_act: str

    taxpayer_classification: Literal["SALARIED", "NON_SALARIED"]
    salary_ratio_of_normal_taxable: Decimal

    # Regime totals
    normal_total_income_pkr: Decimal
    deductible_allowances_pkr: Decimal
    normal_taxable_income_pkr: Decimal

    ftr_income_total_pkr: Decimal
    ftr_154a_income_pkr: Decimal
    ftr_154b_nonresident_income_pkr: Decimal
    ftr_7b_profit_on_debt_pkr: Decimal
    exempt_income_pkr: Decimal

    # Tax components
    normal_slab_tax_pkr: Decimal
    surcharge_4ab_pkr: Decimal
    normal_tax_before_credits_pkr: Decimal
    sec61_donation_credit_pkr: Decimal
    sec63_vps_credit_pkr: Decimal
    total_tax_credits_pkr: Decimal
    normal_tax_after_credits_pkr: Decimal

    # Minimum tax differences
    min_tax_excess_154b_pkr: Decimal
    min_tax_excess_153_pkr: Decimal
    min_tax_excess_151_pkr: Decimal
    min_tax_excess_235_pkr: Decimal
    total_min_tax_excess_pkr: Decimal

    # Final tax blocks
    ftr_154a_tax_pkr: Decimal
    ftr_154b_nonresident_tax_pkr: Decimal
    ftr_7b_tax_pkr: Decimal
    total_ftr_tax_pkr: Decimal

    # Aggregate liabilities & credits
    total_tax_chargeable_pkr: Decimal
    total_wht_and_advance_paid_pkr: Decimal
    adjustable_wht_breakdown_pkr: dict[str, Decimal]
    wht_breakdown_pkr: dict[str, Decimal]

    admitted_tax_payable_pkr: Decimal
    refundable_tax_pkr: Decimal
    effective_tax_rate_percent: Decimal
    sec182a_late_atl_surcharge_risk_pkr: Decimal

    slab_headroom: SlabHeadroom
    advance_tax_schedule: AdvanceTaxSchedule
    warnings: list[str] = Field(default_factory=list)
    trace: list[TraceStep] = Field(default_factory=list)


def _apply_slabs(taxable_income: Decimal, slabs: tuple[TaxSlab, ...]) -> tuple[Decimal, SlabHeadroom]:
    if taxable_income <= ZERO:
        first = slabs[0]
        next_slab = slabs[1] if len(slabs) > 1 else None
        return ZERO, SlabHeadroom(
            current_slab_label=first.label,
            current_marginal_rate=first.rate,
            next_slab_threshold_pkr=first.upper_bound,
            distance_to_next_slab_pkr=first.upper_bound,
            next_marginal_rate=next_slab.rate if next_slab else None,
        )

    for idx, slab in enumerate(slabs):
        in_slab = slab.upper_bound is None or taxable_income <= slab.upper_bound
        if in_slab:
            tax = slab.fixed_tax + (taxable_income - slab.lower_bound) * slab.rate
            next_slab = slabs[idx + 1] if idx + 1 < len(slabs) else None
            dist = (slab.upper_bound - taxable_income) if slab.upper_bound is not None else None
            return q2(tax), SlabHeadroom(
                current_slab_label=slab.label,
                current_marginal_rate=slab.rate,
                next_slab_threshold_pkr=slab.upper_bound,
                distance_to_next_slab_pkr=q2(dist) if dist is not None else None,
                next_marginal_rate=next_slab.rate if next_slab else None,
            )

    raise RuntimeError("No matching slab found; check slab table bounds.")


def _sec153_rate(rules: TaxYearRules, category: str, is_atl: bool) -> Decimal:
    if category == "IND_PROF":
        return rules.sec153_ind_prof_atl_rate if is_atl else rules.sec153_ind_prof_non_atl_rate
    if category == "SPECIFIED_SERVICES":
        return rules.sec153_specified_services_atl_rate if is_atl else rules.sec153_specified_services_non_atl_rate
    return rules.sec153_other_services_atl_rate if is_atl else rules.sec153_other_services_non_atl_rate


def calculate_tax(inp: TaxComputationInput) -> TaxComputationResult:
    rules = get_rules_for_tax_year(inp.tax_year)
    trace: list[TraceStep] = []
    warnings: list[str] = []

    if not inp.is_atl_filer:
        warnings.append(
            f"Non-ATL filer: Tenth Schedule +100% penalty WHT applies to non-exempt sections, "
            f"and late filing carries Rs {rules.sec182a_individual_surcharge:,.0f} ATL restoration surcharge (Sec 182A)."
        )

    # ------------------------------------------------------------------
    # STEP 1: Segregate Section 154A Export of Services (FTR vs Normal)
    # ------------------------------------------------------------------
    it_154a_rate = rules.sec154a_pseb_rate if inp.is_pseb_registered else rules.sec154a_non_pseb_rate
    other_154a_rate = rules.sec154a_non_pseb_rate

    # Sec 154A(2)(c) proviso waives sales-tax filing ONLY for clause (1)(a) PSEB IT/ITeS exporters
    it_154a_ftr_eligible = (
        not inp.opt_out_154a_ftr
        and inp.sec154a_return_and_wht_filed
        and (inp.is_pseb_registered or inp.sales_tax_compliant_flag)
    )
    other_154a_ftr_eligible = (
        not inp.opt_out_154a_ftr
        and inp.sec154a_return_and_wht_filed
        and inp.sales_tax_compliant_flag
    )

    statutory_154a_wht = q2(inp.exports_it_fx_pkr * it_154a_rate + inp.exports_other_fx_pkr * other_154a_rate)
    actual_154a_wht = statutory_154a_wht if inp.wht_154a_paid_pkr is None else q2(inp.wht_154a_paid_pkr)

    ftr_154a_income = ZERO
    ftr_154a_tax = ZERO
    normal_154a_gross = ZERO
    adj_154a_wht = ZERO

    total_exports_gross = inp.exports_it_fx_pkr + inp.exports_other_fx_pkr
    if total_exports_gross > ZERO:
        if inp.exports_it_fx_pkr > ZERO and it_154a_ftr_eligible:
            ftr_154a_income += inp.exports_it_fx_pkr
            ftr_154a_tax += q2(inp.exports_it_fx_pkr * it_154a_rate)
        elif inp.exports_it_fx_pkr > ZERO:
            normal_154a_gross += inp.exports_it_fx_pkr

        if inp.exports_other_fx_pkr > ZERO and other_154a_ftr_eligible:
            ftr_154a_income += inp.exports_other_fx_pkr
            ftr_154a_tax += q2(inp.exports_other_fx_pkr * other_154a_rate)
        elif inp.exports_other_fx_pkr > ZERO:
            normal_154a_gross += inp.exports_other_fx_pkr

        if normal_154a_gross > ZERO:
            adj_154a_wht = q2(actual_154a_wht * (normal_154a_gross / total_exports_gross))
            if not inp.opt_out_154a_ftr:
                warnings.append(
                    "Part/all of Sec 154A exports failed Sec 154A(2) conditions (e.g., sales tax or WHT statement) "
                    "and routed into Normal Tax Regime."
                )

    normal_154a_net = ZERO
    if normal_154a_gross > ZERO:
        export_share_of_exp = q2(inp.exports_expenses_pkr * (normal_154a_gross / total_exports_gross))
        normal_154a_net = max(ZERO, q2(normal_154a_gross - export_share_of_exp))

    trace.append(
        TraceStep(
            step_id="S1_154A",
            label="Section 154A Export of Services Routing",
            statutory_ref="Sec 154A & First Sched. Pt III Div IVA",
            formula=f"IT exports Rs {q2(inp.exports_it_fx_pkr):,.2f} × {it_154a_rate*100:.2f}% + Other exports Rs {q2(inp.exports_other_fx_pkr):,.2f} × {other_154a_rate*100:.2f}%",
            amount_pkr=q2(ftr_154a_tax),
            notes=(
                f"Final tax income: Rs {q2(ftr_154a_income):,.2f} · Normal regime net: Rs {normal_154a_net:,.2f} · "
                f"WHT deducted: Rs {actual_154a_wht:,.2f}"
            ),
        )
    )

    # ------------------------------------------------------------------
    # STEP 2: Section 154B Social Media / Digital Content Creators
    # ------------------------------------------------------------------
    if inp.creator_income_154b_gross_pkr > ZERO and not rules.sec154b_enabled:
        warnings.append(
            f"Sec 154B was introduced in Finance Act 2026 (TY2027); in TY{inp.tax_year} creator income is taxed "
            "under Normal Business Regime with 0% Sec 154B WHT."
        )

    rate_154b = (
        (rules.sec154b_atl_rate if inp.is_atl_filer else rules.sec154b_non_atl_rate)
        if rules.sec154b_enabled
        else Decimal("0.00")
    )
    statutory_154b_wht = q2(inp.creator_income_154b_gross_pkr * rate_154b)
    actual_154b_wht = statutory_154b_wht if inp.wht_154b_paid_pkr is None else q2(inp.wht_154b_paid_pkr)

    ftr_154b_nonres_income = ZERO
    ftr_154b_nonres_tax = ZERO
    normal_154b_net = ZERO
    if inp.creator_income_154b_gross_pkr > ZERO:
        if not inp.is_resident and rules.sec154b_enabled:
            ftr_154b_nonres_income = q2(inp.creator_income_154b_gross_pkr)
            ftr_154b_nonres_tax = q2(inp.creator_income_154b_gross_pkr * rate_154b)
        else:
            normal_154b_net = max(ZERO, q2(inp.creator_income_154b_gross_pkr - inp.creator_expenses_pkr))

    regime_154b_note = (
        "Non-Resident FTR"
        if (not inp.is_resident and rules.sec154b_enabled)
        else ("Resident Minimum Tax" if rules.sec154b_enabled else "Normal Business Regime (Pre-154B)")
    )
    trace.append(
        TraceStep(
            step_id="S2_154B",
            label="Section 154B Creator Income Routing",
            statutory_ref="Sec 154B(3) & First Sched. Pt III Div IIIAB",
            formula=f"Gross Rs {q2(inp.creator_income_154b_gross_pkr):,.2f} × {rate_154b*100:.2f}% ({regime_154b_note})",
            amount_pkr=actual_154b_wht,
            notes=f"Normal regime net: Rs {normal_154b_net:,.2f}",
        )
    )

    # ------------------------------------------------------------------
    # STEP 3: Section 7B / 151 Profit on Debt (<= 5M Final vs > 5M Normal+Min)
    # ------------------------------------------------------------------
    total_pod = q2(inp.profit_on_debt_bank_pkr + inp.profit_on_debt_other_pkr)
    bank_pod_rate = rules.sec151_bank_atl_rate if inp.is_atl_filer else rules.sec151_bank_non_atl_rate
    other_pod_rate = rules.sec151_other_atl_rate if inp.is_atl_filer else rules.sec151_other_non_atl_rate
    statutory_pod_tax = q2(inp.profit_on_debt_bank_pkr * bank_pod_rate + inp.profit_on_debt_other_pkr * other_pod_rate)
    actual_151_wht = statutory_pod_tax if inp.wht_151_paid_pkr is None else q2(inp.wht_151_paid_pkr)

    ftr_7b_income = ZERO
    ftr_7b_tax = ZERO
    normal_pod_income = ZERO
    min_tax_151_floor = ZERO
    if total_pod > ZERO:
        if total_pod <= rules.sec7b_ftr_limit:
            ftr_7b_income = total_pod
            ftr_7b_tax = statutory_pod_tax
        else:
            normal_pod_income = total_pod
            min_tax_151_floor = actual_151_wht

    trace.append(
        TraceStep(
            step_id="S3_7B_151",
            label="Section 7B / 151 Profit on Debt",
            statutory_ref="Sec 7B(3)(b) & Sec 151(3)",
            formula=f"Bank Rs {q2(inp.profit_on_debt_bank_pkr):,.2f} × {bank_pod_rate*100:.2f}% + Other Rs {q2(inp.profit_on_debt_other_pkr):,.2f} × {other_pod_rate*100:.2f}%",
            amount_pkr=ftr_7b_tax if ftr_7b_income > ZERO else min_tax_151_floor,
            notes="FTR separate block (<= Rs 5M)" if total_pod <= rules.sec7b_ftr_limit else "Normal income + Minimum Tax (> Rs 5M)",
        )
    )

    # ------------------------------------------------------------------
    # STEP 4: Local Services Sec 153(1)(b) & Other Local Business Income
    # ------------------------------------------------------------------
    rate_153 = _sec153_rate(rules, inp.local_services_153_category, inp.is_atl_filer)
    statutory_153_wht = q2(inp.local_services_153_gross_pkr * rate_153)
    actual_153_wht = statutory_153_wht if inp.wht_153_paid_pkr is None else q2(inp.wht_153_paid_pkr)

    gross_local_biz = q2(inp.local_services_153_gross_pkr + inp.local_business_other_gross_pkr)
    net_local_biz = max(ZERO, q2(gross_local_biz - inp.local_business_expenses_pkr))
    net_153_income = (
        q2(net_local_biz * (inp.local_services_153_gross_pkr / gross_local_biz))
        if gross_local_biz > ZERO and inp.local_services_153_gross_pkr > ZERO
        else ZERO
    )

    # ------------------------------------------------------------------
    # STEP 5: Aggregate Normal Income & Salaried Classification (75% Test)
    # ------------------------------------------------------------------
    normal_total_income = q2(
        inp.salary_income_pkr
        + normal_154a_net
        + normal_154b_net
        + net_local_biz
        + normal_pod_income
        + inp.other_taxable_income_pkr
    )
    deductible_allowances = min(normal_total_income, q2(inp.zakat_deductible_pkr))
    normal_taxable_income = max(ZERO, q2(normal_total_income - deductible_allowances))

    salary_ratio = (
        (inp.salary_income_pkr / normal_taxable_income)
        if normal_taxable_income > ZERO
        else ZERO
    )
    is_salaried = normal_taxable_income > ZERO and salary_ratio > rules.salaried_threshold_ratio
    classification: Literal["SALARIED", "NON_SALARIED"] = "SALARIED" if is_salaried else "NON_SALARIED"
    classification_label = "Salaried" if is_salaried else "Non-Salaried"

    trace.append(
        TraceStep(
            step_id="S4_CLASSIFY",
            label="Normal Taxable Income & 75% Salaried Classification",
            statutory_ref="First Sched. Pt I Div I Clause (2)",
            formula=f"Salary Rs {q2(inp.salary_income_pkr):,.2f} ÷ Taxable Rs {normal_taxable_income:,.2f} = {(salary_ratio*100).quantize(CENT)}%",
            amount_pkr=normal_taxable_income,
            notes=f"Classification: {classification_label} (salaried threshold > 75%)",
        )
    )

    # ------------------------------------------------------------------
    # STEP 6: Progressive Slab Tax + Section 4AB Surcharge
    # ------------------------------------------------------------------
    slabs = rules.salaried_slabs if is_salaried else rules.non_salaried_slabs
    slab_tax, slab_headroom = _apply_slabs(normal_taxable_income, slabs)

    surcharge_rate = rules.salaried_surcharge_rate if is_salaried else rules.non_salaried_surcharge_rate
    surcharge_thresh = rules.salaried_surcharge_threshold if is_salaried else rules.non_salaried_surcharge_threshold
    surcharge_4ab = q2(slab_tax * surcharge_rate) if normal_taxable_income > surcharge_thresh else ZERO

    normal_tax_before_credits = q2(slab_tax + surcharge_4ab)

    trace.append(
        TraceStep(
            step_id="S5_SLABS_4AB",
            label="Progressive Slab Tax & Sec 4AB Surcharge",
            statutory_ref="First Sched. Pt I Div I & Sec 4AB",
            formula=f"Slab ({slab_headroom.current_slab_label}): Rs {slab_tax:,.2f} + Surcharge ({surcharge_rate*100:.0f}%): Rs {surcharge_4ab:,.2f}",
            amount_pkr=normal_tax_before_credits,
        )
    )

    # ------------------------------------------------------------------
    # STEP 7: Statutory Tax Credits (Sec 61 Donations & Sec 63 VPS)
    # ------------------------------------------------------------------
    sec61_credit = ZERO
    sec63_credit = ZERO
    if normal_taxable_income > ZERO and normal_tax_before_credits > ZERO:
        avg_rate = normal_tax_before_credits / normal_taxable_income

        if inp.charitable_donations_61_pkr > ZERO:
            cap_ratio = rules.sec61_associate_max_ratio if inp.donation_to_associate else rules.sec61_max_ratio
            eligible_donation = min(inp.charitable_donations_61_pkr, normal_taxable_income * cap_ratio)
            sec61_credit = q2(avg_rate * eligible_donation)

        has_salary_or_business = (
            inp.salary_income_pkr > ZERO
            or net_local_biz > ZERO
            or normal_154b_net > ZERO
            or normal_154a_net > ZERO
        )
        if inp.vps_contribution_63_pkr > ZERO and has_salary_or_business:
            eligible_vps = min(inp.vps_contribution_63_pkr, normal_taxable_income * rules.sec63_max_ratio)
            sec63_credit = q2(avg_rate * eligible_vps)

    total_credits = min(normal_tax_before_credits, q2(sec61_credit + sec63_credit))
    if sec61_credit + sec63_credit > normal_tax_before_credits:
        # Pro-rata cap if sum exceeds gross normal tax
        scale = normal_tax_before_credits / (sec61_credit + sec63_credit)
        sec61_credit = q2(sec61_credit * scale)
        sec63_credit = q2(normal_tax_before_credits - sec61_credit)

    normal_tax_after_credits = max(ZERO, q2(normal_tax_before_credits - total_credits))

    trace.append(
        TraceStep(
            step_id="S6_CREDITS",
            label="Tax Credits (Sec 61 Donations & Sec 63 VPS)",
            statutory_ref="Sec 61 & Sec 63 (A/B x C)",
            formula=f"Sec 61 Rs {sec61_credit:,.2f} + Sec 63 Rs {sec63_credit:,.2f} → Normal tax after credits: Rs {normal_tax_after_credits:,.2f}",
            amount_pkr=total_credits,
        )
    )

    # ------------------------------------------------------------------
    # STEP 8: Minimum Tax Floor Comparisons (Sec 154B Res, 153, 151>5M, 235)
    # ------------------------------------------------------------------
    def _attr_normal_tax(stream_net: Decimal) -> Decimal:
        if normal_taxable_income <= ZERO or stream_net <= ZERO:
            return ZERO
        share = min(Decimal("1"), stream_net / normal_taxable_income)
        return q2(normal_tax_after_credits * share)

    attr_154b = _attr_normal_tax(normal_154b_net)
    attr_153 = _attr_normal_tax(net_153_income)
    attr_151 = _attr_normal_tax(normal_pod_income)

    min_excess_154b = max(ZERO, q2(actual_154b_wht - attr_154b)) if (inp.is_resident and normal_154b_net > ZERO) else ZERO
    if inp.is_resident and inp.creator_income_154b_gross_pkr > ZERO and normal_154b_net == ZERO:
        # Even if net profit is 0 due to expenses, 5%/10% WHT deducted is minimum tax
        min_excess_154b = actual_154b_wht

    min_excess_153 = max(ZERO, q2(actual_153_wht - attr_153)) if inp.local_services_153_gross_pkr > ZERO else ZERO
    min_excess_151 = max(ZERO, q2(min_tax_151_floor - attr_151)) if normal_pod_income > ZERO else ZERO

    remaining_normal_for_235 = max(ZERO, q2(normal_tax_after_credits - attr_154b - attr_153 - attr_151))
    min_excess_235 = max(ZERO, q2(inp.wht_235_electricity_min_pkr - remaining_normal_for_235))

    total_min_excess = q2(min_excess_154b + min_excess_153 + min_excess_151 + min_excess_235)

    trace.append(
        TraceStep(
            step_id="S7_MIN_TAX",
            label="Minimum Tax Floor Adjustments",
            statutory_ref="Sec 154B(3), Sec 153(3), Sec 151(3), Sec 235(4)",
            formula=f"Sec 154B Rs {min_excess_154b:,.2f} + Sec 153 Rs {min_excess_153:,.2f} + Sec 151 Rs {min_excess_151:,.2f} + Sec 235 Rs {min_excess_235:,.2f}",
            amount_pkr=total_min_excess,
        )
    )

    # ------------------------------------------------------------------
    # STEP 9: Adjustable WHT & Total Tax Reconciliation
    # ------------------------------------------------------------------
    if inp.wht_231ab_cash_paid_pkr is not None:
        wht_231ab = q2(inp.wht_231ab_cash_paid_pkr)
    else:
        rate_231ab = rules.sec231ab_atl_rate if inp.is_atl_filer else rules.sec231ab_non_atl_rate
        wht_231ab = q2(inp.cash_withdrawn_excess_50k_days_pkr * rate_231ab)

    if inp.wht_236y_foreign_card_paid_pkr is not None:
        wht_236y = q2(inp.wht_236y_foreign_card_paid_pkr)
    else:
        rate_236y = rules.sec236y_atl_rate if inp.is_atl_filer else rules.sec236y_non_atl_rate
        wht_236y = q2(inp.foreign_card_spend_pkr * rate_236y)

    adjustable_breakdown = {
        "sec_149_salary": q2(inp.wht_149_salary_paid_pkr),
        "sec_154a_opted_out_or_normal": adj_154a_wht,
        "sec_231ab_cash_withdrawal": wht_231ab,
        "sec_235_electricity_adjustable": q2(inp.wht_235_electricity_adj_pkr),
        "sec_236_telecom": q2(inp.wht_236_telecom_paid_pkr),
        "sec_236y_foreign_card": wht_236y,
        "sec_147_advance_tax": q2(inp.advance_tax_147_paid_pkr),
    }

    wht_breakdown = {
        **adjustable_breakdown,
        "sec_154a_ftr_deducted": q2(actual_154a_wht - adj_154a_wht),
        "sec_154b_creator": actual_154b_wht,
        "sec_153_local_services": actual_153_wht,
        "sec_151_profit_on_debt": actual_151_wht,
        "sec_235_electricity_minimum": q2(inp.wht_235_electricity_min_pkr),
    }

    total_ftr_tax = q2(ftr_154a_tax + ftr_154b_nonres_tax + ftr_7b_tax)
    total_tax_chargeable = q2(normal_tax_after_credits + total_min_excess + total_ftr_tax)
    total_wht_paid = q2(sum(wht_breakdown.values(), ZERO))

    net_balance = q2(total_tax_chargeable - total_wht_paid)
    admitted_tax_payable = max(ZERO, net_balance)
    refundable_tax = max(ZERO, -net_balance)

    total_economic_income = q2(normal_total_income + ftr_154a_income + ftr_154b_nonres_income + ftr_7b_income)
    effective_rate_pct = (
        ((total_tax_chargeable / total_economic_income) * Decimal("100")).quantize(CENT, rounding=ROUND_HALF_UP)
        if total_economic_income > ZERO
        else ZERO
    )

    trace.append(
        TraceStep(
            step_id="S8_NET_POSITION",
            label="Total Tax Chargeable vs Credits & Net Balance",
            statutory_ref="Sec 4, Sec 168, Sec 169",
            formula=f"Normal Rs {normal_tax_after_credits:,.2f} + Min Tax Rs {total_min_excess:,.2f} + Final Tax Rs {total_ftr_tax:,.2f} − WHT Rs {total_wht_paid:,.2f}",
            amount_pkr=net_balance,
            notes=f"Payable: Rs {admitted_tax_payable:,.2f} · Refundable: Rs {refundable_tax:,.2f}",
        )
    )

    # ------------------------------------------------------------------
    # STEP 10: Section 147 Quarterly Advance Tax Schedule
    # ------------------------------------------------------------------
    if inp.prior_year_non_salary_taxable_income_pkr >= rules.sec147_income_threshold and inp.prior_year_assessed_tax_pkr > ZERO:
        q_amount = q2(inp.prior_year_assessed_tax_pkr / Decimal("4"))
        quarters = ["Q1 (Sep)", "Q2 (Dec)", "Q3 (Mar)", "Q4 (Jun)"]
        adv_schedule = AdvanceTaxSchedule(
            applicable=True,
            reason=f"Prior year non-salary taxable income >= Rs {rules.sec147_income_threshold:,.0f} (Sec 147(2)).",
            annual_estimate_pkr=q2(inp.prior_year_assessed_tax_pkr),
            installments=[
                AdvanceTaxInstallment(quarter=q_name, due_date=d_str, estimated_amount_pkr=q_amount)
                for q_name, d_str in zip(quarters, rules.sec147_due_dates, strict=True)
            ],
        )
    else:
        adv_schedule = AdvanceTaxSchedule(
            applicable=False,
            reason="Exempt: Pure salaried individual or prior-year non-salary/non-FTR income < Rs 1,000,000 (Sec 147(1)/(2)).",
            annual_estimate_pkr=ZERO,
            installments=[],
        )

    return TaxComputationResult(
        tax_year=inp.tax_year,
        rule_version=rules.rule_version,
        finance_act=rules.finance_act,
        taxpayer_classification=classification,
        salary_ratio_of_normal_taxable=salary_ratio.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP),
        normal_total_income_pkr=normal_total_income,
        deductible_allowances_pkr=deductible_allowances,
        normal_taxable_income_pkr=normal_taxable_income,
        ftr_income_total_pkr=q2(ftr_154a_income + ftr_154b_nonres_income + ftr_7b_income),
        ftr_154a_income_pkr=q2(ftr_154a_income),
        ftr_154b_nonresident_income_pkr=q2(ftr_154b_nonres_income),
        ftr_7b_profit_on_debt_pkr=q2(ftr_7b_income),
        exempt_income_pkr=q2(inp.exempt_income_pkr),
        normal_slab_tax_pkr=slab_tax,
        surcharge_4ab_pkr=surcharge_4ab,
        normal_tax_before_credits_pkr=normal_tax_before_credits,
        sec61_donation_credit_pkr=sec61_credit,
        sec63_vps_credit_pkr=sec63_credit,
        total_tax_credits_pkr=total_credits,
        normal_tax_after_credits_pkr=normal_tax_after_credits,
        min_tax_excess_154b_pkr=min_excess_154b,
        min_tax_excess_153_pkr=min_excess_153,
        min_tax_excess_151_pkr=min_excess_151,
        min_tax_excess_235_pkr=min_excess_235,
        total_min_tax_excess_pkr=total_min_excess,
        ftr_154a_tax_pkr=q2(ftr_154a_tax),
        ftr_154b_nonresident_tax_pkr=q2(ftr_154b_nonres_tax),
        ftr_7b_tax_pkr=q2(ftr_7b_tax),
        total_ftr_tax_pkr=total_ftr_tax,
        total_tax_chargeable_pkr=total_tax_chargeable,
        total_wht_and_advance_paid_pkr=total_wht_paid,
        adjustable_wht_breakdown_pkr=adjustable_breakdown,
        wht_breakdown_pkr=wht_breakdown,
        admitted_tax_payable_pkr=admitted_tax_payable,
        refundable_tax_pkr=refundable_tax,
        effective_tax_rate_percent=effective_rate_pct,
        sec182a_late_atl_surcharge_risk_pkr=ZERO if inp.is_atl_filer else rules.sec182a_individual_surcharge,
        slab_headroom=slab_headroom,
        advance_tax_schedule=adv_schedule,
        warnings=warnings,
        trace=trace,
    )
