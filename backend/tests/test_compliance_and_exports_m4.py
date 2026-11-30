from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import date
from decimal import Decimal

import pymupdf
import pytest
from PIL import Image, ImageDraw, ImageFont

from app.compliance.calendar_engine import sync_compliance_calendar
from app.db.models import ComplianceEvent, Document, RiskAssessment, Transaction, WealthItem
from app.db.seed_demo import DEMO_PERSONAS, seed_demo_data
from app.exports.packager import (
    _resolve_safe_export_target,
    verify_export_zip_bytes,
)


def _register_and_login(
    client,
    *,
    email: str,
    full_name: str,
    segment: str = "FREELANCER_IT",
    cnic: str = "35202-1122334-5",
    ntn: str = "1122334-5",
):
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "full_name": full_name,
            "cnic": cnic,
            "ntn": ntn,
            "taxpayer_segment": segment,
        },
    )
    assert reg.status_code == 201, reg.text
    data = reg.json()
    return data["user"]["id"], {"Authorization": f"Bearer {data['access_token']}"}


def _render_png(lines: list[str]) -> bytes:
    img = Image.new("RGB", (1150, 620), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 26)
    except Exception:
        font = ImageFont.load_default(size=22)
    y = 40
    for ln in lines:
        draw.text((40, y), ln, fill=(15, 20, 30), font=font)
        y += 50
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_compliance_calendar_date_boundaries_and_rule_triggers(client, db_session):
    uid, headers = _register_and_login(client, email="comp@example.pk", full_name="Tariq Mahmood")

    # 1. TY2026 overdue as of 2026-10-05 + Non-ATL triggers Sec 182A Rs 1,000 surcharge
    client.put(
        "/api/v1/profile/2026",
        headers=headers,
        json={
            "taxpayer_segment": "FREELANCER_IT",
            "is_atl_filer": False,
            "is_pseb_registered": False,
        },
    )
    c26 = client.get("/api/v1/compliance/calendar?tax_year=2026&as_of=2026-10-05", headers=headers)
    assert c26.status_code == 200, c26.text
    ev26 = {e["event_key"]: e for e in c26.json()["events"]}
    assert ev26["RETURN_FILING_DEADLINE"]["severity"] == "CRITICAL"
    assert ev26["RETURN_FILING_DEADLINE"]["due_date"] == "2026-09-30"
    assert ev26["SEC182A_ATL_SURCHARGE_RISK"]["severity"] == "CRITICAL"
    assert ev26["SEC182A_ATL_SURCHARGE_RISK"]["metadata_json"]["surcharge_pkr"] == "1000.00"

    # 2. TY2027 Non-ATL -> Sec 182A Rs 25,000 (FA 2026) + expired PSEB + non-PSEB Sec 154A(2)(c) + Sec 147 Q1-Q4
    client.put(
        "/api/v1/profile/2027",
        headers=headers,
        json={
            "taxpayer_segment": "SOLO_BUSINESS_MIXED",
            "is_atl_filer": False,
            "is_pseb_registered": False,
            "sales_tax_compliant_flag": False,
            "prior_year_non_salary_income": 2500000,
            "prior_year_assessed_tax": 400000,
        },
    )
    # Seed FX export credit without PRC + SBP 9471 TX + >100M Sec 165AB deposit + utility living floor
    tx_fx = Transaction(
        user_id=uid,
        tax_year=2027,
        tx_date=date(2026, 10, 10),
        bank_or_wallet="HBL",
        raw_narration="INWARD REMITTANCE HOME 9471 SOFTWARE WORK",
        amount_pkr=Decimal("105000000.00"),
        direction="CREDIT",
        predicted_category="IT_EXPORT_FX_154A",
        prediction_confidence=Decimal("0.9500"),
        tax_section="154A",
        sbp_purpose_code="9471",
    )
    tx_living = Transaction(
        user_id=uid,
        tax_year=2027,
        tx_date=date(2026, 10, 15),
        bank_or_wallet="HBL",
        raw_narration="IMTIAZ GROCERY & HOUSEHOLD EXPENSES",
        amount_pkr=Decimal("500000.00"),
        direction="DEBIT",
        predicted_category="PERSONAL_LIVING_EXPENSE",
        prediction_confidence=Decimal("0.9200"),
        tax_section="NONE",
    )
    db_session.add_all([tx_fx, tx_living])
    db_session.add(
        WealthItem(
            user_id=uid,
            tax_year=2027,
            iris_code="7089",
            item_type="DECLARED_EXPENSE",
            label="Understated Expenses",
            amount_pkr=Decimal("100000.00"),
            source="DECLARED",
        )
    )
    db_session.commit()

    # Upload a PRC with SBP 9471 + arithmetic discrepancy + duplicate PRC
    prc_9471 = _render_png([
        "HBL PROCEEDS REALIZATION CERTIFICATE",
        "PRC No: PRC-HBL-2026-9901",
        "Realization Date: 2026-10-10",
        "SBP Purpose Code: 9471",
        "Foreign Amount: USD 1000.00",
        "Exchange Rate: 280.00",
        "PKR Equivalent: PKR 350,000.00",
        "WHT Deducted: PKR 0.00",
    ])
    up_prc = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"tax_year": "2027", "doc_type": "AUTO"},
        files={"file": ("trap9471.png", prc_9471, "image/png")},
    )
    assert up_prc.status_code == 201
    prc_id = up_prc.json()["id"]

    # Also upload exact duplicate PRC to confirm DOC_DUPLICATE_ALERT fires cleanly
    up_dup = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"tax_year": "2027", "doc_type": "AUTO"},
        files={"file": ("trap9471_copy.png", prc_9471, "image/png")},
    )
    assert up_dup.status_code == 201
    assert up_dup.json()["ocr_status"] == "DUPLICATE"

    # Sync calendar as of 2026-11-22
    c27 = client.post("/api/v1/compliance/sync?tax_year=2027&as_of=2026-11-22", headers=headers)
    assert c27.status_code == 200, c27.text
    ev27 = {e["event_key"]: e for e in c27.json()["events"]}

    assert ev27["SEC182A_ATL_SURCHARGE_RISK"]["metadata_json"]["surcharge_pkr"] == "25000.00"
    assert ev27["PSEB_UNREGISTERED_SAVINGS_ALERT"]["severity"] == "HIGH"
    assert ev27["UNMATCHED_FX_PRC_ALERT"]["severity"] == "CRITICAL"
    assert ev27["SBP_9471_PURPOSE_CODE_TRAP"]["severity"] == "CRITICAL"
    assert ev27["SEC154A_SALES_TAX_COMPLIANCE_ALERT"]["severity"] == "CRITICAL"
    assert ev27["DOC_ARITHMETIC_REVIEW_ALERT"]["severity"] == "HIGH"
    assert ev27["DOC_DUPLICATE_ALERT"]["severity"] == "MEDIUM"
    assert ev27["SEC116_WEALTH_ANTI_PLUG_ALERT"]["severity"] == "HIGH"
    assert ev27["SEC165AB_BANK_REPORTING_ALERT"]["severity"] == "HIGH"
    for qk in ("SEC147_Q1", "SEC147_Q2", "SEC147_Q3", "SEC147_Q4"):
        assert qk in ev27
    assert ev27["SEC147_Q1"]["severity"] == "CRITICAL"  # 2026-09-15 passed as of 2026-11-22

    # 3. Mark one event COMPLETED -> second sync preserves ID and COMPLETED status!
    q1_id = ev27["SEC147_Q1"]["id"]
    pat = client.patch(f"/api/v1/compliance/events/{q1_id}", headers=headers, json={"status": "COMPLETED"})
    assert pat.status_code == 200
    assert pat.json()["status"] == "COMPLETED"

    # Link FX transaction to PRC -> next sync auto-resolves UNMATCHED_FX_PRC_ALERT & keeps Q1 COMPLETED
    client.patch(
        f"/api/v1/transactions/{tx_fx.id}",
        headers=headers,
        json={"linked_prc_doc_id": prc_id},
    )
    c27_again = client.get("/api/v1/compliance/calendar?tax_year=2027&as_of=2026-11-22", headers=headers)
    assert c27_again.status_code == 200
    ev27_2 = {e["event_key"]: e for e in c27_again.json()["events"]}
    assert ev27_2["SEC147_Q1"]["id"] == q1_id
    assert ev27_2["SEC147_Q1"]["status"] == "COMPLETED"
    assert ev27_2["UNMATCHED_FX_PRC_ALERT"]["status"] == "RESOLVED"

    # /alerts returns ONLY OPEN CRITICAL/HIGH/MEDIUM events
    alerts = client.get("/api/v1/compliance/alerts?tax_year=2027&as_of=2026-11-22", headers=headers)
    assert alerts.status_code == 200
    alert_keys = {a["event_key"] for a in alerts.json()}
    assert "SEC147_Q1" not in alert_keys
    assert "SBP_9471_PURPOSE_CODE_TRAP" in alert_keys

    # 4. PSEB renewal boundary transitions (expired / 10d / 120d)
    client.put(
        "/api/v1/profile/2027",
        headers=headers,
        json={
            "taxpayer_segment": "FREELANCER_IT",
            "is_atl_filer": True,
            "is_pseb_registered": True,
            "pseb_expiry_date": "2026-12-01",
            "sales_tax_compliant_flag": True,
        },
    )
    r_exp = client.get("/api/v1/compliance/calendar?tax_year=2027&as_of=2026-12-05", headers=headers)
    assert {e["event_key"]: e for e in r_exp.json()["events"]}["PSEB_RENEWAL_ALERT"]["severity"] == "CRITICAL"
    r_10d = client.get("/api/v1/compliance/calendar?tax_year=2027&as_of=2026-11-21", headers=headers)
    assert {e["event_key"]: e for e in r_10d.json()["events"]}["PSEB_RENEWAL_ALERT"]["severity"] == "HIGH"
    r_120d = client.get("/api/v1/compliance/calendar?tax_year=2027&as_of=2026-08-01", headers=headers)
    assert {e["event_key"]: e for e in r_120d.json()["events"]}["PSEB_RENEWAL_ALERT"]["severity"] == "INFO"


