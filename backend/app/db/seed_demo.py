from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pymupdf
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.compliance.calendar_engine import sync_compliance_calendar
from app.core.config import get_settings
from app.db.models import (
    Document,
    RiskAssessment,
    TaxComputation,
    TaxProfile,
    Transaction,
    User,
    WealthItem,
)
from app.db.session import SessionLocal
from app.doc_ai.bank_csv_parser import parse_bank_csv
from app.doc_ai.extractors import detect_doc_type, extract_structured_document
from app.doc_ai.ocr_engine import extract_text_from_bytes
from app.doc_ai.vault import store_encrypted_blob
from app.ml.classifier_runtime import CATEGORY_TO_TAX_SECTION, TxClassifyInput, classify_transactions
from app.ml.risk_scorer import RiskScoreInput, score_compliance_risk
from app.security.audit_chain import append_audit_event
from app.security.auth import hash_password
from app.security.crypto import get_crypto_service, sha256_bytes
from app.tax_engine.calculator import ZERO, TaxComputationInput, calculate_tax, q2
from app.tax_engine.wealth_solver import WealthReconciliationInput, reconcile_wealth

DEMO_AS_OF_DATE = date(2026, 11, 22)
SAMPLE_DOCS_DIR = Path(__file__).resolve().parent / "sample_docs"

DEMO_PERSONAS: list[dict[str, str]] = [
    {
        "key": "freelancer_it",
        "email": "hamza.freelancer@taxpilot.pk",
        "password": "DemoPass123!",
        "full_name": "Hamza Tariq",
        "segment": "FREELANCER_IT",
        "city": "Lahore",
        "headline": "PSEB-Registered IT/Software Exporter (Sec 154A @ 0.25% FTR, Linked e-PRC)",
    },
    {
        "key": "salaried_exec",
        "email": "ayesha.salaried@taxpilot.pk",
        "password": "DemoPass123!",
        "full_name": "Ayesha Noor",
        "segment": "SALARIED",
        "city": "Karachi",
        "headline": "Salaried Engineering VP (TY2027 0% Sec 4AB Surcharge vs TY2026 9%, Sec 60/61/63 Credits)",
    },
    {
        "key": "mixed_creator",
        "email": "bilal.mixed@taxpilot.pk",
        "password": "DemoPass123!",
        "full_name": "Bilal Qureshi",
        "segment": "SOLO_BUSINESS_MIXED",
        "city": "Islamabad",
        "headline": "Mixed-Income Consultant & Creator (Sec 153 15%, Sec 154B 5%, Sec 147 Q1-Q4, Unmatched FX)",
    },
]


@dataclass(frozen=True)
class _SampleAsset:
    filename: str
    mime_type: str
    raw_bytes: bytes
    doc_type: str = "AUTO"
    bank_or_wallet: str = "Unknown"
    role: str = "VAULT"  # VAULT | PRCS_LINK | STANDALONE_TRAP


def _render_png(lines: list[str], *, width: int = 1200, height: int = 720) -> bytes:
    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 26)
    except Exception:
        font = ImageFont.load_default(size=22)
    y = 40
    for ln in lines:
        draw.text((44, y), ln, fill=(18, 24, 38), font=font)
        y += 50
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _render_pdf(lines: list[str]) -> bytes:
    pdf = pymupdf.open()
    page = pdf.new_page(width=612, height=792)
    y = 64
    for ln in lines:
        page.insert_text((52, y), ln, fontsize=11.5)
        y += 22
    out = pdf.tobytes()
    pdf.close()
    return out


def _ingest_vault_csv(
    db: Session,
    *,
    user: User,
    tax_year: int,
    asset: _SampleAsset,
    link_fx_to_doc_id: str | None = None,
) -> tuple[Document, list[Transaction]]:
    ocr = extract_text_from_bytes(asset.raw_bytes, asset.filename, asset.mime_type)
    csv_res = parse_bank_csv(ocr.full_text, default_bank=asset.bank_or_wallet, filename=asset.filename)
    doc = Document(
        user_id=user.id,
        tax_year=tax_year,
        doc_type="BANK_CSV",
        original_filename=asset.filename,
        mime_type=asset.mime_type,
        sha256_hash=sha256_bytes(asset.raw_bytes),
        encrypted_blob_path="",
        ocr_status="VERIFIED" if csv_res.arithmetic_valid else "NEEDS_REVIEW",
        overall_confidence=Decimal("1.0000") if csv_res.arithmetic_valid else Decimal("0.7500"),
        extracted_json={
            "ocr_method": ocr.method,
            "detected_bank": csv_res.detected_bank,
            "parsed_row_count": len(csv_res.transactions),
            "skipped_rows": csv_res.skipped_rows,
        },
        arithmetic_valid=csv_res.arithmetic_valid,
        arithmetic_issues_json=csv_res.arithmetic_issues,
    )
    db.add(doc)
    db.flush()
    doc.encrypted_blob_path = store_encrypted_blob(user.id, doc.id, asset.raw_bytes)

    created_txs: list[Transaction] = []
    if csv_res.transactions:
        preds = classify_transactions([
            TxClassifyInput(
                raw_narration=t.raw_narration,
                amount_pkr=float(t.amount_pkr),
                direction=t.direction,
                tx_date=t.tx_date.isoformat(),
                bank_or_wallet=t.bank_or_wallet,
            )
            for t in csv_res.transactions
        ])
        for pt, pred in zip(csv_res.transactions, preds, strict=True):
            eff_cat = pred.predicted_category
            tx = Transaction(
                user_id=user.id,
                tax_year=tax_year,
                source_doc_id=doc.id,
                tx_date=pt.tx_date,
                bank_or_wallet=pt.bank_or_wallet,
                raw_narration=pt.raw_narration,
                amount_pkr=pt.amount_pkr,
                direction=pt.direction,
                predicted_category=pred.predicted_category,
                prediction_confidence=Decimal(str(round(pred.confidence, 4))),
                tax_section=CATEGORY_TO_TAX_SECTION.get(eff_cat, "NONE"),
                wht_amount_pkr=pt.wht_amount_pkr,
                sbp_purpose_code=pt.sbp_purpose_code,
                linked_prc_doc_id=(
                    link_fx_to_doc_id
                    if eff_cat == "IT_EXPORT_FX_154A" and link_fx_to_doc_id is not None
                    else None
                ),
            )
            db.add(tx)
            created_txs.append(tx)
    db.flush()
    return doc, created_txs


