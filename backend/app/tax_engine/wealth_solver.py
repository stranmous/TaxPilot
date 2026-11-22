from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.tax_engine.calculator import ZERO, _coerce_decimal, q2
from app.tax_engine.rules import RULES_BY_TAX_YEAR


class WealthReconciliationInput(BaseModel):
    tax_year: int = 2027

    # Net Assets Opening & Closing (PKR)
    opening_assets_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    opening_liabilities_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    closing_assets_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    closing_liabilities_pkr: Decimal = Field(default=ZERO, ge=ZERO)

    # Breakdown of closing assets by IRIS 7001-7012 codes (optional detail for mapping)
    closing_property_7002_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    closing_business_capital_7003_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    closing_equipment_7004_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    closing_investments_bank_7006_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    closing_receivables_7007_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    closing_personal_items_7008_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    closing_cash_7012_pkr: Decimal = Field(default=ZERO, ge=ZERO)

    # Inflows (IRIS 7049 = sum of 7031..7048)
    inflow_normal_income_7031_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    inflow_exempt_income_7032_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    inflow_ftr_income_7033_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    inflow_adjustments_7034_pkr: Decimal = Field(default=ZERO)
    inflow_foreign_remittance_7035_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    inflow_inheritance_7036_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    inflow_gift_7037_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    inflow_asset_gain_7038_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    inflow_other_7048_pkr: Decimal = Field(default=ZERO, ge=ZERO)

    # Outflows & Personal Expenses (IRIS 7089 + 7099)
    declared_personal_expenses_7089_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    tax_paid_outflow_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    outflow_gift_7091_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    outflow_asset_loss_7092_pkr: Decimal = Field(default=ZERO, ge=ZERO)
    outflow_other_7098_pkr: Decimal = Field(default=ZERO, ge=ZERO)

    # Independent bank-statement outflow evidence (Anti-Plug Guard)
    bank_inferred_expense_floor_pkr: Decimal | None = Field(default=None, ge=ZERO)

    @field_validator("*", mode="before")
    @classmethod
    def _coerce_decimal_fields(cls, v: Any, info: Any) -> Any:
        if info.field_name and info.field_name.endswith("_pkr"):
            return _coerce_decimal(v)
        return v


class WealthReconciliationResult(BaseModel):
    tax_year: int
    opening_net_wealth_pkr: Decimal
    closing_net_wealth_pkr: Decimal
    net_wealth_change_pkr: Decimal

    total_inflows_7049_pkr: Decimal
    total_outflows_pkr: Decimal
    declared_personal_expenses_7089_pkr: Decimal

    unreconciled_amount_pkr: Decimal
    reconciliation_status: Literal[
        "RECONCILED",
        "UNEXPLAINED_WEALTH_GAIN_SEC111_RISK",
        "UNACCOUNTED_OUTFLOW_OR_MISSING_ASSET",
    ]

    # Anti-Plug Check
    bank_inferred_expense_floor_pkr: Decimal | None
    expense_underdeclaration_flag: bool
    expense_floor_shortfall_pkr: Decimal
    stress_tested_unreconciled_pkr: Decimal
    stress_tested_status: Literal[
        "RECONCILED",
        "UNEXPLAINED_WEALTH_GAIN_SEC111_RISK",
        "UNACCOUNTED_OUTFLOW_OR_MISSING_ASSET",
    ]

    explanation: str
    warnings: list[str] = Field(default_factory=list)


def _classify_gap(gap: Decimal, tolerance: Decimal = Decimal("1.00")) -> Literal[
    "RECONCILED",
    "UNEXPLAINED_WEALTH_GAIN_SEC111_RISK",
    "UNACCOUNTED_OUTFLOW_OR_MISSING_ASSET",
]:
    if abs(gap) <= tolerance:
        return "RECONCILED"
    if gap < ZERO:
        # Inflows - Outflows < Net Wealth Increase -> Assets increased more than explained funds (Sec 111!)
        return "UNEXPLAINED_WEALTH_GAIN_SEC111_RISK"
    return "UNACCOUNTED_OUTFLOW_OR_MISSING_ASSET"


