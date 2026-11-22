from __future__ import annotations

import io
import sqlite3

import pymupdf
import pytest
from cryptography.exceptions import InvalidTag
from PIL import Image, ImageDraw, ImageFont

from app.core.config import get_settings
from app.doc_ai.vault import load_encrypted_blob


def _reg_user(client, email: str, full_name: str):
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "full_name": full_name,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["user"]["id"], {"Authorization": f"Bearer {data['access_token']}"}


def _render_text_png(lines: list[str], *, width: int = 1200, height: int = 750) -> bytes:
    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 28)
    except Exception:
        font = ImageFont.load_default(size=24)
    y = 35
    for line in lines:
        draw.text((40, y), line, fill=(15, 15, 15), font=font)
        y += 52
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_native_pdf(lines: list[str]) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    y = 60
    for ln in lines:
        page.insert_text((50, y), ln, fontsize=12)
        y += 22
    out = doc.tobytes()
    doc.close()
    return out


def _make_scanned_pdf_from_png(png_bytes: bytes) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=800, height=600)
    page.insert_image(page.rect, stream=png_bytes)
    out = doc.tobytes()
    doc.close()
    return out


def test_bank_csv_upload_vault_encryption_classification_and_summary(client):
    uid, headers = _reg_user(client, "csv@example.pk", "Hamza Tariq")

    csv_text = (
        "Meezan Bank Limited - Account Statement\n"
        "Account Title: HAMZA TARIQ\n"
        "Date,Narration,Debit,Credit,Balance\n"
        "2026-10-01,OPENING DEPOSIT SYSTEM INIT,,100000.00,100000.00\n"
        "2026-10-05,INWARD FX REMITTANCE PAYONEER PRC SBP-9186 USD 2000,,556000.00,656000.00\n"
        "2026-10-12,1LINK UTILITY BILL LESCO ELECTRICITY ADV TAX 235,18500.00,,637500.00\n"
        "2026-10-18,POS PURCHASE IMTIAZ SUPER MARKET LHR,12000.00,,625500.00\n"
    ).encode("utf-8")

    up = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"tax_year": "2027", "doc_type": "AUTO"},
        files={"file": ("meezan_oct.csv", csv_text, "text/csv")},
    )
    assert up.status_code == 201, up.text
    doc = up.json()
    assert doc["doc_type"] == "BANK_CSV"
    assert doc["arithmetic_valid"] is True
    assert doc["ocr_status"] == "VERIFIED"
    assert doc["transactions_created"] == 4
    assert doc["extracted_json"]["detected_bank"] == "Meezan Bank"

    # Vault file on disk MUST be encrypted (zero plaintext leakage)
    vault_file = get_settings().vault_path / uid / f"{doc['id']}.enc"
    assert vault_file.exists()
    enc_bytes = vault_file.read_bytes()
    assert b"INWARD FX REMITTANCE" not in enc_bytes
    assert b"IMTIAZ SUPER MARKET" not in enc_bytes

    # Encrypted download round-trip recovers exact CSV bytes
    dl = client.get(f"/api/v1/documents/{doc['id']}/download", headers=headers)
    assert dl.status_code == 200
    assert dl.content == csv_text

    # Ledger & summary populated accurately
    txs = client.get("/api/v1/transactions?tax_year=2027", headers=headers)
    assert txs.status_code == 200
    assert len(txs.json()) == 4
    cats = {t["predicted_category"] for t in txs.json()}
    assert "IT_EXPORT_FX_154A" in cats
    assert "UTILITY_BILL_235" in cats

    summary = client.get("/api/v1/transactions/summary?tax_year=2027", headers=headers)
    assert summary.status_code == 200
    s_json = summary.json()
    assert s_json["total_transactions"] == 4
    assert s_json["unmatched_fx_export_count"] >= 1
    assert float(s_json["bank_inferred_personal_expense_floor_pkr"]) >= 30500.0

    # Bad running-balance CSV flagged automatically
    bad_csv = (
        "Date,Description,Debit,Credit,Balance\n"
        "2026-11-01,OPENING BALANCE,,50000.00,50000.00\n"
        "2026-11-05,ATM CASH WITHDRAWAL HBL LHR,10000.00,,99999.00\n"
    ).encode("utf-8")
    up_bad = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"tax_year": "2027", "doc_type": "BANK_CSV"},
        files={"file": ("bad_bal.csv", bad_csv, "text/csv")},
    )
    assert up_bad.status_code == 201
    assert up_bad.json()["arithmetic_valid"] is False
    assert up_bad.json()["ocr_status"] == "NEEDS_REVIEW"
    assert len(up_bad.json()["arithmetic_issues"]) == 1


