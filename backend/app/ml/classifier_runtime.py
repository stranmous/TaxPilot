from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import joblib
import pandas as pd
from pydantic import BaseModel, Field, field_validator

_ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"

# Prevents known supermarkets/groceries/household malls from being misclassified as ATM cash withdrawals (Sec 231AB)
_RETAIL_LIVING_GUARD_RE = re.compile(
    r"\b(CARREFOUR|IMTIAZ|AL[- ]?FATAH|METRO\s+CASH|NAHEED|SAFA\s+GOLD|HYPERMARKET|"
    r"SUPERMARKET|GROCER(?:Y|IES)|FAMILY\s+LIVING|HOUSEHOLD\s+EXPENSE|FOODPANDA|POS\s+PURCHASE)\b",
    re.I,
)
_CASH_WDL_EXPLICIT_RE = re.compile(
    r"\b(ATM|CASH\s+WITHDRAWAL|CASH\s+WDL|231AB|SELF\s+COUNTER|CHEQUE\s+CASH)\b",
    re.I,
)

CATEGORY_TO_TAX_SECTION: dict[str, str] = {
    "SALARY": "149",
    "IT_EXPORT_FX_154A": "154A",
    "CREATOR_INCOME_154B": "154B",
    "LOCAL_SERVICE_153": "153",
    "PROFIT_ON_DEBT_151": "151",
    "BUSINESS_EXPENSE": "DEDUCTIBLE_18",
    "PERSONAL_LIVING_EXPENSE": "WEALTH_7089",
    "UTILITY_BILL_235": "235",
    "TELECOM_BILL_236": "236",
    "CASH_WITHDRAWAL_231AB": "231AB",
    "CHARITABLE_DONATION_61": "61",
    "VPS_PENSION_63": "63",
}


class TxClassifyInput(BaseModel):
    raw_narration: str
    amount_pkr: float = Field(ge=0.0)
    direction: Literal["CREDIT", "DEBIT"] = "DEBIT"
    tx_date: str = "2026-11-15"
    bank_or_wallet: str = "HBL"

    @field_validator("direction", mode="before")
    @classmethod
    def _normalize_direction(cls, v: Any) -> Any:
        return v.strip().upper() if isinstance(v, str) else v


class TopPrediction(BaseModel):
    category: str
    probability: float


class TxClassifyResult(BaseModel):
    predicted_category: str
    confidence: float
    suggested_tax_section: str
    needs_review: bool
    model_name: str
    top_3: list[TopPrediction]


@lru_cache(maxsize=1)
def _load_classifier_bundle() -> dict[str, Any]:
    model_path = _ARTIFACTS_DIR / "tx_classifier.joblib"
    if not model_path.exists():
        raise FileNotFoundError(f"Classifier artifact not found at {model_path}. Run ml/training/train_classifier.py first.")
    return joblib.load(model_path)


def classify_transactions(items: list[TxClassifyInput], review_threshold: float = 0.72) -> list[TxClassifyResult]:
    if not items:
        return []
    bundle = _load_classifier_bundle()
    pipe = bundle["pipeline"]
    model_name = str(bundle["model_name"])
    pipe_classes = [str(c) for c in pipe.classes_]

    df = pd.DataFrame([
        {
            "raw_narration": it.raw_narration,
            "amount_pkr": float(it.amount_pkr),
            "direction": it.direction.upper(),
            "tx_date": it.tx_date,
            "bank_or_wallet": it.bank_or_wallet,
        }
        for it in items
    ])
    probs = pipe.predict_proba(df)

    results: list[TxClassifyResult] = []
    living_idx = pipe_classes.index("PERSONAL_LIVING_EXPENSE") if "PERSONAL_LIVING_EXPENSE" in pipe_classes else None
    for it, row_probs in zip(items, probs, strict=True):
        order = row_probs.argsort()[::-1]
        best_idx = int(order[0])
        best_cat = pipe_classes[best_idx]
        best_conf = round(float(row_probs[best_idx]), 4)
        top_3 = [
            TopPrediction(category=pipe_classes[int(i)], probability=round(float(row_probs[int(i)]), 4))
            for i in order[:3]
        ]
        if (
            living_idx is not None
            and it.direction.upper() == "DEBIT"
            and best_cat == "CASH_WITHDRAWAL_231AB"
            and _RETAIL_LIVING_GUARD_RE.search(it.raw_narration)
            and not _CASH_WDL_EXPLICIT_RE.search(it.raw_narration)
        ):
            best_cat = "PERSONAL_LIVING_EXPENSE"
            best_conf = min(0.99, round(max(float(row_probs[living_idx]), 0.88), 4))
            rem = [
                TopPrediction(category=pipe_classes[int(i)], probability=round(float(row_probs[int(i)]), 4))
                for i in order
                if pipe_classes[int(i)] != "PERSONAL_LIVING_EXPENSE"
            ][:2]
            top_3 = [TopPrediction(category="PERSONAL_LIVING_EXPENSE", probability=best_conf), *rem]

        results.append(
            TxClassifyResult(
                predicted_category=best_cat,
                confidence=best_conf,
                suggested_tax_section=CATEGORY_TO_TAX_SECTION.get(best_cat, "NONE"),
                needs_review=best_conf < review_threshold,
                model_name=model_name,
                top_3=top_3,
            )
        )
    return results