def test_export_bundle_pdfs_csvs_and_sha256_verification(client):
    _, headers = _register_and_login(client, email="exp@example.pk", full_name="Sanaullah Khan")

    csv_bytes = (
        "Meezan Bank Limited - Statement\n"
        "Date,Narration,Debit,Credit,Balance\n"
        "2026-10-01,OPENING BALANCE,,500000.00,500000.00\n"
        "2026-10-10,INWARD FX PAYONEER IT EXPORT SBP-9186,,1000000.00,1500000.00\n"
        "2026-10-20,LESCO ELECTRICITY ADV TAX 235,20000.00,,1480000.00\n"
        "2026-10-25,AL FATAH GROCERY LAHORE,35000.00,,1445000.00\n"
    ).encode("utf-8")
    up = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"tax_year": "2027", "doc_type": "AUTO"},
        files={"file": ("meezan_exp.csv", csv_bytes, "text/csv")},
    )
    assert up.status_code == 201

    calc_payload = {
        "tax_year": 2027,
        "is_atl_filer": True,
        "is_pseb_registered": True,
        "exports_it_fx_pkr": 1000000,
    }
    client.post("/api/v1/tax/calculate", headers=headers, json=calc_payload)
    wealth_payload = {
        "tax_year": 2027,
        "opening_assets_pkr": 500000,
        "closing_assets_pkr": 1442500,
        "closing_investments_bank_7006_pkr": 1442500,
        "inflow_ftr_income_7033_pkr": 1000000,
        "declared_personal_expenses_7089_pkr": 55000,
        "tax_paid_outflow_pkr": 2500,
    }
    client.post("/api/v1/wealth/reconcile", headers=headers, json=wealth_payload)

    gen = client.post(
        "/api/v1/exports/generate",
        headers=headers,
        json={"tax_year": 2027, "tax_input": calc_payload, "wealth_input": wealth_payload},
    )
    assert gen.status_code == 201, gen.text
    bundle = gen.json()
    assert bundle["tax_year"] == 2027
    assert bundle["entry_count"] == 6  # 5 reports/CSVs + 1 uploaded CSV in evidence/
    assert bundle["wealth_status"] == "RECONCILED"
    assert bundle["total_tax_chargeable_pkr"] == "2500.00"

    listed = client.get("/api/v1/exports?tax_year=2027", headers=headers)
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == bundle["id"]

    ver = client.get(f"/api/v1/exports/{bundle['id']}/verify", headers=headers)
    assert ver.status_code == 200
    vj = ver.json()
    assert vj["valid"] is True
    assert vj["manifest_sha256_valid"] is True
    assert len(vj["verified_files"]) == 6

    dl = client.get(f"/api/v1/exports/{bundle['id']}/download", headers=headers)
    assert dl.status_code == 200
    assert dl.headers["content-type"] == "application/zip"

    # Parse actual PDFs with PyMuPDF and check contents inside ZIP
    with zipfile.ZipFile(io.BytesIO(dl.content), "r") as zf:
        names = set(zf.namelist())
        assert "00_evidence_manifest.json" in names
        assert "01_iris_return_summary.pdf" in names
        assert "03_wealth_reconciliation_116.pdf" in names
        assert "04_wealth_reconciliation_116.csv" in names
        assert "05_transactions_ledger.csv" in names

        pdf1 = pymupdf.open(stream=zf.read("01_iris_return_summary.pdf"), filetype="pdf")
        txt1 = "\n".join(p.get_text() for p in pdf1)
        pdf1.close()
        assert "Sanaullah Khan" in txt1
        assert "9200" in txt1
        assert "64060290" in txt1

        pdf2 = pymupdf.open(stream=zf.read("03_wealth_reconciliation_116.pdf"), filetype="pdf")
        txt2 = "\n".join(p.get_text() for p in pdf2)
        pdf2.close()
        assert "Section 116" in txt2
        assert "RECONCILED" in txt2

        manifest = json.loads(zf.read("00_evidence_manifest.json").decode("utf-8"))
        assert manifest["manifest_sha256"] == bundle["manifest_sha256"]
        assert manifest["audit_chain_valid"] is True


