from app.tax_engine.rules.base import TaxSlab, TaxYearRules
from app.tax_engine.rules.ty2026 import TY2026_RULES
from app.tax_engine.rules.ty2027 import TY2027_RULES

RULES_BY_TAX_YEAR: dict[int, TaxYearRules] = {
    2026: TY2026_RULES,
    2027: TY2027_RULES,
}


def get_rules_for_tax_year(tax_year: int) -> TaxYearRules:
    if tax_year not in RULES_BY_TAX_YEAR:
        supported = ", ".join(str(y) for y in sorted(RULES_BY_TAX_YEAR))
        raise ValueError(f"Unsupported tax_year={tax_year}. Supported tax years: {supported}.")
    return RULES_BY_TAX_YEAR[tax_year]


__all__ = ["TaxSlab", "TaxYearRules", "RULES_BY_TAX_YEAR", "get_rules_for_tax_year"]