def _ingest_vault_doc_only(
    db: Session,
    *,
    user: User,
    tax_year: int,
    asset: _SampleAsset,
) -> Document:
    ocr = extract_text_from_bytes(asset.raw_bytes, asset.filename, asset.mime_type)
    resolved = detect_doc_type(ocr.full_text, filename=asset.filename, requested_type=asset.doc_type)
    ext = extract_structured_document(ocr, filename=asset.filename, requested_type=resolved)
    if not ext.arithmetic_valid:
        raise RuntimeError(f"Seed doc {asset.filename} failed arithmetic validation: {ext.arithmetic_issues}")
    doc = Document(
        user_id=user.id,
        tax_year=tax_year,
        doc_type=ext.detected_doc_type,
        original_filename=asset.filename,
        mime_type=asset.mime_type,
        sha256_hash=sha256_bytes(asset.raw_bytes),
        encrypted_blob_path="",
        ocr_status="VERIFIED" if ext.arithmetic_valid else "NEEDS_REVIEW",
        overall_confidence=Decimal(str(round(ext.overall_confidence, 4))),
        extracted_json={
            "ocr_method": ocr.method,
            "fields": {k: v.model_dump(mode="json") for k, v in ext.fields.items()},
            "statutory_warnings": ext.statutory_warnings,
            "suggested_transaction": ext.suggested_transaction,
        },
        arithmetic_valid=ext.arithmetic_valid,
        arithmetic_issues_json=ext.arithmetic_issues,
    )
    db.add(doc)
    db.flush()
    doc.encrypted_blob_path = store_encrypted_blob(user.id, doc.id, asset.raw_bytes)
    db.flush()
    return doc