def test_real_ocr_prc_salary_arithmetic_and_sbp_9471_trap(client):
    _, headers = _reg_user(client, "ocr@example.pk", "Ayesha Noor")

    # 1. Clean PRC PNG via real RapidOCR
    prc_png = _render_text_png([
        "MEEZAN BANK LIMITED - PROCEEDS REALIZATION CERTIFICATE",
        "PRC No: PRC-MEZN-2026-8812",
        "Realization Date: 2026-11-12",
        "SBP Purpose Code: 9186",
        "Foreign Amount: USD 2000.00",
        "Exchange Rate: 279.00",
        "PKR Equivalent: PKR 558,000.00",
        "Sec 154A Tax Rate: 0.25%",
        "WHT Deducted: PKR 1,395.00",
    ])
    res_prc = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"tax_year": "2027", "doc_type": "AUTO"},
        files={"file": ("prc_valid.png", prc_png, "image/png")},
    )
    assert res_prc.status_code == 201, res_prc.text
    p_doc = res_prc.json()
    assert p_doc["doc_type"] == "PRC"
    assert p_doc["extracted_json"]["ocr_method"] == "IMAGE_OCR"
    assert p_doc["arithmetic_valid"] is True
    assert p_doc["extracted_json"]["fields"]["sbp_purpose_code"]["value"] == "9186"
    assert p_doc["transactions_created"] == 1

    # 2. Mismatched FX PRC PNG catches arithmetic discrepancy
    bad_prc_png = _render_text_png([
        "HBL PROCEEDS REALIZATION CERTIFICATE",
        "PRC No: PRC-HBL-2026-7721",
        "Realization Date: 2026-11-14",
        "SBP Purpose Code: 9471",
        "Foreign Amount: USD 2000.00",
        "Exchange Rate: 280.00",
        "PKR Equivalent: PKR 690,000.00",
        "WHT Deducted: PKR 0.00",
    ])
    res_bad_prc = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"tax_year": "2027", "doc_type": "AUTO"},
        files={"file": ("prc_trap.png", bad_prc_png, "image/png")},
    )
    assert res_bad_prc.status_code == 201
    bp = res_bad_prc.json()
    assert bp["doc_type"] == "PRC"
    assert bp["arithmetic_valid"] is False
    assert bp["ocr_status"] == "NEEDS_REVIEW"
    assert any("FX conversion mismatch" in iss for iss in bp["arithmetic_issues"])
    assert any("SBP_9471_HOME_REMITTANCE_TRAP" in w for w in bp["extracted_json"]["statutory_warnings"])

    # 3. Scanned Salary Slip PDF (image-only PDF triggers PDF_OCR fallback cleanly)
    sal_png = _render_text_png([
        "SYSTEMS LIMITED - SALARY SLIP",
        "Employer: SYSTEMS LIMITED",
        "Pay Period: 2026-11-28",
        "Gross Salary: PKR 300,000.00",
        "Income Tax Sec 149: PKR 30,000.00",
        "Other Deductions: PKR 5,000.00",
        "Net Salary: PKR 265,000.00",
    ])
    scanned_sal_pdf = _make_scanned_pdf_from_png(sal_png)
    res_sal = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"tax_year": "2027", "doc_type": "AUTO"},
        files={"file": ("salary_nov_scanned.pdf", scanned_sal_pdf, "application/pdf")},
    )
    assert res_sal.status_code == 201
    s_doc = res_sal.json()
    assert s_doc["doc_type"] == "SALARY_SLIP"
    assert s_doc["extracted_json"]["ocr_method"] == "PDF_OCR"
    assert s_doc["arithmetic_valid"] is True

    # 4. Native PDF Salary Slip with wrong net salary catches mismatch
    bad_sal_pdf = _make_native_pdf([
        "ARBISOFT PVT LTD PAYSLIP",
        "Salary Slip for November 2026",
        "Employer: ARBISOFT PVT LTD",
        "Pay Period: 2026-11-30",
        "Gross Salary: PKR 300,000.00",
        "Income Tax Sec 149: PKR 30,000.00",
        "Other Deductions: PKR 5,000.00",
        "Net Salary: PKR 210,000.00",
    ])
    res_bad_sal = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"tax_year": "2027", "doc_type": "AUTO"},
        files={"file": ("bad_salary.pdf", bad_sal_pdf, "application/pdf")},
    )
    assert res_bad_sal.status_code == 201
    assert res_bad_sal.json()["extracted_json"]["ocr_method"] == "PDF_NATIVE"
    assert res_bad_sal.json()["arithmetic_valid"] is False
    assert any("Salary arithmetic mismatch" in x for x in res_bad_sal.json()["arithmetic_issues"])


