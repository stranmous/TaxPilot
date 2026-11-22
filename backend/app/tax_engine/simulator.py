from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.tax_engine.calculator import (
    ZERO,
    TaxComputationInput,
    TaxComputationResult,
    calculate_tax,
    q2,
)
from app.tax_engine.rules import get_rules_for_tax_year

ScenarioId = Literal[
    "pseb_registration",
    "sec154a_opt_out",
    "unclaimed_wht_recovery",
    "sec63_vps_contribution",
    "sec61_charitable_donation",
    "atl_filer_status",
]


class SimulationParams(BaseModel):
    pseb_annual_fee_pkr: Decimal = Field(default=Decimal("1000.00"), ge=ZERO)
    proposed_vps_contribution_pkr: Decimal | None = Field(default=None, ge=ZERO)
    proposed_donation_61_pkr: Decimal | None = Field(default=None, ge=ZERO)
    unclaimed_sec236_telecom_pkr: Decimal = Field(default=Decimal("18000.00"), ge=ZERO)
    unclaimed_sec236y_card_pkr: Decimal = Field(default=Decimal("6000.00"), ge=ZERO)
    unclaimed_sec235_adj_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    scenarios: list[ScenarioId] | None = None


class ScenarioOutcome(BaseModel):
    scenario_id: ScenarioId
    title: str
    statutory_ref: str
    applicable: bool
    baseline_tax_chargeable_pkr: Decimal
    scenario_tax_chargeable_pkr: Decimal
    baseline_net_payable_pkr: Decimal
    scenario_net_payable_pkr: Decimal
    tax_savings_pkr: Decimal
    net_cash_benefit_pkr: Decimal
    action_summary: str


class SimulationBatchResult(BaseModel):
    tax_year: int
    baseline: TaxComputationResult
    scenarios: list[ScenarioOutcome]
    best_scenario_id: ScenarioId | None
    total_identified_savings_pkr: Decimal