def test_adversarial_m4_zip_tamper_traversal_injection_and_vault_integrity(client, db_session):
    _, headers_a = _register_and_login(
        client,
        email="adv_m4_a@example.pk",
        # XML tag injection attempt in taxpayer name + formula injection check
        full_name='<para><font color="red">Zainab</font></para>',
    )
    _, headers_b = _register_and_login(client, email="adv_m4_b@example.pk", full_name="Other User")

    # Auth required (401)
    assert client.get("/api/v1/compliance/calendar").status_code == 401
    assert client.post("/api/v1/compliance/sync").status_code == 401
    assert client.get("/api/v1/compliance/alerts").status_code == 401
    assert client.post("/api/v1/exports/generate").status_code == 401
    assert client.get("/api/v1/exports").status_code == 401

    # Add CSV-formula-injection narration transaction
    tx_res = client.post(
        "/api/v1/transactions",
        headers=headers_a,
        json={
            "tax_year": 2027,
            "tx_date": "2026-10-15",
            "bank_or_wallet": "+HBL",
            "raw_narration": '=HYPERLINK("http://evil.invalid","Click") <font>tag</font>',
            "amount_pkr": 50000,
            "direction": "CREDIT",
            "user_confirmed_category": "LOCAL_SERVICE_153",
        },
    )
    assert tx_res.status_code == 201

    gen = client.post("/api/v1/exports/generate", headers=headers_a, json={"tax_year": 2027})
    assert gen.status_code == 201, gen.text
    bundle_id = gen.json()["id"]

    # Cross-tenant isolation (404)
    assert client.get(f"/api/v1/exports/{bundle_id}/download", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/exports/{bundle_id}/verify", headers=headers_b).status_code == 404

    cal_a = client.get("/api/v1/compliance/calendar?tax_year=2027", headers=headers_a).json()
    ev_a_id = cal_a["events"][0]["id"]
    assert client.patch(
        f"/api/v1/compliance/events/{ev_a_id}",
        headers=headers_b,
        json={"status": "DISMISSED"},
    ).status_code == 404

    # Safe export path traversal blocked
    with pytest.raises(ValueError, match="traversal"):
        _resolve_safe_export_target("../escape.zip")

    orig_zip = client.get(f"/api/v1/exports/{bundle_id}/download", headers=headers_a).content
    assert verify_export_zip_bytes(orig_zip).valid is True

    # CSV formula injection neutralized & PDF XML escaped properly
    with zipfile.ZipFile(io.BytesIO(orig_zip), "r") as zf:
        tx_csv_text = zf.read("05_transactions_ledger.csv").decode("utf-8")
        rows = list(csv.reader(io.StringIO(tx_csv_text)))
        assert rows[1][2] == "'+HBL"
        assert rows[1][10].startswith("'=HYPERLINK(")

        pdf1 = pymupdf.open(stream=zf.read("01_iris_return_summary.pdf"), filetype="pdf")
        pdf_txt = "\n".join(p.get_text() for p in pdf1)
        pdf1.close()
        assert "<para>" in pdf_txt  # Rendered safely as literal escaped text, no SAX parse crash

    # 1. Tamper 1 byte inside ZIP PDF -> verify_export_zip_bytes catches mismatch
    tampered_buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(orig_zip), "r") as src, zipfile.ZipFile(tampered_buf, "w") as dst:
        for item in src.infolist():
            content = src.read(item.filename)
            if item.filename == "01_iris_return_summary.pdf":
                content = content[:-1] + bytes([content[-1] ^ 0xFF])
            dst.writestr(item.filename, content)
    tamper_res = verify_export_zip_bytes(tampered_buf.getvalue())
    assert tamper_res.valid is False
    assert "01_iris_return_summary.pdf" in tamper_res.mismatched_files

    # 2. Rogue extra file -> unexpected_files detected
    rogue_buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(orig_zip), "r") as src, zipfile.ZipFile(rogue_buf, "w") as dst:
        for item in src.infolist():
            dst.writestr(item.filename, src.read(item.filename))
        dst.writestr("rogue_payload.txt", b"unlisted")
    rogue_res = verify_export_zip_bytes(rogue_buf.getvalue())
    assert rogue_res.valid is False
    assert "rogue_payload.txt" in rogue_res.unexpected_files

    # 3. Tamper 00_evidence_manifest.json directly AND check expected DB manifest forgery check
    bad_man_buf = io.BytesIO()
    orig_manifest_sha = gen.json()["manifest_sha256"]
    with zipfile.ZipFile(io.BytesIO(orig_zip), "r") as src, zipfile.ZipFile(bad_man_buf, "w") as dst:
        for item in src.infolist():
            content = src.read(item.filename)
            if item.filename == "00_evidence_manifest.json":
                m_obj = json.loads(content.decode("utf-8"))
                m_obj["manifest_sha256"] = "f" * 64
                content = json.dumps(m_obj).encode("utf-8")
            dst.writestr(item.filename, content)
    bad_man_res = verify_export_zip_bytes(bad_man_buf.getvalue(), expected_manifest_sha256=orig_manifest_sha)
    assert bad_man_res.valid is False
    assert bad_man_res.manifest_sha256_valid is False

    # 4. ZIP Slip path traversal member inside archive rejected immediately
    slip_buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(orig_zip), "r") as src, zipfile.ZipFile(slip_buf, "w") as dst:
        for item in src.infolist():
            dst.writestr(item.filename, src.read(item.filename))
        dst.writestr("../../evil.txt", b"pwn")
    slip_res = verify_export_zip_bytes(slip_buf.getvalue())
    assert slip_res.valid is False
    assert "../../evil.txt" in slip_res.unsafe_paths

    # 4. Vault blob hash tampering blocks export loudly with 400
    up = client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={"file": ("check.csv", b"Date,Narration,Debit,Credit\n2026-10-01,FEE,100,\n", "text/csv")},
    )
    assert up.status_code == 201
    doc_row = db_session.get(Document, up.json()["id"])
    doc_row.sha256_hash = "0" * 64
    db_session.commit()

    fail_gen = client.post("/api/v1/exports/generate", headers=headers_a, json={"tax_year": 2027})
    assert fail_gen.status_code == 400
    assert "Vault integrity mismatch" in fail_gen.json()["detail"]

    # Audit log chain intact
    audit = client.get("/api/v1/security/audit-log/verify", headers=headers_a)
    assert audit.status_code == 200
    assert audit.json()["valid"] is True