def _persist_tax_and_wealth(
    db: Session,
    *,
    user: User,
    tax_year: int,
    tax_input: TaxComputationInput,
    opening_wealth_pkr: Decimal,
    declared_personal_expenses_7089_pkr: Decimal,
    inflow_labels: list[tuple[str, str, Decimal]],
    asset_allocations: list[tuple[str, str, Decimal]],
    remainder_asset_code: tuple[str, str] = ("7006", "Bank Balance & Savings Portfolio"),
    risk_input: RiskScoreInput,
) -> dict[str, Any]:
    res = calculate_tax(tax_input)
    comp = TaxComputation(
        user_id=user.id,
        tax_year=tax_year,
        rule_version=res.rule_version,
        input_snapshot_json=tax_input.model_dump(mode="json"),
        result_json=res.model_dump(mode="json", exclude={"trace"}),
        trace_json=[t.model_dump(mode="json") for t in res.trace],
    )
    db.add(comp)

    total_inflows = q2(sum((q2(amt) for _, _, amt in inflow_labels), ZERO))
    tax_paid_outflow = res.total_wht_and_advance_paid_pkr
    closing_net = q2(opening_wealth_pkr + total_inflows - declared_personal_expenses_7089_pkr - tax_paid_outflow)
    fixed_assets_sum = q2(sum((q2(amt) for _, _, amt in asset_allocations), ZERO))
    rem_amount = q2(closing_net - fixed_assets_sum)
    if rem_amount < ZERO:
        raise ValueError(f"Asset allocations exceed closing net wealth for {user.email}: rem={rem_amount}")

    # Persist itemized DECLARED WealthItem rows for Sec 116 solver & PDF/CSV export
    wealth_rows: list[WealthItem] = []
    for code, lbl, amt in inflow_labels:
        wealth_rows.append(
            WealthItem(
                user_id=user.id,
                tax_year=tax_year,
                iris_code=code,
                item_type="INFLOW",
                label=lbl,
                amount_pkr=q2(amt),
                source="DECLARED",
            )
        )
    wealth_rows.append(
        WealthItem(
            user_id=user.id,
            tax_year=tax_year,
            iris_code="7089",
            item_type="DECLARED_EXPENSE",
            label="Personal & Household Living Expenses (Annex-F)",
            amount_pkr=q2(declared_personal_expenses_7089_pkr),
            source="DECLARED",
        )
    )
    wealth_rows.append(
        WealthItem(
            user_id=user.id,
            tax_year=tax_year,
            iris_code="7099-TAX",
            item_type="TAX_PAID",
            label="Income Tax Withheld & Paid (Ch XII / Sec 147)",
            amount_pkr=q2(tax_paid_outflow),
            source="DECLARED",
        )
    )
    for code, lbl, amt in asset_allocations:
        wealth_rows.append(
            WealthItem(
                user_id=user.id,
                tax_year=tax_year,
                iris_code=code,
                item_type="CLOSING_ASSET",
                label=lbl,
                amount_pkr=q2(amt),
                source="DECLARED",
            )
        )
    wealth_rows.append(
        WealthItem(
            user_id=user.id,
            tax_year=tax_year,
            iris_code=remainder_asset_code[0],
            item_type="CLOSING_ASSET",
            label=remainder_asset_code[1],
            amount_pkr=rem_amount,
            source="DECLARED",
        )
    )
    db.add_all(wealth_rows)

    # Verify reconciliation deterministically inside seed step
    closing_by_code: dict[str, Decimal] = {}
    for w in wealth_rows:
        if w.item_type == "CLOSING_ASSET":
            closing_by_code[w.iris_code] = q2(closing_by_code.get(w.iris_code, ZERO) + w.amount_pkr)

    inflow_by_code: dict[str, Decimal] = {}
    for code, _, amt in inflow_labels:
        inflow_by_code[code] = q2(inflow_by_code.get(code, ZERO) + q2(amt))

    w_res = reconcile_wealth(
        WealthReconciliationInput(
            tax_year=tax_year,
            opening_assets_pkr=opening_wealth_pkr,
            closing_assets_pkr=closing_net,
            closing_property_7002_pkr=closing_by_code.get("7002", ZERO),
            closing_business_capital_7003_pkr=closing_by_code.get("7003", ZERO),
            closing_equipment_7004_pkr=closing_by_code.get("7004", ZERO),
            closing_investments_bank_7006_pkr=closing_by_code.get("7006", ZERO),
            closing_cash_7012_pkr=closing_by_code.get("7012", ZERO),
            inflow_normal_income_7031_pkr=inflow_by_code.get("7031", ZERO),
            inflow_ftr_income_7033_pkr=inflow_by_code.get("7033", ZERO),
            declared_personal_expenses_7089_pkr=declared_personal_expenses_7089_pkr,
            tax_paid_outflow_pkr=tax_paid_outflow,
        )
    )
    if w_res.unreconciled_amount_pkr != ZERO:
        raise RuntimeError(f"Seeded Sec 116 wealth mismatch for {user.email}: {w_res.unreconciled_amount_pkr}")

    risk = score_compliance_risk(risk_input)
    db.add(
        RiskAssessment(
            user_id=user.id,
            tax_year=tax_year,
            overall_score=Decimal(str(risk.overall_score)),
            ml_anomaly_score=Decimal(str(risk.ml_anomaly_score)),
            rule_risk_score=Decimal(str(risk.rule_risk_score)),
            attributions_json=[
                *[a.model_dump(mode="json") for a in risk.ml_attributions],
                *[f.model_dump(mode="json") for f in risk.statutory_red_flags],
            ],
        )
    )
    db.flush()
    return {
        "total_tax_chargeable_pkr": str(res.total_tax_chargeable_pkr),
        "wealth_unreconciled_pkr": str(w_res.unreconciled_amount_pkr),
        "risk_band": risk.risk_band,
    }