def run_simulations(
    baseline_input: TaxComputationInput,
    params: SimulationParams | None = None,
) -> SimulationBatchResult:
    p = params or SimulationParams()
    baseline = calculate_tax(baseline_input)
    rules = get_rules_for_tax_year(baseline_input.tax_year)

    selected = set(
        p.scenarios
        or [
            "pseb_registration",
            "sec154a_opt_out",
            "unclaimed_wht_recovery",
            "sec63_vps_contribution",
            "sec61_charitable_donation",
            "atl_filer_status",
        ]
    )
    outcomes: list[ScenarioOutcome] = []

    # 1. PSEB Registration (0.25% vs 1.0% under Sec 154A)
    if "pseb_registration" in selected:
        if baseline_input.exports_it_fx_pkr > ZERO and not baseline_input.is_pseb_registered:
            alt_in = baseline_input.model_copy(
                update={"is_pseb_registered": True, "wht_154a_paid_pkr": None}
            )
            alt = calculate_tax(alt_in)
            gross_savings = q2(baseline.total_tax_chargeable_pkr - alt.total_tax_chargeable_pkr)
            net_benefit = q2(gross_savings - p.pseb_annual_fee_pkr)
            outcomes.append(
                ScenarioOutcome(
                    scenario_id="pseb_registration",
                    title="Register with PSEB for 0.25% IT Export Rate",
                    statutory_ref="Sec 154A(1)(a) & First Sched. Pt III Div IVA",
                    applicable=True,
                    baseline_tax_chargeable_pkr=baseline.total_tax_chargeable_pkr,
                    scenario_tax_chargeable_pkr=alt.total_tax_chargeable_pkr,
                    baseline_net_payable_pkr=baseline.admitted_tax_payable_pkr,
                    scenario_net_payable_pkr=alt.admitted_tax_payable_pkr,
                    tax_savings_pkr=gross_savings,
                    net_cash_benefit_pkr=net_benefit,
                    action_summary=(
                        f"Moving from 1.0% to 0.25% FTR saves Rs {gross_savings:,.2f} in tax "
                        f"(Rs {net_benefit:,.2f} net after Rs {p.pseb_annual_fee_pkr:,.0f} PSEB fee)."
                    ),
                )
            )
        else:
            outcomes.append(
                ScenarioOutcome(
                    scenario_id="pseb_registration",
                    title="Register with PSEB for 0.25% IT Export Rate",
                    statutory_ref="Sec 154A(1)(a)",
                    applicable=False,
                    baseline_tax_chargeable_pkr=baseline.total_tax_chargeable_pkr,
                    scenario_tax_chargeable_pkr=baseline.total_tax_chargeable_pkr,
                    baseline_net_payable_pkr=baseline.admitted_tax_payable_pkr,
                    scenario_net_payable_pkr=baseline.admitted_tax_payable_pkr,
                    tax_savings_pkr=ZERO,
                    net_cash_benefit_pkr=ZERO,
                    action_summary="Already PSEB-registered or no IT export proceeds entered.",
                )
            )

    # 2. Section 154A(3) FTR Opt-Out vs Normal Business Regime
    if "sec154a_opt_out" in selected:
        has_exports = (baseline_input.exports_it_fx_pkr + baseline_input.exports_other_fx_pkr) > ZERO
        if has_exports:
            toggled_opt_out = not baseline_input.opt_out_154a_ftr
            alt_in = baseline_input.model_copy(update={"opt_out_154a_ftr": toggled_opt_out})
            alt = calculate_tax(alt_in)
            savings = q2(baseline.total_tax_chargeable_pkr - alt.total_tax_chargeable_pkr)
            direction_label = "Opt out of Sec 154A FTR -> Normal Regime" if toggled_opt_out else "Stay in Sec 154A Final Tax Regime"
            outcomes.append(
                ScenarioOutcome(
                    scenario_id="sec154a_opt_out",
                    title=f"Sec 154A(3) Regime Comparison ({direction_label})",
                    statutory_ref="Sec 154A(3)",
                    applicable=True,
                    baseline_tax_chargeable_pkr=baseline.total_tax_chargeable_pkr,
                    scenario_tax_chargeable_pkr=alt.total_tax_chargeable_pkr,
                    baseline_net_payable_pkr=baseline.admitted_tax_payable_pkr,
                    scenario_net_payable_pkr=alt.admitted_tax_payable_pkr,
                    tax_savings_pkr=savings,
                    net_cash_benefit_pkr=savings,
                    action_summary=(
                        f"{direction_label} changes tax by Rs {-savings:,.2f} "
                        f"({'saves' if savings > 0 else 'costs extra'} Rs {abs(savings):,.2f})."
                    ),
                )
            )
        else:
            outcomes.append(
                ScenarioOutcome(
                    scenario_id="sec154a_opt_out",
                    title="Sec 154A(3) Regime Comparison",
                    statutory_ref="Sec 154A(3)",
                    applicable=False,
                    baseline_tax_chargeable_pkr=baseline.total_tax_chargeable_pkr,
                    scenario_tax_chargeable_pkr=baseline.total_tax_chargeable_pkr,
                    baseline_net_payable_pkr=baseline.admitted_tax_payable_pkr,
                    scenario_net_payable_pkr=baseline.admitted_tax_payable_pkr,
                    tax_savings_pkr=ZERO,
                    net_cash_benefit_pkr=ZERO,
                    action_summary="No Sec 154A export receipts to compare FTR vs Normal Regime.",
                )
            )

    # 3. Unclaimed Adjustable WHT Recovery (Sec 236, 236Y, 235 Adj)
    if "unclaimed_wht_recovery" in selected:
        alt_in = baseline_input.model_copy(
            update={
                "wht_236_telecom_paid_pkr": baseline_input.wht_236_telecom_paid_pkr + p.unclaimed_sec236_telecom_pkr,
                "wht_236y_foreign_card_paid_pkr": (
                    (baseline_input.wht_236y_foreign_card_paid_pkr or baseline.adjustable_wht_breakdown_pkr["sec_236y_foreign_card"])
                    + p.unclaimed_sec236y_card_pkr
                ),
                "wht_235_electricity_adj_pkr": baseline_input.wht_235_electricity_adj_pkr + p.unclaimed_sec235_adj_pkr,
            }
        )
        alt = calculate_tax(alt_in)
        net_delta = q2(
            (baseline.admitted_tax_payable_pkr - baseline.refundable_tax_pkr)
            - (alt.admitted_tax_payable_pkr - alt.refundable_tax_pkr)
        )
        outcomes.append(
            ScenarioOutcome(
                scenario_id="unclaimed_wht_recovery",
                title="Claim Unclaimed Adjustable WHT Bills (Sec 236 / 236Y / 235)",
                statutory_ref="Sec 168, Sec 236, Sec 236Y, Sec 235(4)(b)",
                applicable=net_delta > ZERO,
                baseline_tax_chargeable_pkr=baseline.total_tax_chargeable_pkr,
                scenario_tax_chargeable_pkr=alt.total_tax_chargeable_pkr,
                baseline_net_payable_pkr=baseline.admitted_tax_payable_pkr,
                scenario_net_payable_pkr=alt.admitted_tax_payable_pkr,
                tax_savings_pkr=net_delta,
                net_cash_benefit_pkr=net_delta,
                action_summary=f"Uploading telecom/card/utility tax certificates recovers Rs {net_delta:,.2f} in adjustable credits.",
            )
        )

    # 4. Section 63 Approved VPS Pension Contribution
    if "sec63_vps_contribution" in selected:
        max_vps_eligible = q2(baseline.normal_taxable_income_pkr * rules.sec63_max_ratio)
        target_vps = (
            p.proposed_vps_contribution_pkr
            if p.proposed_vps_contribution_pkr is not None
            else max_vps_eligible
        )
        applicable = baseline.normal_tax_after_credits_pkr > ZERO and target_vps > baseline_input.vps_contribution_63_pkr
        if applicable:
            alt_in = baseline_input.model_copy(update={"vps_contribution_63_pkr": target_vps})
            alt = calculate_tax(alt_in)
            savings = q2(baseline.total_tax_chargeable_pkr - alt.total_tax_chargeable_pkr)
            outcomes.append(
                ScenarioOutcome(
                    scenario_id="sec63_vps_contribution",
                    title="Maximize Sec 63 Approved VPS Pension Credit (20% Cap)",
                    statutory_ref="Sec 63",
                    applicable=True,
                    baseline_tax_chargeable_pkr=baseline.total_tax_chargeable_pkr,
                    scenario_tax_chargeable_pkr=alt.total_tax_chargeable_pkr,
                    baseline_net_payable_pkr=baseline.admitted_tax_payable_pkr,
                    scenario_net_payable_pkr=alt.admitted_tax_payable_pkr,
                    tax_savings_pkr=savings,
                    net_cash_benefit_pkr=savings,
                    action_summary=(
                        f"Contributing Rs {target_vps:,.0f} (20% cap = Rs {max_vps_eligible:,.0f}) "
                        f"reduces tax by Rs {savings:,.2f} at your average rate."
                    ),
                )
            )
        else:
            outcomes.append(
                ScenarioOutcome(
                    scenario_id="sec63_vps_contribution",
                    title="Maximize Sec 63 Approved VPS Pension Credit",
                    statutory_ref="Sec 63",
                    applicable=False,
                    baseline_tax_chargeable_pkr=baseline.total_tax_chargeable_pkr,
                    scenario_tax_chargeable_pkr=baseline.total_tax_chargeable_pkr,
                    baseline_net_payable_pkr=baseline.admitted_tax_payable_pkr,
                    scenario_net_payable_pkr=baseline.admitted_tax_payable_pkr,
                    tax_savings_pkr=ZERO,
                    net_cash_benefit_pkr=ZERO,
                    action_summary="No remaining normal tax liability or VPS credit already maximized.",
                )
            )

    # 5. Section 61 Charitable Donation Credit
    if "sec61_charitable_donation" in selected:
        cap_ratio = rules.sec61_associate_max_ratio if baseline_input.donation_to_associate else rules.sec61_max_ratio
        max_don_eligible = q2(baseline.normal_taxable_income_pkr * cap_ratio)
        target_don = (
            p.proposed_donation_61_pkr
            if p.proposed_donation_61_pkr is not None
            else min(max_don_eligible, q2(baseline.normal_taxable_income_pkr * Decimal("0.10")))
        )
        applicable = baseline.normal_tax_after_credits_pkr > ZERO and target_don > baseline_input.charitable_donations_61_pkr
        if applicable:
            alt_in = baseline_input.model_copy(update={"charitable_donations_61_pkr": target_don})
            alt = calculate_tax(alt_in)
            savings = q2(baseline.total_tax_chargeable_pkr - alt.total_tax_chargeable_pkr)
            outcomes.append(
                ScenarioOutcome(
                    scenario_id="sec61_charitable_donation",
                    title="Claim Sec 61 Approved NPO Donation Credit (Banking Channel)",
                    statutory_ref="Sec 61",
                    applicable=True,
                    baseline_tax_chargeable_pkr=baseline.total_tax_chargeable_pkr,
                    scenario_tax_chargeable_pkr=alt.total_tax_chargeable_pkr,
                    baseline_net_payable_pkr=baseline.admitted_tax_payable_pkr,
                    scenario_net_payable_pkr=alt.admitted_tax_payable_pkr,
                    tax_savings_pkr=savings,
                    net_cash_benefit_pkr=savings,
                    action_summary=(
                        f"Donating Rs {target_don:,.0f} via crossed cheque/banking channel ({cap_ratio * 100:.0f}% cap = Rs {max_don_eligible:,.0f}) "
                        f"cuts tax by Rs {savings:,.2f}."
                    ),
                )
            )
        else:
            outcomes.append(
                ScenarioOutcome(
                    scenario_id="sec61_charitable_donation",
                    title="Claim Sec 61 Approved NPO Donation Credit",
                    statutory_ref="Sec 61",
                    applicable=False,
                    baseline_tax_chargeable_pkr=baseline.total_tax_chargeable_pkr,
                    scenario_tax_chargeable_pkr=baseline.total_tax_chargeable_pkr,
                    baseline_net_payable_pkr=baseline.admitted_tax_payable_pkr,
                    scenario_net_payable_pkr=baseline.admitted_tax_payable_pkr,
                    tax_savings_pkr=ZERO,
                    net_cash_benefit_pkr=ZERO,
                    action_summary="No remaining normal tax liability or donation credit already at target.",
                )
            )

    # 6. ATL Filer vs Non-ATL Cost Comparison (Tenth Schedule + Sec 182A)
    if "atl_filer_status" in selected:
        alt_in = baseline_input.model_copy(
            update={
                "is_atl_filer": not baseline_input.is_atl_filer,
                "wht_154b_paid_pkr": None,
                "wht_153_paid_pkr": None,
                "wht_151_paid_pkr": None,
                "wht_231ab_cash_paid_pkr": None,
                "wht_236y_foreign_card_paid_pkr": None,
            }
        )
        alt = calculate_tax(alt_in)
        if not baseline_input.is_atl_filer:
            # Switching Non-ATL -> ATL saves WHT excess + Sec 182A surcharge
            wht_saved = q2(baseline.total_wht_and_advance_paid_pkr - alt.total_wht_and_advance_paid_pkr)
            total_saved = q2(max(ZERO, wht_saved) + rules.sec182a_individual_surcharge)
            outcomes.append(
                ScenarioOutcome(
                    scenario_id="atl_filer_status",
                    title="Restore Active Taxpayer List (ATL) Status",
                    statutory_ref="Tenth Schedule & Sec 182A",
                    applicable=True,
                    baseline_tax_chargeable_pkr=baseline.total_tax_chargeable_pkr,
                    scenario_tax_chargeable_pkr=alt.total_tax_chargeable_pkr,
                    baseline_net_payable_pkr=baseline.admitted_tax_payable_pkr,
                    scenario_net_payable_pkr=alt.admitted_tax_payable_pkr,
                    tax_savings_pkr=max(ZERO, q2(baseline.total_tax_chargeable_pkr - alt.total_tax_chargeable_pkr)),
                    net_cash_benefit_pkr=total_saved,
                    action_summary=(
                        f"Becoming ATL avoids Tenth Schedule +100% WHT penalty and saves Rs {rules.sec182a_individual_surcharge:,.0f} "
                        f"Sec 182A surcharge (total impact: Rs {total_saved:,.2f})."
                    ),
                )
            )
        else:
            # Already ATL: show penalty cost avoided relative to becoming Non-ATL
            extra_wht = q2(alt.total_wht_and_advance_paid_pkr - baseline.total_wht_and_advance_paid_pkr)
            avoided = q2(max(ZERO, extra_wht) + rules.sec182a_individual_surcharge)
            outcomes.append(
                ScenarioOutcome(
                    scenario_id="atl_filer_status",
                    title="ATL Compliance Shield (Penalty Avoided vs Non-ATL)",
                    statutory_ref="Tenth Schedule & Sec 182A",
                    applicable=True,
                    baseline_tax_chargeable_pkr=baseline.total_tax_chargeable_pkr,
                    scenario_tax_chargeable_pkr=alt.total_tax_chargeable_pkr,
                    baseline_net_payable_pkr=baseline.admitted_tax_payable_pkr,
                    scenario_net_payable_pkr=alt.admitted_tax_payable_pkr,
                    tax_savings_pkr=max(ZERO, q2(alt.total_tax_chargeable_pkr - baseline.total_tax_chargeable_pkr)),
                    net_cash_benefit_pkr=avoided,
                    action_summary=(
                        f"Maintaining ATL by filing before Sep 30 shields you from Rs {avoided:,.2f} "
                        f"in Tenth Schedule WHT doubling + Rs {rules.sec182a_individual_surcharge:,.0f} Sec 182A surcharge."
                    ),
                )
            )

    actionable = [
        s for s in outcomes
        if s.applicable and s.net_cash_benefit_pkr > ZERO and s.scenario_id != "atl_filer_status"
    ]
    if not actionable:
        actionable = [s for s in outcomes if s.applicable and s.net_cash_benefit_pkr > ZERO]

    best = max(actionable, key=lambda x: x.net_cash_benefit_pkr).scenario_id if actionable else None
    total_identified = q2(
        sum(
            (s.net_cash_benefit_pkr for s in outcomes if s.applicable and s.net_cash_benefit_pkr > ZERO and not (s.scenario_id == "atl_filer_status" and baseline_input.is_atl_filer)),
            ZERO,
        )
    )

    return SimulationBatchResult(
        tax_year=baseline_input.tax_year,
        baseline=baseline,
        scenarios=outcomes,
        best_scenario_id=best,
        total_identified_savings_pkr=total_identified,
    )