def test_seed_demo_three_personas_end_to_end_reconciled_and_exportable(client, db_session):
    res1 = seed_demo_data(db_session, write_sample_docs=False)
    assert len(res1["created_users"]) == 3
    assert res1["skipped_users"] == []

    # Second run is 100% idempotent
    res2 = seed_demo_data(db_session, write_sample_docs=False)
    assert res2["created_users"] == []
    assert len(res2["skipped_users"]) == 3

    for persona in DEMO_PERSONAS:
        login = client.post(
            "/api/v1/auth/login",
            json={"email": persona["email"], "password": persona["password"]},
        )
        assert login.status_code == 200, login.text
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        prof = client.get("/api/v1/profile/2027", headers=headers)
        assert prof.status_code == 200
        assert prof.json()["taxpayer_segment"] == persona["segment"]

        cal = client.get("/api/v1/compliance/calendar?tax_year=2027&as_of=2026-11-22", headers=headers)
        assert cal.status_code == 200
        keys = {e["event_key"]: e for e in cal.json()["events"]}
        assert "RETURN_FILING_DEADLINE" in keys
        assert "SEC116_WEALTH_ANTI_PLUG_ALERT" not in keys

        if persona["key"] == "freelancer_it":
            assert "UNMATCHED_FX_PRC_ALERT" not in keys
            assert "SBP_9471_PURPOSE_CODE_TRAP" not in keys
            assert "PSEB_RENEWAL_ALERT" in keys
        elif persona["key"] == "mixed_creator":
            assert "PSEB_UNREGISTERED_SAVINGS_ALERT" in keys
            assert "UNMATCHED_FX_PRC_ALERT" in keys
            assert "SEC147_Q1" in keys
            assert keys["SEC147_Q1"]["metadata_json"]["covered_by_recorded_payments"] is True
            assert keys["SEC147_Q1"]["status"] == "RESOLVED"
            assert "Covered" in keys["SEC147_Q1"]["title"]
            uid_bilal = login.json()["user"]["id"]
            bilal_risk = db_session.query(RiskAssessment).filter_by(user_id=uid_bilal, tax_year=2027).one()
            assert float(bilal_risk.overall_score) >= 35.0
            flag_codes = {a.get("flag_code") for a in bilal_risk.attributions_json if "flag_code" in a}
            assert "SEC154A_MISSING_OR_UNMATCHED_PRC" in flag_codes
            assert "MISSING_WHT_EVIDENCE_CERTIFICATE" in flag_codes

        # One-click zero-arg export generation reconstructs from DB & produces verified ZIP
        exp = client.post("/api/v1/exports/generate", headers=headers, json={"tax_year": 2027})
        assert exp.status_code == 201, exp.text
        exp_j = exp.json()
        assert exp_j["wealth_status"] == "RECONCILED"
        assert exp_j["entry_count"] >= 7  # 5 reports + at least 2 seeded vault docs

        ver = client.get(f"/api/v1/exports/{exp_j['id']}/verify", headers=headers)
        assert ver.status_code == 200
        assert ver.json()["valid"] is True

        dl = client.get(f"/api/v1/exports/{exp_j['id']}/download", headers=headers)
        assert dl.status_code == 200
        with zipfile.ZipFile(io.BytesIO(dl.content), "r") as zf:
            w_pdf = pymupdf.open(stream=zf.read("03_wealth_reconciliation_116.pdf"), filetype="pdf")
            w_txt = "\n".join(p.get_text() for p in w_pdf)
            w_pdf.close()
            assert "RECONCILED" in w_txt
            assert "PKR 0.00" in w_txt

    audit = client.get("/api/v1/security/audit-log/verify", headers=headers)
    assert audit.status_code == 200
    assert audit.json()["valid"] is True


