from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class TaxSlab:
    lower_bound: Decimal  # Exclusive lower bound (0 for first slab)
    upper_bound: Decimal | None  # Inclusive upper bound; None means unbounded
    fixed_tax: Decimal
    rate: Decimal  # e.g., Decimal("0.11") for 11%
    label: str


@dataclass(frozen=True)
class TaxYearRules:
    tax_year: int
    rule_version: str
    finance_act: str
    period_start: str
    period_end: str
    return_due_date: str

    # Salaried classification threshold (First Schedule, Part I, Div I, Clause 2)
    salaried_threshold_ratio: Decimal

    # Progressive slabs
    salaried_slabs: tuple[TaxSlab, ...]
    non_salaried_slabs: tuple[TaxSlab, ...]

    # Section 4AB Surcharge
    salaried_surcharge_threshold: Decimal
    salaried_surcharge_rate: Decimal
    non_salaried_surcharge_threshold: Decimal
    non_salaried_surcharge_rate: Decimal

    # Section 154A Export of Services (Div IVA, Part III, First Schedule) - Tenth Sched. exempt
    sec154a_pseb_rate: Decimal
    sec154a_non_pseb_rate: Decimal

    # Section 154B Social Media Creators (Div IIIAB, Part III) - FA 2026 only
    sec154b_enabled: bool
    sec154b_atl_rate: Decimal
    sec154b_non_atl_rate: Decimal

    # Section 7B / 151 Profit on Debt (Div IIIA Part I / Div IA Part III)
    sec7b_ftr_limit: Decimal
    sec151_bank_atl_rate: Decimal
    sec151_bank_non_atl_rate: Decimal
    sec151_other_atl_rate: Decimal
    sec151_other_non_atl_rate: Decimal

    # Section 153(1)(b) Local Services (Div III, Part III) - Minimum Tax
    sec153_ind_prof_atl_rate: Decimal
    sec153_ind_prof_non_atl_rate: Decimal
    sec153_other_services_atl_rate: Decimal
    sec153_other_services_non_atl_rate: Decimal
    sec153_specified_services_atl_rate: Decimal
    sec153_specified_services_non_atl_rate: Decimal

    # Section 231AB Cash Withdrawal > 50,000/day aggregate - Tenth Sched. Rule 10(ga) exempt
    sec231ab_daily_threshold: Decimal
    sec231ab_atl_rate: Decimal
    sec231ab_non_atl_rate: Decimal

    # Section 235 Electricity Consumption - Tenth Sched. Rule 10(i) exempt
    sec235_annual_min_bill_limit: Decimal
    sec235_monthly_adj_threshold: Decimal
    sec235_domestic_non_atl_threshold: Decimal
    sec235_domestic_non_atl_rate: Decimal

    # Section 236 Telephone & Internet - Tenth Sched. Rule 10(l) exempt
    sec236_mobile_internet_rate: Decimal
    sec236_landline_threshold: Decimal
    sec236_landline_rate: Decimal

    # Section 236Y Foreign Card Remittances (Div XXVII, Part IV) - Adjustable
    sec236y_atl_rate: Decimal
    sec236y_non_atl_rate: Decimal

    # Tax Credits (Part III, Chapter III)
    sec61_max_ratio: Decimal
    sec61_associate_max_ratio: Decimal
    sec63_max_ratio: Decimal

    # Advance Tax (Sec 147) & ATL Surcharge (Sec 182A)
    sec147_income_threshold: Decimal
    sec147_due_dates: tuple[str, ...]
    sec182a_individual_surcharge: Decimal

    def to_dict(self) -> dict[str, Any]:
        def _convert(obj: Any) -> Any:
            if isinstance(obj, Decimal):
                return str(obj)
            if isinstance(obj, tuple):
                return [_convert(x) for x in obj]
            if isinstance(obj, list):
                return [_convert(x) for x in obj]
            if isinstance(obj, dict):
                return {k: _convert(v) for k, v in obj.items()}
            return obj

        return _convert(asdict(self))
