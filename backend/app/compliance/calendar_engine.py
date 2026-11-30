from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    ComplianceEvent,
    Document,
    TaxComputation,
    TaxProfile,
    Transaction,
    User,
    WealthItem,
)
from app.tax_engine.calculator import ZERO, q2
from app.tax_engine.rules import RULES_BY_TAX_YEAR, get_rules_for_tax_year

_SEVERITY_RANK: dict[str, int] = {
    "CRITICAL": 0,
    "HIGH": 1,
    "MEDIUM": 2,
    "INFO": 3,
}


class ComplianceEventOut(BaseModel):
    id: str
    tax_year: int
    event_type: str
    event_key: str
    title: str
    due_date: date
    severity: str
    status: str
    statutory_ref: str
    days_until_due: int
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class ComplianceSummaryOut(BaseModel):
    total_events: int
    open_count: int
    critical_count: int
    high_count: int
    medium_count: int
    info_count: int
    completed_count: int
    dismissed_count: int
    resolved_count: int


class ComplianceCalendarResponse(BaseModel):
    tax_year: int
    as_of: date
    summary: ComplianceSummaryOut
    events: list[ComplianceEventOut]


@dataclass(frozen=True)
class _CandidateEvent:
    event_key: str
    event_type: str
    title: str
    due_date: date
    severity: Literal["CRITICAL", "HIGH", "MEDIUM", "INFO"]
    statutory_ref: str
    metadata: dict[str, Any]
    auto_resolved: bool = False


def _deadline_severity(days_until_due: int) -> Literal["CRITICAL", "HIGH", "MEDIUM", "INFO"]:
    if days_until_due < 0:
        return "CRITICAL"
    if days_until_due <= 30:
        return "HIGH"
    if days_until_due <= 90:
        return "MEDIUM"
    return "INFO"


def _effective_tx_category(tx: Transaction) -> str:
    return (tx.user_confirmed_category or tx.predicted_category or "UNKNOWN").strip()