def _build_demo_sample_assets() -> dict[str, list[_SampleAsset]]:
    hamza_csv = (
        "Meezan Bank Limited - Current Account Statement\n"
        "Account Title: HAMZA TARIQ\n"
        "Date,Narration,Debit,Credit,Balance,WHT\n"
        "2026-07-08,INWARD FX REMITTANCE UPWORK PAYONEER PRC SBP-9186 USD 6000,,1680000.00,4880000.00,4200.00\n"
        "2026-07-18,POS PURCHASE AL FATAH SUPERMARKET LHR,42000.00,,4838000.00,0.00\n"
        "2026-08-05,INWARD FX REMITTANCE PAYONEER IT EXPORT SBP-9186 USD 6000,,1680000.00,6518000.00,4200.00\n"
        "2026-08-14,1LINK BILL LESCO ELECTRICITY ADV TAX 235,28500.00,,6489500.00,3000.00\n"
        "2026-08-22,AWS CLOUD HOSTING & GITHUB BUSINESS EXPENSE,48000.00,,6441500.00,0.00\n"
        "2026-09-10,INWARD FX REMITTANCE TOPTAL PAYONEER SBP-9186 USD 6000,,1680000.00,8121500.00,4200.00\n"
        "2026-09-19,PTCL FLASH FIBER INTERNET ADV TAX 236,8400.00,,8113100.00,1260.00\n"
        "2026-10-08,INWARD FX REMITTANCE UPWORK PAYONEER PRC SBP-9186 USD 6000,,1680000.00,9793100.00,4200.00\n"
        "2026-10-12,MEEZAN SAVINGS ACCOUNT PROFIT CREDIT SEC 151,,160000.00,9953100.00,32000.00\n"
        "2026-10-20,CARREFOUR & FAMILY LIVING EXPENSES LAHORE,185000.00,,9768100.00,0.00\n"
        "2026-11-12,INWARD FX REMITTANCE PAYONEER PRC SBP-9186 USD 6000,,1680000.00,11448100.00,4200.00\n"
    ).encode("utf-8")

    hamza_prc_png = _render_png([
        "MEEZAN BANK LIMITED - PROCEEDS REALIZATION CERTIFICATE",
        "PRC No: PRC-MEZN-2026-91860",
        "Realization Date: 2026-11-12",
        "SBP Purpose Code: 9186",
        "Foreign Amount: USD 6000.00",
        "Exchange Rate: 280.00",
        "PKR Equivalent: PKR 1,680,000.00",
        "Sec 154A Tax Rate: 0.25%",
        "WHT Deducted: PKR 4,200.00",
    ])

    hamza_lesco_png = _render_png([
        "LAHORE ELECTRIC SUPPLY COMPANY (LESCO)",
        "Reference No: 14-11223-0889900",
        "Billing Month: Nov-2026",
        "Due Date: 2026-11-25",
        "Cost of Electricity: PKR 24,500.00",
        "Adv. Tax u/s 235: PKR 3,000.00",
        "Total Payable: PKR 28,500.00",
    ])

    ayesha_csv = (
        "Habib Bank Limited (HBL) - Salary Account Statement\n"
        "Account Title: AYESHA NOOR\n"
        "Date,Description,Debit,Credit,Balance,WHT\n"
        "2026-07-31,SYSTEMS LIMITED MONTHLY PAYROLL SALARY CREDIT,,950000.00,9450000.00,225000.00\n"
        "2026-08-12,K-ELECTRIC UTILITY BILL ADV TAX 235,38000.00,,9412000.00,3800.00\n"
        "2026-08-31,SYSTEMS LIMITED MONTHLY PAYROLL SALARY CREDIT,,950000.00,10362000.00,225000.00\n"
        "2026-09-16,VISA INTL POS FOREIGN CARD PURCHASE SEC 236Y,160000.00,,10202000.00,8000.00\n"
        "2026-09-30,SYSTEMS LIMITED MONTHLY PAYROLL SALARY CREDIT,,950000.00,11152000.00,225000.00\n"
        "2026-10-15,CHARITY DONATION SHAUKAT KHANUM MEMORIAL HOSPITAL,150000.00,,11002000.00,0.00\n"
        "2026-10-31,SYSTEMS LIMITED MONTHLY PAYROLL SALARY CREDIT,,950000.00,11952000.00,225000.00\n"
        "2026-11-10,NAHEED SUPERMARKET & FAMILY LIVING KHI,240000.00,,11712000.00,0.00\n"
    ).encode("utf-8")

    ayesha_salary_pdf = _render_pdf([
        "SYSTEMS LIMITED KARACHI - SALARY SLIP",
        "Employer: SYSTEMS LIMITED",
        "Pay Period: 2026-10-31",
        "Gross Salary: PKR 950,000.00",
        "Income Tax Sec 149: PKR 225,000.00",
        "Other Deductions: PKR 15,000.00",
        "Net Salary: PKR 710,000.00",
    ])

    ayesha_donation_pdf = _render_pdf([
        "SHAUKAT KHANUM MEMORIAL CANCER HOSPITAL & RESEARCH CENTRE",
        "OFFICIAL CHARITABLE DONATION TAX RECEIPT U/S 61 ITO 2001",
        "Receipt No: SKMCH-2026-5541",
        "Donation Date: 2026-10-15",
        "Amount Received: PKR 150,000.00",
        "Payment Channel: Crossed Banking Cheque HBL",
    ])

    bilal_csv = (
        "Bank Alfalah Limited - Business Account Statement\n"
        "Account Title: BILAL QURESHI CONSULTING\n"
        "Date,Particulars,Debit,Credit,Balance,WHT\n"
        "2026-07-15,CONSULTANCY PAYMENT LOCAL TECH FIRM SEC 153(1)(B),,900000.00,5000000.00,135000.00\n"
        "2026-08-09,GOOGLE IRELAND YOUTUBE ADSENSE CREATOR PAYOUT 154B,,600000.00,5600000.00,30000.00\n"
        "2026-08-25,COWORKING STUDIO RENT & CAMERA EQUIPMENT EXPENSE,195000.00,,5405000.00,0.00\n"
        "2026-09-14,ADVANCE TAX Q1 CHALLAN SEC 147 FBR CPR PAID,195000.00,,5210000.00,0.00\n"
        "2026-10-08,WIRE TRANSFER FOREIGN SOFTWARE CLIENT USD 3200,,900000.00,6110000.00,9000.00\n"
        "2026-10-18,PTCL FLASH FIBER STUDIO INTERNET ADV TAX 236,9200.00,,6100800.00,1200.00\n"
        "2026-11-05,ATM CASH WITHDRAWAL F-7 MARKAZ ISLAMABAD,65000.00,,6035800.00,0.00\n"
        "2026-11-11,SAFA GOLD MALL & HOUSEHOLD EXPENSES ISB,210000.00,,5825800.00,0.00\n"
    ).encode("utf-8")

    bilal_ptcl_png = _render_png([
        "PTCL FLASH FIBER - BROADBAND BILL",
        "Account No: 051-2654321",
        "Billing Period: 2026-10-18",
        "Service Charges: PKR 7,500.00",
        "Adv. Tax u/s 236: PKR 1,200.00",
        "Total Payable: PKR 9,200.00",
    ])

    trap_prc_9471_png = _render_png([
        "HBL PROCEEDS REALIZATION CERTIFICATE (DEMO TRAP)",
        "PRC No: PRC-HBL-2026-94710",
        "Realization Date: 2026-11-14",
        "SBP Purpose Code: 9471",
        "Foreign Amount: USD 2000.00",
        "Exchange Rate: 280.00",
        "PKR Equivalent: PKR 560,000.00",
        "WHT Deducted: PKR 0.00",
    ])

    return {
        "freelancer_it": [
            _SampleAsset("hamza_prc_meezan_9186.png", "image/png", hamza_prc_png, doc_type="PRC", role="PRCS_LINK"),
            _SampleAsset("hamza_lesco_bill_nov2026.png", "image/png", hamza_lesco_png, doc_type="UTILITY_BILL", role="VAULT"),
            _SampleAsset("hamza_meezan_statement_ty2027.csv", "text/csv", hamza_csv, doc_type="BANK_CSV", bank_or_wallet="Meezan Bank", role="CSV"),
        ],
        "salaried_exec": [
            _SampleAsset("ayesha_salary_slip_systems_ltd.pdf", "application/pdf", ayesha_salary_pdf, doc_type="SALARY_SLIP", role="VAULT"),
            _SampleAsset("ayesha_skmch_donation_receipt.pdf", "application/pdf", ayesha_donation_pdf, doc_type="DONATION_RECEIPT", role="VAULT"),
            _SampleAsset("ayesha_hbl_statement_ty2027.csv", "text/csv", ayesha_csv, doc_type="BANK_CSV", bank_or_wallet="HBL", role="CSV"),
        ],
        "mixed_creator": [
            _SampleAsset("bilal_ptcl_bill_nov2026.png", "image/png", bilal_ptcl_png, doc_type="TELECOM_BILL", role="VAULT"),
            _SampleAsset("bilal_alfalah_statement_ty2027.csv", "text/csv", bilal_csv, doc_type="BANK_CSV", bank_or_wallet="Bank Alfalah", role="CSV"),
        ],
        "standalone_demo": [
            _SampleAsset("demo_prc_trap_9471.png", "image/png", trap_prc_9471_png, doc_type="PRC", role="STANDALONE_TRAP"),
        ],
    }