def test_m5_summary_read_endpoints_for_seeded_personas_and_auth_guard(client, db_session):
    assert client.get("/api/v1/tax/summary").status_code == 401
    assert client.get("/api/v1/wealth/summary").status_code == 401
    assert client.get("/api/v1/analytics/risk-score/latest").status_code == 401

    seed_demo_data(db_session, write_sample_docs=False)
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "bilal.mixed@taxpilot.pk", "password": "DemoPass123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    t_sum = client.get("/api/v1/tax/summary?tax_year=2027", headers=headers)
    assert t_sum.status_code == 200, t_sum.text
    tj = t_sum.json()
    assert tj["has_saved_computation"] is True
    assert tj["tax_result"]["total_tax_chargeable_pkr"] == "1319500.00"
    assert len(tj["iris_mapping"]["income_and_computation_lines"]) > 0

    w_sum = client.get("/api/v1/wealth/summary?tax_year=2027", headers=headers)
    assert w_sum.status_code == 200, w_sum.text
    wj = w_sum.json()
    assert wj["wealth_result"]["reconciliation_status"] == "RECONCILED"
    assert wj["wealth_result"]["unreconciled_amount_pkr"] == "0.00"
    assert len(wj["items"]) >= 4

    r_sum = client.get("/api/v1/analytics/risk-score/latest?tax_year=2027", headers=headers)
    assert r_sum.status_code == 200, r_sum.text
    rj = r_sum.json()
    assert rj["risk_band"] in {"MEDIUM", "HIGH"}
    assert any(f["flag_code"] == "SEC154A_MISSING_OR_UNMATCHED_PRC" for f in rj["statutory_red_flags"])