def test_duplicate_detection_exact_sha256_and_fuzzy_content(client):
    _, headers = _reg_user(client, "dups@example.pk", "Omar Siddiqui")

    prc_png_1 = _render_text_png([
        "MEEZAN BANK E-PRC CERTIFICATE",
        "PRC No: PRC-998877",
        "Realization Date: 2026-11-10",
        "SBP Purpose Code: 9186",
        "Foreign Amount: USD 1500.00",
        "Exchange Rate: 280.00",
        "PKR Equivalent: PKR 420,000.00",
    ])
    r1 = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("prc_1.png", prc_png_1, "image/png")},
    )
    assert r1.status_code == 201
    d1 = r1.json()
    assert d1["transactions_created"] == 1

    # Exact SHA-256 duplicate
    r2 = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("prc_1_copy.png", prc_png_1, "image/png")},
    )
    assert r2.status_code == 201
    d2 = r2.json()
    assert d2["is_duplicate_of"] == d1["id"]
    assert d2["ocr_status"] == "DUPLICATE"
    assert d2["duplicate_info"]["match_type"] == "EXACT_SHA256"
    assert d2["transactions_created"] == 0

    # Re-encoded PNG (different bytes & different image size, same PRC content) -> FUZZY_CONTENT duplicate
    prc_png_2 = _render_text_png(
        [
            "MEEZAN BANK E-PRC CERTIFICATE",
            "PRC No: PRC-998877",
            "Realization Date: 2026-11-10",
            "SBP Purpose Code: 9186",
            "Foreign Amount: USD 1500.00",
            "Exchange Rate: 280.00",
            "PKR Equivalent: PKR 420,000.00",
        ],
        width=1240,
        height=780,
    )
    assert prc_png_1 != prc_png_2
    r3 = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("prc_rephoto.png", prc_png_2, "image/png")},
    )
    assert r3.status_code == 201
    d3 = r3.json()
    assert d3["is_duplicate_of"] == d1["id"]
    assert d3["duplicate_info"]["match_type"] == "FUZZY_CONTENT"
    assert d3["transactions_created"] == 0