def _build_candidates(
    db: Session,
    *,
    user: User,
    tax_year: int,
    as_of: date,
) -> list[_CandidateEvent]:
    rules = get_rules_for_tax_year(tax_year)

    profile = db.execute(
        select(TaxProfile).where(
            TaxProfile.user_id == user.id,
            TaxProfile.tax_year == tax_year,
        )
    ).scalar_one_or_none()

    is_atl = profile.is_atl_filer if profile else True
    is_pseb = profile.is_pseb_registered if profile else False
    pseb_expiry = profile.pseb_expiry_date if profile else None
    sales_tax_compliant = profile.sales_tax_compliant_flag if profile else True
    prior_non_salary = q2(profile.prior_year_non_salary_income) if profile else ZERO
    prior_assessed_tax = q2(profile.prior_year_assessed_tax) if profile else ZERO

    txs = (
        db.execute(
            select(Transaction).where(
                Transaction.user_id == user.id,
                Transaction.tax_year == tax_year,
            )
        )
        .scalars()
        .all()
    )
    docs = (
        db.execute(
            select(Document).where(
                Document.user_id == user.id,
                Document.tax_year == tax_year,
            )
        )
        .scalars()
        .all()
    )
    latest_comp = db.execute(
        select(TaxComputation)
        .where(
            TaxComputation.user_id == user.id,
            TaxComputation.tax_year == tax_year,
        )
        .order_by(TaxComputation.computed_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    wealth_rows = (
        db.execute(
            select(WealthItem).where(
                WealthItem.user_id == user.id,
                WealthItem.tax_year == tax_year,
            )
        )
        .scalars()
        .all()
    )

    candidates: list[_CandidateEvent] = []

    # 1. Statutory Return & Sec 116 Wealth Statement Deadline (Sep 30)
    return_due = date.fromisoformat(rules.return_due_date)
    days_to_return = (return_due - as_of).days
    candidates.append(
        _CandidateEvent(
            event_key="RETURN_FILING_DEADLINE",
            event_type="RETURN_FILING_DEADLINE",
            title=f"TY{tax_year} FBR Income Tax Return & Sec 116 Wealth Statement Due ({return_due.isoformat()})",
            due_date=return_due,
            severity=_deadline_severity(days_to_return),
            statutory_ref="Sec 118 & Sec 116",
            metadata={
                "event_key": "RETURN_FILING_DEADLINE",
                "finance_act": rules.finance_act,
                "return_due_date": return_due.isoformat(),
                "days_until_due": days_to_return,
            },
        )
    )

    # 2. Section 182A ATL Late-Filing Surcharge Risk (Rs 25,000 TY2027 FA2026 / Rs 1,000 TY2026)
    sec182a_fee = q2(rules.sec182a_individual_surcharge)
    sec182a_ref = "Sec 182A (FA 2026)" if tax_year >= 2027 else "Sec 182A"
    if not is_atl or days_to_return < 0 or days_to_return <= 60:
        if not is_atl or days_to_return < 0:
            sev_182a: Literal["CRITICAL", "HIGH", "MEDIUM", "INFO"] = "CRITICAL"
            reason_182a = (
                "Taxpayer is currently Non-ATL and faces doubled withholding rates plus ATL surcharge."
                if not is_atl
                else f"Return due date ({return_due.isoformat()}) passed; late ATL inclusion triggers statutory surcharge."
            )
        else:
            sev_182a = "MEDIUM"
            reason_182a = f"File within {days_to_return} day(s) by {return_due.isoformat()} to preserve ATL status without penalty."

        candidates.append(
            _CandidateEvent(
                event_key="SEC182A_ATL_SURCHARGE_RISK",
                event_type="SEC182A_ATL_SURCHARGE_RISK",
                title=f"Sec 182A Late-Filer ATL Restoration Surcharge Risk (Rs {sec182a_fee:,.0f})",
                due_date=return_due,
                severity=sev_182a,
                statutory_ref=sec182a_ref,
                metadata={
                    "event_key": "SEC182A_ATL_SURCHARGE_RISK",
                    "surcharge_pkr": str(sec182a_fee),
                    "is_atl_filer": is_atl,
                    "reason": reason_182a,
                },
            )
        )

    # Aggregates over transactions
    total_credits = ZERO
    total_debits = ZERO
    non_salary_credits = ZERO
    fx_it_export_credits = ZERO
    unmatched_fx_txs: list[Transaction] = []
    sbp_9471_tx_ids: list[str] = []
    bank_living_floor = ZERO

    for tx in txs:
        eff = _effective_tx_category(tx)
        amt = q2(tx.amount_pkr)
        if tx.direction == "CREDIT":
            total_credits = q2(total_credits + amt)
            if eff in {"CREATOR_INCOME_154B", "LOCAL_SERVICE_153", "PROFIT_ON_DEBT_151"}:
                non_salary_credits = q2(non_salary_credits + amt)
            if eff == "IT_EXPORT_FX_154A":
                fx_it_export_credits = q2(fx_it_export_credits + amt)
                if not tx.linked_prc_doc_id:
                    unmatched_fx_txs.append(tx)
        else:
            total_debits = q2(total_debits + amt)
            if eff in {"PERSONAL_LIVING_EXPENSE", "UTILITY_BILL_235", "TELECOM_BILL_236"}:
                bank_living_floor = q2(bank_living_floor + amt)

        if tx.sbp_purpose_code and tx.sbp_purpose_code.strip() == "9471":
            sbp_9471_tx_ids.append(tx.id)

    # 3. Section 147 Quarterly Advance Tax Schedule
    comp_adv_sched = (
        latest_comp.result_json.get("advance_tax_schedule")
        if latest_comp and isinstance(latest_comp.result_json, dict)
        else None
    )
    comp_adv_applicable = bool(isinstance(comp_adv_sched, dict) and comp_adv_sched.get("applicable"))
    adv_applicable = (
        prior_non_salary >= rules.sec147_income_threshold
        or comp_adv_applicable
        or non_salary_credits >= rules.sec147_income_threshold
    )
    if adv_applicable:
        installments_from_comp = (
            comp_adv_sched.get("installments", []) if isinstance(comp_adv_sched, dict) else []
        )
        comp_adv_paid = ZERO
        if latest_comp and isinstance(latest_comp.input_snapshot_json, dict):
            try:
                comp_adv_paid = q2(
                    Decimal(str(latest_comp.input_snapshot_json.get("advance_tax_147_paid_pkr", "0")))
                )
            except Exception:
                comp_adv_paid = ZERO

        cumulative_estimate = ZERO
        for idx, due_str in enumerate(rules.sec147_due_dates, start=1):
            q_due = date.fromisoformat(due_str)
            q_label = f"Q{idx}"
            est_amt = ZERO
            if idx - 1 < len(installments_from_comp):
                try:
                    est_amt = q2(Decimal(str(installments_from_comp[idx - 1].get("estimated_amount_pkr", "0"))))
                except Exception:
                    est_amt = ZERO
            elif prior_assessed_tax > ZERO:
                est_amt = q2(prior_assessed_tax / Decimal("4"))

            cumulative_estimate = q2(cumulative_estimate + est_amt)
            is_covered = comp_adv_paid >= cumulative_estimate and est_amt > ZERO
            q_days = (q_due - as_of).days
            if is_covered:
                q_sev: Literal["CRITICAL", "HIGH", "MEDIUM", "INFO"] = "INFO"
                q_title = f"Sec 147 Quarterly Advance Tax {q_label} Covered ({q_due.isoformat()}) — Est. Rs {est_amt:,.0f} Paid"
            elif q_days < 0:
                q_sev = "CRITICAL"
                q_title = f"Sec 147 Quarterly Advance Tax {q_label} Due ({q_due.isoformat()}) — Est. Rs {est_amt:,.0f}"
            elif q_days <= 21:
                q_sev = "HIGH"
                q_title = f"Sec 147 Quarterly Advance Tax {q_label} Due ({q_due.isoformat()}) — Est. Rs {est_amt:,.0f}"
            elif q_days <= 60:
                q_sev = "MEDIUM"
                q_title = f"Sec 147 Quarterly Advance Tax {q_label} Due ({q_due.isoformat()}) — Est. Rs {est_amt:,.0f}"
            else:
                q_sev = "INFO"
                q_title = f"Sec 147 Quarterly Advance Tax {q_label} Due ({q_due.isoformat()}) — Est. Rs {est_amt:,.0f}"

            candidates.append(
                _CandidateEvent(
                    event_key=f"SEC147_{q_label}",
                    event_type="SEC147_ADVANCE_TAX",
                    title=q_title,
                    due_date=q_due,
                    severity=q_sev,
                    statutory_ref="Sec 147(4A)/(5)",
                    metadata={
                        "event_key": f"SEC147_{q_label}",
                        "quarter": q_label,
                        "estimated_amount_pkr": str(est_amt),
                        "advance_tax_paid_recorded_pkr": str(comp_adv_paid),
                        "covered_by_recorded_payments": is_covered,
                    },
                    auto_resolved=is_covered,
                )
            )

    # 4. PSEB Registration Renewal or Missing PSEB Savings Opportunity
    if is_pseb and pseb_expiry is not None:
        days_pseb = (pseb_expiry - as_of).days
        if days_pseb < 0:
            pseb_sev: Literal["CRITICAL", "HIGH", "MEDIUM", "INFO"] = "CRITICAL"
            pseb_title = f"PSEB Registration EXPIRED ({pseb_expiry.isoformat()}) — Renew to Keep 0.25% Rate"
        elif days_pseb <= 45:
            pseb_sev = "HIGH"
            pseb_title = f"PSEB Registration Expires in {days_pseb} Day(s) ({pseb_expiry.isoformat()})"
        elif days_pseb <= 90:
            pseb_sev = "MEDIUM"
            pseb_title = f"PSEB Annual Renewal Upcoming ({pseb_expiry.isoformat()})"
        else:
            pseb_sev = "INFO"
            pseb_title = f"PSEB Active Certificate Valid Until {pseb_expiry.isoformat()} (0.25% Rate Eligible)"

        candidates.append(
            _CandidateEvent(
                event_key="PSEB_RENEWAL_ALERT",
                event_type="PSEB_RENEWAL_ALERT",
                title=pseb_title,
                due_date=pseb_expiry,
                severity=pseb_sev,
                statutory_ref="Sec 154A(1)(a) & Div IVA",
                metadata={
                    "event_key": "PSEB_RENEWAL_ALERT",
                    "pseb_expiry_date": pseb_expiry.isoformat(),
                    "days_until_expiry": days_pseb,
                },
            )
        )
    elif is_pseb and pseb_expiry is None:
        candidates.append(
            _CandidateEvent(
                event_key="PSEB_RENEWAL_ALERT",
                event_type="PSEB_RENEWAL_ALERT",
                title="PSEB Expiry Date Missing — Record Certificate Expiry to Safeguard 0.25% Export Rate",
                due_date=return_due,
                severity="MEDIUM",
                statutory_ref="Sec 154A(1)(a) & Div IVA",
                metadata={"event_key": "PSEB_RENEWAL_ALERT", "pseb_expiry_date": None},
            )
        )
    elif (not is_pseb) and fx_it_export_credits > ZERO:
        savings_075 = q2(fx_it_export_credits * (rules.sec154a_non_pseb_rate - rules.sec154a_pseb_rate))
        candidates.append(
            _CandidateEvent(
                event_key="PSEB_UNREGISTERED_SAVINGS_ALERT",
                event_type="PSEB_UNREGISTERED_SAVINGS_ALERT",
                title=f"Register with PSEB to Cut IT Export Tax from 1.0% to 0.25% (Save Rs {savings_075:,.0f})",
                due_date=return_due,
                severity="HIGH",
                statutory_ref="Sec 154A(1)(a) & First Sched. Div IVA",
                metadata={
                    "event_key": "PSEB_UNREGISTERED_SAVINGS_ALERT",
                    "fx_it_export_credits_pkr": str(fx_it_export_credits),
                    "potential_savings_pkr": str(savings_075),
                },
            )
        )

    # 5. Unmatched Foreign IT Export Receipts Missing Bank e-PRC Evidence
    if unmatched_fx_txs:
        unmatched_sum = q2(sum((q2(t.amount_pkr) for t in unmatched_fx_txs), ZERO))
        unmatched_sev: Literal["CRITICAL", "HIGH", "MEDIUM", "INFO"] = (
            "CRITICAL" if (len(unmatched_fx_txs) >= 3 or unmatched_sum >= Decimal("1000000.00")) else "HIGH"
        )
        candidates.append(
            _CandidateEvent(
                event_key="UNMATCHED_FX_PRC_ALERT",
                event_type="UNMATCHED_FX_PRC_ALERT",
                title=(
                    f"{len(unmatched_fx_txs)} IT Export Remittance(s) Totaling Rs {unmatched_sum:,.0f} "
                    "Lack Linked Bank e-PRC Evidence"
                ),
                due_date=min(as_of, return_due),
                severity=unmatched_sev,
                statutory_ref="Sec 154A(1) & SBP e-PRC",
                metadata={
                    "event_key": "UNMATCHED_FX_PRC_ALERT",
                    "unmatched_count": len(unmatched_fx_txs),
                    "unmatched_amount_pkr": str(unmatched_sum),
                    "transaction_ids": [t.id for t in unmatched_fx_txs[:25]],
                },
            )
        )

    # 6. SBP Purpose Code 9471 Home Remittance Misclassification Trap
    sbp_9471_doc_ids: list[str] = []
    bad_arith_docs: list[Document] = []
    dup_docs: list[Document] = []

    for doc in docs:
        if not doc.arithmetic_valid:
            bad_arith_docs.append(doc)
        if doc.is_duplicate_of is not None:
            dup_docs.append(doc)
        if doc.doc_type == "PRC" and isinstance(doc.extracted_json, dict):
            fields = doc.extracted_json.get("fields") or {}
            sbp_field = fields.get("sbp_purpose_code") if isinstance(fields, dict) else None
            sbp_val = str(sbp_field.get("value", "")).strip() if isinstance(sbp_field, dict) else ""
            warnings_list = doc.extracted_json.get("statutory_warnings") or []
            has_9471_warn = any("SBP_9471" in str(w) for w in warnings_list)
            if sbp_val == "9471" or has_9471_warn:
                sbp_9471_doc_ids.append(doc.id)

    if sbp_9471_tx_ids or sbp_9471_doc_ids:
        candidates.append(
            _CandidateEvent(
                event_key="SBP_9471_PURPOSE_CODE_TRAP",
                event_type="SBP_9471_PURPOSE_CODE_TRAP",
                title=(
                    "CRITICAL: SBP Purpose Code 9471 (Home Remittance) Detected — "
                    "Cannot Claim 0.25%/1% Sec 154A IT Export Rate Without Bank Code Correction to 9186"
                ),
                due_date=min(as_of, return_due),
                severity="CRITICAL",
                statutory_ref="Sec 154A / Sec 111(4) / SBP FE Manual",
                metadata={
                    "event_key": "SBP_9471_PURPOSE_CODE_TRAP",
                    "affected_tx_count": len(sbp_9471_tx_ids),
                    "affected_prc_doc_count": len(sbp_9471_doc_ids),
                    "affected_doc_ids": sbp_9471_doc_ids,
                },
            )
        )

    # 7. Sec 154A(2)(c) Sales Tax Return Condition for Non-PSEB Exporters
    if fx_it_export_credits > ZERO and (not is_pseb) and (not sales_tax_compliant):
        candidates.append(
            _CandidateEvent(
                event_key="SEC154A_SALES_TAX_COMPLIANCE_ALERT",
                event_type="SEC154A_SALES_TAX_COMPLIANCE_ALERT",
                title=(
                    "Sec 154A(2)(c) Compliance Risk: Non-PSEB Exporters Must File Sales Tax Returns Where Required "
                    "or Sec 154A Final Tax Regime Disqualifies"
                ),
                due_date=min(as_of, return_due),
                severity="CRITICAL",
                statutory_ref="Sec 154A(2)(c)",
                metadata={
                    "event_key": "SEC154A_SALES_TAX_COMPLIANCE_ALERT",
                    "fx_it_export_credits_pkr": str(fx_it_export_credits),
                    "sales_tax_compliant_flag": sales_tax_compliant,
                },
            )
        )

    # 8. Document Arithmetic Consistency Alert
    if bad_arith_docs:
        candidates.append(
            _CandidateEvent(
                event_key="DOC_ARITHMETIC_REVIEW_ALERT",
                event_type="DOC_ARITHMETIC_REVIEW_ALERT",
                title=(
                    f"{len(bad_arith_docs)} Vault Document(s) Failed Arithmetic Validation "
                    "(Manual Review Required)"
                ),
                due_date=min(as_of, return_due),
                severity="HIGH",
                statutory_ref="Sec 174 & Evidence Audit",
                metadata={
                    "event_key": "DOC_ARITHMETIC_REVIEW_ALERT",
                    "document_count": len(bad_arith_docs),
                    "filenames": [d.original_filename for d in bad_arith_docs[:15]],
                },
            )
        )

    # 9. Duplicate Document Alert
    if dup_docs:
        candidates.append(
            _CandidateEvent(
                event_key="DOC_DUPLICATE_ALERT",
                event_type="DOC_DUPLICATE_ALERT",
                title=(
                    f"{len(dup_docs)} Duplicate Document(s) Detected in Vault — "
                    "Excluded from Double-Claiming WHT Credits"
                ),
                due_date=min(as_of, return_due),
                severity="MEDIUM",
                statutory_ref="Sec 168 & Audit Safeguard",
                metadata={
                    "event_key": "DOC_DUPLICATE_ALERT",
                    "duplicate_count": len(dup_docs),
                    "filenames": [d.original_filename for d in dup_docs[:15]],
                },
            )
        )

    # 10. Sec 116 Wealth Statement Personal Expense Anti-Plug Alert
    declared_7089_rows = [
        w for w in wealth_rows if w.iris_code == "7089" and w.source == "DECLARED"
    ]
    if not declared_7089_rows:
        declared_7089_rows = [
            w for w in wealth_rows if w.iris_code == "7089" and w.source == "RECONCILE_SNAPSHOT"
        ]
    declared_7089_total = q2(sum((q2(w.amount_pkr) for w in declared_7089_rows), ZERO))
    if bank_living_floor > ZERO and declared_7089_total < q2(bank_living_floor * Decimal("0.85")):
        shortfall = q2(bank_living_floor - declared_7089_total)
        candidates.append(
            _CandidateEvent(
                event_key="SEC116_WEALTH_ANTI_PLUG_ALERT",
                event_type="SEC116_WEALTH_ANTI_PLUG_ALERT",
                title=(
                    f"Sec 116 Anti-Plug Alert: Declared Annex-F Expenses (Rs {declared_7089_total:,.0f}) "
                    f"Are Below 85% of Bank-Inferred Living Outflows (Rs {bank_living_floor:,.0f})"
                ),
                due_date=return_due,
                severity="HIGH",
                statutory_ref="Sec 116(1)(d) & Sec 111",
                metadata={
                    "event_key": "SEC116_WEALTH_ANTI_PLUG_ALERT",
                    "declared_7089_pkr": str(declared_7089_total),
                    "bank_inferred_floor_pkr": str(bank_living_floor),
                    "shortfall_pkr": str(shortfall),
                },
            )
        )

    # 11. Sec 165AB Central Data Hub Rs 100M Bank Reporting Threshold
    sec165ab_limit = Decimal("100000000.00")
    if total_credits >= sec165ab_limit or total_debits >= sec165ab_limit:
        candidates.append(
            _CandidateEvent(
                event_key="SEC165AB_BANK_REPORTING_ALERT",
                event_type="SEC165AB_BANK_REPORTING_ALERT",
                title=(
                    "Sec 165AB Central Data Hub Alert: Aggregate Bank Turnover Exceeds Rs 100 Million "
                    "(Automated Bank-to-PRAL Reporting)"
                ),
                due_date=return_due,
                severity="HIGH",
                statutory_ref="Sec 165AB (FA 2026)",
                metadata={
                    "event_key": "SEC165AB_BANK_REPORTING_ALERT",
                    "total_credits_pkr": str(total_credits),
                    "total_debits_pkr": str(total_debits),
                },
            )
        )

    return candidates


def _serialize_events(rows: list[ComplianceEvent], as_of: date) -> ComplianceCalendarResponse:
    # Assume tax_year from rows if available; caller overrides explicitly
    events_out: list[ComplianceEventOut] = []
    crit = high = med = info = 0
    open_c = comp_c = dism_c = res_c = 0

    for r in rows:
        meta = dict(r.metadata_json or {})
        ev_key = str(meta.get("event_key") or r.event_type)
        days = (r.due_date - as_of).days
        events_out.append(
            ComplianceEventOut(
                id=r.id,
                tax_year=r.tax_year,
                event_type=r.event_type,
                event_key=ev_key,
                title=r.title,
                due_date=r.due_date,
                severity=r.severity,
                status=r.status,
                statutory_ref=r.statutory_ref,
                days_until_due=days,
                metadata_json=meta,
            )
        )
        if r.status == "OPEN":
            open_c += 1
            if r.severity == "CRITICAL":
                crit += 1
            elif r.severity == "HIGH":
                high += 1
            elif r.severity == "MEDIUM":
                med += 1
            else:
                info += 1
        elif r.status == "COMPLETED":
            comp_c += 1
        elif r.status == "DISMISSED":
            dism_c += 1
        elif r.status == "RESOLVED":
            res_c += 1

    events_out.sort(
        key=lambda e: (
            0 if e.status == "OPEN" else 1,
            _SEVERITY_RANK.get(e.severity, 9),
            e.due_date,
            e.event_key,
        )
    )
    tax_yr = rows[0].tax_year if rows else 2027
    return ComplianceCalendarResponse(
        tax_year=tax_yr,
        as_of=as_of,
        summary=ComplianceSummaryOut(
            total_events=len(events_out),
            open_count=open_c,
            critical_count=crit,
            high_count=high,
            medium_count=med,
            info_count=info,
            completed_count=comp_c,
            dismissed_count=dism_c,
            resolved_count=res_c,
        ),
        events=events_out,
    )


def sync_compliance_calendar(
    db: Session,
    *,
    user: User,
    tax_year: int,
    as_of: date | None = None,
) -> ComplianceCalendarResponse:
    """Evaluates all statutory compliance triggers and idempotently syncs ComplianceEvent rows."""
    if tax_year not in RULES_BY_TAX_YEAR:
        raise ValueError(f"Unsupported tax year {tax_year}. Supported: {sorted(RULES_BY_TAX_YEAR)}.")
    eval_date = as_of or date.today()
    candidates = _build_candidates(db, user=user, tax_year=tax_year, as_of=eval_date)

    existing_rows = (
        db.execute(
            select(ComplianceEvent).where(
                ComplianceEvent.user_id == user.id,
                ComplianceEvent.tax_year == tax_year,
            )
        )
        .scalars()
        .all()
    )
    by_key: dict[str, ComplianceEvent] = {}
    for row in existing_rows:
        key = str((row.metadata_json or {}).get("event_key") or row.event_type)
        by_key[key] = row

    active_keys = {c.event_key for c in candidates}
    for cand in candidates:
        existing = by_key.get(cand.event_key)
        if existing is None:
            new_row = ComplianceEvent(
                user_id=user.id,
                tax_year=tax_year,
                event_type=cand.event_type,
                title=cand.title,
                due_date=cand.due_date,
                severity=cand.severity,
                status="RESOLVED" if cand.auto_resolved else "OPEN",
                statutory_ref=cand.statutory_ref,
                metadata_json=dict(cand.metadata),
            )
            db.add(new_row)
            by_key[cand.event_key] = new_row
        else:
            existing.event_type = cand.event_type
            existing.title = cand.title
            existing.due_date = cand.due_date
            existing.severity = cand.severity
            existing.statutory_ref = cand.statutory_ref
            # Assign a fresh dict so SQLAlchemy tracks JSON updates reliably
            existing.metadata_json = dict(cand.metadata)
            if cand.auto_resolved and existing.status == "OPEN":
                existing.status = "RESOLVED"
            elif not cand.auto_resolved and existing.status == "RESOLVED":
                existing.status = "OPEN"

    for key, row in by_key.items():
        if key not in active_keys and row.status == "OPEN":
            row.status = "RESOLVED"

    db.commit()
    refreshed = (
        db.execute(
            select(ComplianceEvent).where(
                ComplianceEvent.user_id == user.id,
                ComplianceEvent.tax_year == tax_year,
            )
        )
        .scalars()
        .all()
    )
    resp = _serialize_events(refreshed, eval_date)
    resp.tax_year = tax_year
    return resp


def get_compliance_calendar(
    db: Session,
    *,
    user: User,
    tax_year: int,
    as_of: date | None = None,
    refresh: bool = True,
) -> ComplianceCalendarResponse:
    if tax_year not in RULES_BY_TAX_YEAR:
        raise ValueError(f"Unsupported tax year {tax_year}. Supported: {sorted(RULES_BY_TAX_YEAR)}.")
    eval_date = as_of or date.today()
    if refresh:
        return sync_compliance_calendar(db, user=user, tax_year=tax_year, as_of=eval_date)

    rows = (
        db.execute(
            select(ComplianceEvent).where(
                ComplianceEvent.user_id == user.id,
                ComplianceEvent.tax_year == tax_year,
            )
        )
        .scalars()
        .all()
    )
    resp = _serialize_events(rows, eval_date)
    resp.tax_year = tax_year
    return resp


def update_compliance_event_status(
    db: Session,
    *,
    user: User,
    event_id: str,
    new_status: Literal["OPEN", "COMPLETED", "DISMISSED"],
) -> ComplianceEventOut:
    row = db.execute(
        select(ComplianceEvent).where(
            ComplianceEvent.id == event_id,
            ComplianceEvent.user_id == user.id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise KeyError("Compliance event not found.")
    row.status = new_status
    db.commit()
    db.refresh(row)
    meta = dict(row.metadata_json or {})
    return ComplianceEventOut(
        id=row.id,
        tax_year=row.tax_year,
        event_type=row.event_type,
        event_key=str(meta.get("event_key") or row.event_type),
        title=row.title,
        due_date=row.due_date,
        severity=row.severity,
        status=row.status,
        statutory_ref=row.statutory_ref,
        days_until_due=(row.due_date - date.today()).days,
        metadata_json=meta,
    )