def _write_sample_docs_to_disk(assets_by_key: dict[str, list[_SampleAsset]]) -> list[str]:
    SAMPLE_DOCS_DIR.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    for asset_list in assets_by_key.values():
        for asset in asset_list:
            out_path = SAMPLE_DOCS_DIR / asset.filename
            out_path.write_bytes(asset.raw_bytes)
            written.append(asset.filename)
    return written


def seed_demo_data(db: Session, *, write_sample_docs: bool = True) -> dict[str, Any]:
    """Idempotently seeds 3 Pakistani taxpayer personas across TY2026-TY2027 with verified Sec 116 wealth math."""
    crypto = get_crypto_service()
    assets_by_key = _build_demo_sample_assets()
    sample_files_written: list[str] = _write_sample_docs_to_disk(assets_by_key) if write_sample_docs else []

    created_users: list[str] = []
    skipped_users: list[str] = []
    summaries: dict[str, Any] = {}

    def _create_user_and_profiles(
        *,
        email: str,
        full_name: str,
        cnic: str,
        ntn: str,
        segment: str,
        is_atl: bool,
        is_pseb: bool,
        pseb_num: str | None,
        pseb_expiry: date | None,
        sales_tax_ok: bool,
        prior_non_sal: Decimal,
        prior_tax: Decimal,
        opening_wealth: Decimal,
    ) -> User | None:
        existing = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
        if existing is not None:
            skipped_users.append(email)
            return None

        u = User(
            email=email,
            password_hash=hash_password("DemoPass123!"),
            full_name_enc="",
        )
        db.add(u)
        db.flush()
        u.full_name_enc = crypto.encrypt_str(full_name, aad=f"user:{u.id}:full_name")
        u.cnic_enc = crypto.encrypt_str(cnic, aad=f"user:{u.id}:cnic")
        u.ntn_enc = crypto.encrypt_str(ntn, aad=f"user:{u.id}:ntn")

        for yr in (2026, 2027):
            p = TaxProfile(
                user_id=u.id,
                tax_year=yr,
                taxpayer_segment=segment,
                is_atl_filer=is_atl,
                is_pseb_registered=is_pseb,
                pseb_number_enc=(
                    crypto.encrypt_str(pseb_num, aad=f"profile:{u.id}:{yr}:pseb_number")
                    if pseb_num
                    else None
                ),
                pseb_expiry_date=pseb_expiry,
                sales_tax_compliant_flag=sales_tax_ok,
                opt_out_154a_ftr=False,
                is_resident=True,
                prior_year_non_salary_income=prior_non_sal,
                prior_year_assessed_tax=prior_tax,
                opening_wealth_pkr=opening_wealth,
            )
            db.add(p)
        db.flush()
        created_users.append(email)
        return u

    # ------------------------------------------------------------------
    # Persona 1: Hamza Tariq (Freelancer / IT Exporter, PSEB Registered)
    # ------------------------------------------------------------------
    hamza = _create_user_and_profiles(
        email="hamza.freelancer@taxpilot.pk",
        full_name="Hamza Tariq",
        cnic="35202-4455661-3",
        ntn="4455661-3",
        segment="FREELANCER_IT",
        is_atl=True,
        is_pseb=True,
        pseb_num="PSEB-LHR-2026-8841",
        pseb_expiry=date(2027, 4, 30),
        sales_tax_ok=True,
        prior_non_sal=ZERO,
        prior_tax=ZERO,
        opening_wealth=Decimal("3200000.00"),
    )
    if hamza is not None:
        hamza_prc_doc: Document | None = None
        for asset in assets_by_key["freelancer_it"]:
            if asset.role == "CSV":
                _ingest_vault_csv(
                    db,
                    user=hamza,
                    tax_year=2027,
                    asset=asset,
                    link_fx_to_doc_id=hamza_prc_doc.id if hamza_prc_doc else None,
                )
            else:
                d = _ingest_vault_doc_only(db, user=hamza, tax_year=2027, asset=asset)
                if asset.role == "PRCS_LINK":
                    hamza_prc_doc = d

        hamza_ty26_in = TaxComputationInput(
            tax_year=2026,
            is_atl_filer=True,
            is_pseb_registered=True,
            exports_it_fx_pkr=Decimal("6800000.00"),
            exports_expenses_pkr=Decimal("360000.00"),
            profit_on_debt_bank_pkr=Decimal("240000.00"),
        )
        hamza_ty26_res = calculate_tax(hamza_ty26_in)
        db.add(
            TaxComputation(
                user_id=hamza.id,
                tax_year=2026,
                rule_version=hamza_ty26_res.rule_version,
                input_snapshot_json=hamza_ty26_in.model_dump(mode="json"),
                result_json=hamza_ty26_res.model_dump(mode="json", exclude={"trace"}),
                trace_json=[t.model_dump(mode="json") for t in hamza_ty26_res.trace],
            )
        )

        hamza_ty27_in = TaxComputationInput(
            tax_year=2027,
            is_atl_filer=True,
            is_pseb_registered=True,
            exports_it_fx_pkr=Decimal("8400000.00"),
            exports_expenses_pkr=Decimal("420000.00"),
            profit_on_debt_bank_pkr=Decimal("320000.00"),
            wht_235_electricity_adj_pkr=Decimal("18000.00"),
            wht_236_telecom_paid_pkr=Decimal("14400.00"),
        )
        summaries["hamza.freelancer@taxpilot.pk"] = _persist_tax_and_wealth(
            db,
            user=hamza,
            tax_year=2027,
            tax_input=hamza_ty27_in,
            opening_wealth_pkr=Decimal("3200000.00"),
            declared_personal_expenses_7089_pkr=Decimal("2600000.00"),
            inflow_labels=[
                ("7033", "IT/ITeS Export Receipts u/s 154A + Profit on Debt u/s 7B", Decimal("8720000.00")),
            ],
            asset_allocations=[
                ("7002", "Residential Plot Installments (DHA Phase 7 Lahore)", Decimal("4500000.00")),
                ("7004", "Developer Workstation & MacBook Pro Equipment", Decimal("450000.00")),
                ("7012", "Cash in Hand", Decimal("200000.00")),
            ],
            remainder_asset_code=("7006", "Meezan Bank & Mutual Fund Investments"),
            risk_input=RiskScoreInput(
                tax_year=2027,
                segment="FREELANCER_IT",
                expense_to_revenue_ratio=0.05,
                cash_withdrawal_to_income_ratio=0.04,
                sec116_declared_gap_ratio=0.0,
                bank_floor_plug_ratio=0.0,
                wht_to_total_tax_ratio=1.0,
                monthly_inflow_cv=0.14,
                fx_to_total_income_ratio=0.96,
                unmatched_prc_ratio=0.0,
                round_number_tx_ratio=0.20,
                half_year_turnover_to_100m_ratio=0.04,
            ),
        )
        sync_compliance_calendar(db, user=hamza, tax_year=2027, as_of=DEMO_AS_OF_DATE)
        append_audit_event(
            db,
            user_id=hamza.id,
            action="DEMO_PERSONA_SEEDED",
            resource_type="user",
            resource_id=hamza.id,
            payload={"segment": "FREELANCER_IT"},
        )

    # ------------------------------------------------------------------
    # Persona 2: Ayesha Noor (Salaried Engineering Executive)
    # ------------------------------------------------------------------
    ayesha = _create_user_and_profiles(
        email="ayesha.salaried@taxpilot.pk",
        full_name="Ayesha Noor",
        cnic="42101-7788991-2",
        ntn="7788991-2",
        segment="SALARIED",
        is_atl=True,
        is_pseb=False,
        pseb_num=None,
        pseb_expiry=None,
        sales_tax_ok=True,
        prior_non_sal=ZERO,
        prior_tax=ZERO,
        opening_wealth=Decimal("8500000.00"),
    )
    if ayesha is not None:
        for asset in assets_by_key["salaried_exec"]:
            if asset.role == "CSV":
                _ingest_vault_csv(db, user=ayesha, tax_year=2027, asset=asset)
            else:
                _ingest_vault_doc_only(db, user=ayesha, tax_year=2027, asset=asset)

        ayesha_ty26_in = TaxComputationInput(
            tax_year=2026,
            is_atl_filer=True,
            salary_income_pkr=Decimal("11400000.00"),
            zakat_deductible_pkr=Decimal("120000.00"),
            charitable_donations_61_pkr=Decimal("300000.00"),
            vps_contribution_63_pkr=Decimal("600000.00"),
            wht_149_salary_paid_pkr=Decimal("2950000.00"),
            foreign_card_spend_pkr=Decimal("400000.00"),
        )
        ayesha_ty26_res = calculate_tax(ayesha_ty26_in)
        db.add(
            TaxComputation(
                user_id=ayesha.id,
                tax_year=2026,
                rule_version=ayesha_ty26_res.rule_version,
                input_snapshot_json=ayesha_ty26_in.model_dump(mode="json"),
                result_json=ayesha_ty26_res.model_dump(mode="json", exclude={"trace"}),
                trace_json=[t.model_dump(mode="json") for t in ayesha_ty26_res.trace],
            )
        )

        ayesha_ty27_in = TaxComputationInput(
            tax_year=2027,
            is_atl_filer=True,
            salary_income_pkr=Decimal("11400000.00"),
            zakat_deductible_pkr=Decimal("120000.00"),
            charitable_donations_61_pkr=Decimal("300000.00"),
            vps_contribution_63_pkr=Decimal("600000.00"),
            wht_149_salary_paid_pkr=Decimal("2700000.00"),
            foreign_card_spend_pkr=Decimal("400000.00"),
            wht_235_electricity_adj_pkr=Decimal("24000.00"),
            wht_236_telecom_paid_pkr=Decimal("18000.00"),
        )
        summaries["ayesha.salaried@taxpilot.pk"] = _persist_tax_and_wealth(
            db,
            user=ayesha,
            tax_year=2027,
            tax_input=ayesha_ty27_in,
            opening_wealth_pkr=Decimal("8500000.00"),
            declared_personal_expenses_7089_pkr=Decimal("4900000.00"),
            inflow_labels=[
                ("7031", "Employment Salary Income u/s 12 (Systems Limited)", Decimal("11400000.00")),
            ],
            asset_allocations=[
                ("7002", "Clifton Residential Apartment Karachi", Decimal("8000000.00")),
                ("7012", "Cash in Hand", Decimal("300000.00")),
            ],
            remainder_asset_code=("7006", "HBL Savings & Al Meezan VPS Pension Fund"),
            risk_input=RiskScoreInput(
                tax_year=2027,
                segment="SALARIED",
                expense_to_revenue_ratio=0.0,
                cash_withdrawal_to_income_ratio=0.03,
                sec116_declared_gap_ratio=0.0,
                bank_floor_plug_ratio=0.0,
                wht_to_total_tax_ratio=1.0,
                monthly_inflow_cv=0.05,
                fx_to_total_income_ratio=0.0,
                unmatched_prc_ratio=0.0,
                round_number_tx_ratio=0.10,
                half_year_turnover_to_100m_ratio=0.06,
            ),
        )
        sync_compliance_calendar(db, user=ayesha, tax_year=2027, as_of=DEMO_AS_OF_DATE)
        append_audit_event(
            db,
            user_id=ayesha.id,
            action="DEMO_PERSONA_SEEDED",
            resource_type="user",
            resource_id=ayesha.id,
            payload={"segment": "SALARIED"},
        )

    # ------------------------------------------------------------------
    # Persona 3: Bilal Qureshi (Mixed-Income Consultant & Creator)
    # ------------------------------------------------------------------
    bilal = _create_user_and_profiles(
        email="bilal.mixed@taxpilot.pk",
        full_name="Bilal Qureshi",
        cnic="61101-3344551-7",
        ntn="3344551-7",
        segment="SOLO_BUSINESS_MIXED",
        is_atl=True,
        is_pseb=False,
        pseb_num=None,
        pseb_expiry=None,
        sales_tax_ok=True,
        prior_non_sal=Decimal("4800000.00"),
        prior_tax=Decimal("780000.00"),
        opening_wealth=Decimal("4100000.00"),
    )
    if bilal is not None:
        for asset in assets_by_key["mixed_creator"]:
            if asset.role == "CSV":
                _ingest_vault_csv(db, user=bilal, tax_year=2027, asset=asset)
            else:
                _ingest_vault_doc_only(db, user=bilal, tax_year=2027, asset=asset)

        bilal_ty27_in = TaxComputationInput(
            tax_year=2027,
            is_atl_filer=True,
            is_pseb_registered=False,
            sales_tax_compliant_flag=True,
            local_services_153_gross_pkr=Decimal("3600000.00"),
            local_services_153_category="IND_PROF",
            creator_income_154b_gross_pkr=Decimal("2400000.00"),
            creator_expenses_pkr=Decimal("350000.00"),
            exports_it_fx_pkr=Decimal("1800000.00"),
            exports_expenses_pkr=Decimal("150000.00"),
            local_business_expenses_pkr=Decimal("650000.00"),
            vps_contribution_63_pkr=Decimal("250000.00"),
            wht_236_telecom_paid_pkr=Decimal("22500.00"),
            advance_tax_147_paid_pkr=Decimal("195000.00"),
            prior_year_non_salary_taxable_income_pkr=Decimal("4800000.00"),
            prior_year_assessed_tax_pkr=Decimal("780000.00"),
        )
        bilal_ty27_res = calculate_tax(bilal_ty27_in)
        summaries["bilal.mixed@taxpilot.pk"] = _persist_tax_and_wealth(
            db,
            user=bilal,
            tax_year=2027,
            tax_input=bilal_ty27_in,
            opening_wealth_pkr=Decimal("4100000.00"),
            declared_personal_expenses_7089_pkr=Decimal("3100000.00"),
            inflow_labels=[
                ("7031", "Net Consulting & Creator Income (Sec 153 + Sec 154B)", bilal_ty27_res.normal_total_income_pkr),
                ("7033", "Foreign Consulting Export Receipts u/s 154A (Non-PSEB 1%)", bilal_ty27_res.ftr_income_total_pkr),
            ],
            asset_allocations=[
                ("7003", "Qureshi Media & Software Consulting Capital", Decimal("1200000.00")),
                ("7004", "4K Studio Camera & Server Equipment", Decimal("650000.00")),
                ("7012", "Cash in Hand", Decimal("150000.00")),
            ],
            remainder_asset_code=("7006", "Bank Alfalah Business & Investment Balance"),
            risk_input=RiskScoreInput(
                tax_year=2027,
                segment="SOLO_BUSINESS_MIXED",
                expense_to_revenue_ratio=0.17,
                cash_withdrawal_to_income_ratio=0.06,
                sec116_declared_gap_ratio=0.0,
                bank_floor_plug_ratio=0.0,
                wht_to_total_tax_ratio=0.72,
                monthly_inflow_cv=0.22,
                fx_to_total_income_ratio=round(
                    float(
                        bilal_ty27_res.ftr_income_total_pkr
                        / (bilal_ty27_res.normal_total_income_pkr + bilal_ty27_res.ftr_income_total_pkr)
                    ),
                    4,
                ),
                unmatched_prc_ratio=1.0,
                round_number_tx_ratio=0.25,
                half_year_turnover_to_100m_ratio=0.04,
                missing_wht_evidence_flag=True,
            ),
        )
        sync_compliance_calendar(db, user=bilal, tax_year=2027, as_of=DEMO_AS_OF_DATE)
        append_audit_event(
            db,
            user_id=bilal.id,
            action="DEMO_PERSONA_SEEDED",
            resource_type="user",
            resource_id=bilal.id,
            payload={"segment": "SOLO_BUSINESS_MIXED"},
        )

    db.commit()
    return {
        "created_users": created_users,
        "skipped_users": skipped_users,
        "sample_files_written": sample_files_written,
        "personas": summaries,
    }


def main() -> None:
    get_settings()
    db = SessionLocal()
    try:
        result = seed_demo_data(db, write_sample_docs=True)
        print("TaxPilot demo seed completed:", result)
    finally:
        db.close()


if __name__ == "__main__":
    main()