def test_adversarial_m3_doc_ai_vault_security_and_isolation(client, monkeypatch):
    # Unauthenticated requests rejected with 401
    assert client.get("/api/v1/documents").status_code == 401
    assert client.get("/api/v1/transactions").status_code == 401
    assert client.get("/api/v1/transactions/summary").status_code == 401

    uid_a, headers_a = _reg_user(client, "tenant_a@example.pk", "Tenant A")
    uid_b, headers_b = _reg_user(client, "tenant_b@example.pk", "Tenant B")

    # Corrupt image & corrupt PDF -> 400
    bad_img = client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={"file": ("corrupt.png", b"not-a-real-png", "image/png")},
    )
    assert bad_img.status_code == 400

    bad_pdf = client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={"file": ("bad.pdf", b"%PDF-1.4\n%%CORRUPT_BODY", "application/pdf")},
    )
    assert bad_pdf.status_code == 400

    # Unsupported tax year -> 400
    bad_ty = client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        data={"tax_year": "2035"},
        files={"file": ("x.csv", b"Date,Narration,Amount\n2026-10-01,Test,100", "text/csv")},
    )
    assert bad_ty.status_code == 400

    # Oversized upload -> 413
    monkeypatch.setenv("MAX_UPLOAD_SIZE_MB", "1")
    get_settings.cache_clear()
    try:
        too_big = b"Date,Narration,Amount\n" + (b"2026-10-01,A,10\n" * 80000)
        res_big = client.post(
            "/api/v1/documents/upload",
            headers=headers_a,
            files={"file": ("big.csv", too_big, "text/csv")},
        )
        assert res_big.status_code == 413
    finally:
        monkeypatch.delenv("MAX_UPLOAD_SIZE_MB", raising=False)
        get_settings.cache_clear()

    # Path-traversal filename sanitized safely inside vault
    csv_ok = b"Date,Narration,Credit\n2026-11-01,INWARD FX PAYONEER 9186,150000\n"
    up_trav = client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={"file": ("../../evil_dir/passwd.csv", csv_ok, "text/csv")},
    )
    assert up_trav.status_code == 201
    doc_a = up_trav.json()
    assert ".." not in doc_a["original_filename"]
    assert doc_a["original_filename"] == "passwd.csv"

    # Vault AAD binding prevents cross-user blob decryption
    with pytest.raises(InvalidTag):
        load_encrypted_blob(uid_b, doc_a["id"], f"{uid_a}/{doc_a['id']}.enc")

    # Tenant B blocked from reading, downloading, or deleting Tenant A's document (404)
    assert client.get(f"/api/v1/documents/{doc_a['id']}", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/documents/{doc_a['id']}/download", headers=headers_b).status_code == 404
    assert client.delete(f"/api/v1/documents/{doc_a['id']}", headers=headers_b).status_code == 404

    # Tenant B cannot link Tenant A's document to Tenant B's transaction
    tx_b = client.post(
        "/api/v1/transactions",
        headers=headers_b,
        json={
            "tax_year": 2027,
            "tx_date": "2026-11-02",
            "bank_or_wallet": "HBL",
            "raw_narration": "WIRE CR USD 500",
            "amount_pkr": "140000",
            "direction": "CREDIT",
        },
    ).json()
    patch_x = client.patch(
        f"/api/v1/transactions/{tx_b['id']}",
        headers=headers_b,
        json={"linked_prc_doc_id": doc_a["id"], "user_confirmed_category": "IT_EXPORT_FX_154A"},
    )
    assert patch_x.status_code == 404

    # Owner A override & delete succeed cleanly
    txs_a = client.get("/api/v1/transactions", headers=headers_a).json()
    patch_ok = client.patch(
        f"/api/v1/transactions/{txs_a[0]['id']}",
        headers=headers_a,
        json={"user_confirmed_category": "IT_EXPORT_FX_154A", "wht_amount_pkr": "375.00"},
    )
    assert patch_ok.status_code == 200
    assert patch_ok.json()["effective_category"] == "IT_EXPORT_FX_154A"

    del_a = client.delete(f"/api/v1/documents/{doc_a['id']}", headers=headers_a)
    assert del_a.status_code == 200
    assert not (get_settings().vault_path / uid_a / f"{doc_a['id']}.enc").exists()


def test_utility_and_telecom_bill_ocr_and_password_pdf_rejection(client):
    _, headers = _reg_user(client, "bills@example.pk", "Bilal Qureshi")

    # 1. LESCO Utility Bill PNG via RapidOCR (Sec 235)
    lesco_png = _render_text_png([
        "LAHORE ELECTRIC SUPPLY COMPANY (LESCO)",
        "Reference No: 14-11223-0889900",
        "Billing Month: Nov-2026",
        "Due Date: 2026-11-25",
        "Cost of Electricity: PKR 28,000.00",
        "Adv. Tax u/s 235: PKR 2,100.00",
        "Total Payable: PKR 34,500.00",
    ])
    u_res = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("lesco_nov.png", lesco_png, "image/png")},
    )
    assert u_res.status_code == 201, u_res.text
    ud = u_res.json()
    assert ud["doc_type"] == "UTILITY_BILL"
    assert ud["arithmetic_valid"] is True
    assert ud["extracted_json"]["fields"]["provider"]["value"] == "LESCO"
    assert ud["transactions_created"] == 1

    # 2. PTCL Telecom Bill PNG with arithmetic mismatch (Subtotal + Tax 236 > Total)
    ptcl_png = _render_text_png([
        "PTCL FLASH FIBER - BROADBAND BILL",
        "Billing Period: 2026-11-20",
        "Service Charges: PKR 5,000.00",
        "Adv. Tax u/s 236: PKR 1,500.00",
        "Total Payable: PKR 4,800.00",
    ])
    t_res = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("ptcl_bad.png", ptcl_png, "image/png")},
    )
    assert t_res.status_code == 201
    td = t_res.json()
    assert td["doc_type"] == "TELECOM_BILL"
    assert td["arithmetic_valid"] is False
    assert td["ocr_status"] == "NEEDS_REVIEW"
    assert any("Bill arithmetic mismatch" in x for x in td["arithmetic_issues"])

    # 3. Password-protected PDF rejected cleanly with 400
    enc_doc = pymupdf.open()
    p = enc_doc.new_page()
    p.insert_text((50, 50), "Confidential tax statement")
    enc_bytes = enc_doc.tobytes(
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        owner_pw="owner123",
        user_pw="user123",
    )
    enc_doc.close()

    res_pw = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("locked.pdf", enc_bytes, "application/pdf")},
    )
    assert res_pw.status_code == 400
    assert "password-protected" in res_pw.json()["detail"].lower()


def test_bank_csv_row_limit_dos_guard(client):
    from app.doc_ai.bank_csv_parser import parse_bank_csv

    header = "Date,Narration,Debit,Credit,Balance\n"
    sample_rows = "".join(
        f"2026-10-{idx + 1:02d},ATM WITHDRAWAL {idx},1000.00,,{50000 - idx * 1000}.00\n"
        for idx in range(4)
    )
    with pytest.raises(ValueError, match="maximum supported row limit"):
        parse_bank_csv(header + sample_rows, max_rows=3)

    _, headers = _reg_user(client, "csvdos@example.pk", "Hamza Tariq")
    big_rows = "".join(
        "2026-10-01,ATM WITHDRAWAL FEE,100.00,,\n"
        for _ in range(5001)
    )
    res = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"tax_year": "2027", "doc_type": "BANK_CSV"},
        files={"file": ("huge.csv", (header + big_rows).encode("utf-8"), "text/csv")},
    )
    assert res.status_code == 400
    assert "5,000 rows" in res.json()["detail"]