def test_post_snapshot_document_upload_updates_live_tax_summary(client, db_session):
    """Uploading a receipt after a saved TaxComputation immediately updates GET /tax/summary and deleting reverts it."""
    seed_demo_data(db_session, write_sample_docs=False)
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "bilal.mixed@taxpilot.pk", "password": "DemoPass123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    before = client.get("/api/v1/tax/summary?tax_year=2027", headers=headers)
    assert before.status_code == 200
    b_json = before.json()
    base_telecom_wht = Decimal(b_json["tax_input"]["wht_236_telecom_paid_pkr"])
    base_payable = Decimal(b_json["tax_result"]["admitted_tax_payable_pkr"])

    # Generate a fresh NAYATEL telecom receipt PNG with Rs 1,500 WHT u/s 236 (unique SHA-256)
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1200, 620), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 28)
    except Exception:
        font = ImageFont.load_default(size=24)
    lines = [
        "NAYATEL FIBER OPTIC - TAX INVOICE",
        "Customer Name: Bilal Qureshi",
        "Account ID: 1098443221",
        "Billing Period: 2026-11-21",
        "Service Charges: PKR 10,000.00",
        "Adv. Tax u/s 236: PKR 1,500.00",
        "Total Payable: PKR 11,500.00",
    ]
    for i, ln in enumerate(lines):
        draw.text((40, 40 + i * 56), ln, fill=(15, 15, 15), font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)

    up = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"tax_year": "2027", "doc_type": "TELECOM_BILL", "bank_or_wallet": "PTCL"},
        files={"file": ("android_cam_ptcl_nov2026.png", buf.read(), "image/png")},
    )
    assert up.status_code == 201, up.text
    up_doc = up.json()
    assert up_doc["transactions_created"] == 1

    after = client.get("/api/v1/tax/summary?tax_year=2027", headers=headers)
    assert after.status_code == 200
    a_json = after.json()
    assert Decimal(a_json["tax_input"]["wht_236_telecom_paid_pkr"]) == base_telecom_wht + Decimal("1500.00")
    assert Decimal(a_json["tax_result"]["admitted_tax_payable_pkr"]) == base_payable - Decimal("1500.00")

    # Deleting the uploaded document reverts the live summary back to baseline
    dl = client.delete(f"/api/v1/documents/{up_doc['id']}", headers=headers)
    assert dl.status_code == 200
    reverted = client.get("/api/v1/tax/summary?tax_year=2027", headers=headers).json()
    assert Decimal(reverted["tax_input"]["wht_236_telecom_paid_pkr"]) == base_telecom_wht
    assert Decimal(reverted["tax_result"]["admitted_tax_payable_pkr"]) == base_payable


def test_persist_tax_calculate_syncs_tax_profile_flags(client, db_session):
    """Persisting /tax/calculate updates TaxProfile regime flags (e.g. PSEB) so profile, sidebar, and forecaster stay in sync."""
    seed_demo_data(db_session, write_sample_docs=False)
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "hamza.freelancer@taxpilot.pk", "password": "DemoPass123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    before_prof = client.get("/api/v1/profile/2027", headers=headers)
    assert before_prof.status_code == 200
    assert before_prof.json()["is_pseb_registered"] is True

    summary_in = client.get("/api/v1/tax/summary?tax_year=2027", headers=headers).json()["tax_input"]
    summary_in["is_pseb_registered"] = False
    calc = client.post("/api/v1/tax/calculate?persist=true", headers=headers, json=summary_in)
    assert calc.status_code == 200, calc.text

    after_prof = client.get("/api/v1/profile/2027", headers=headers)
    assert after_prof.status_code == 200
    assert after_prof.json()["is_pseb_registered"] is False