def reconcile_wealth(inp: WealthReconciliationInput) -> WealthReconciliationResult:
    if inp.tax_year not in RULES_BY_TAX_YEAR:
        raise ValueError(
            f"Unsupported tax year {inp.tax_year}. Supported: {sorted(RULES_BY_TAX_YEAR)}."
        )
    opening_net = q2(inp.opening_assets_pkr - inp.opening_liabilities_pkr)
    closing_net = q2(inp.closing_assets_pkr - inp.closing_liabilities_pkr)
    wealth_change = q2(closing_net - opening_net)

    total_inflows = q2(
        inp.inflow_normal_income_7031_pkr
        + inp.inflow_exempt_income_7032_pkr
        + inp.inflow_ftr_income_7033_pkr
        + inp.inflow_adjustments_7034_pkr
        + inp.inflow_foreign_remittance_7035_pkr
        + inp.inflow_inheritance_7036_pkr
        + inp.inflow_gift_7037_pkr
        + inp.inflow_asset_gain_7038_pkr
        + inp.inflow_other_7048_pkr
    )

    total_outflows = q2(
        inp.declared_personal_expenses_7089_pkr
        + inp.tax_paid_outflow_pkr
        + inp.outflow_gift_7091_pkr
        + inp.outflow_asset_loss_7092_pkr
        + inp.outflow_other_7098_pkr
    )

    # IRIS Formula: (Inflows - Outflows) - (Closing Net Wealth - Opening Net Wealth)
    unreconciled = q2((total_inflows - total_outflows) - wealth_change)
    status = _classify_gap(unreconciled)

    warnings: list[str] = []
    underdeclared = False
    shortfall = ZERO
    stress_unreconciled = unreconciled

    if inp.bank_inferred_expense_floor_pkr is not None and inp.bank_inferred_expense_floor_pkr > ZERO:
        floor = q2(inp.bank_inferred_expense_floor_pkr)
        if inp.declared_personal_expenses_7089_pkr < q2(floor * Decimal("0.85")):
            underdeclared = True
            shortfall = q2(floor - inp.declared_personal_expenses_7089_pkr)
            stress_outflows = q2(total_outflows + shortfall)
            stress_unreconciled = q2((total_inflows - stress_outflows) - wealth_change)
            warnings.append(
                f"Anti-Plug Alert: Declared personal expenses (Rs {inp.declared_personal_expenses_7089_pkr:,.2f}) "
                f"are below 85% of bank-inferred living/utility outflows (Rs {floor:,.2f}). "
                f"Using verified bank outflows shifts Sec 116 reconciliation to Rs {stress_unreconciled:,.2f}."
            )

    stress_status = _classify_gap(stress_unreconciled)

    if status == "RECONCILED" and not underdeclared:
        explanation = (
            f"Section 116 Wealth Statement reconciles cleanly: Opening Net Wealth (Rs {opening_net:,.2f}) + "
            f"Inflows (Rs {total_inflows:,.2f}) - Outflows (Rs {total_outflows:,.2f}) = Closing Net Wealth (Rs {closing_net:,.2f})."
        )
    elif status == "UNEXPLAINED_WEALTH_GAIN_SEC111_RISK":
        explanation = (
            f"Unexplained net wealth increase of Rs {abs(unreconciled):,.2f}: Closing Net Wealth grew by "
            f"Rs {wealth_change:,.2f}, exceeding net disposable inflows (Rs {q2(total_inflows - total_outflows):,.2f}). "
            "Exposes taxpayer to Section 111 unexplained income/asset proceedings."
        )
    elif status == "UNACCOUNTED_OUTFLOW_OR_MISSING_ASSET":
        explanation = (
            f"Unreconciled surplus of Rs {unreconciled:,.2f}: Net inflows exceed wealth growth plus declared outflows. "
            "Either personal expenses (7089) are understated or closing cash/bank balances (7006/7012) are omitted."
        )
    else:
        explanation = (
            f"Declared figures appear reconciled (Rs {unreconciled:,.2f}), BUT bank-inferred living expenses "
            f"expose a hidden Rs {shortfall:,.2f} expense plug (stress-tested gap: Rs {stress_unreconciled:,.2f})."
        )

    return WealthReconciliationResult(
        tax_year=inp.tax_year,
        opening_net_wealth_pkr=opening_net,
        closing_net_wealth_pkr=closing_net,
        net_wealth_change_pkr=wealth_change,
        total_inflows_7049_pkr=total_inflows,
        total_outflows_pkr=total_outflows,
        declared_personal_expenses_7089_pkr=q2(inp.declared_personal_expenses_7089_pkr),
        unreconciled_amount_pkr=unreconciled,
        reconciliation_status=status,
        bank_inferred_expense_floor_pkr=q2(inp.bank_inferred_expense_floor_pkr)
        if inp.bank_inferred_expense_floor_pkr is not None
        else None,
        expense_underdeclaration_flag=underdeclared,
        expense_floor_shortfall_pkr=shortfall,
        stress_tested_unreconciled_pkr=stress_unreconciled,
        stress_tested_status=stress_status,
        explanation=explanation,
        warnings=warnings,
    )
