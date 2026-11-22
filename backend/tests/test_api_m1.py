import sqlite3

import pytest
from cryptography.exceptions import InvalidTag


def _register_and_auth(client, email: str, full_name: str, cnic: str, ntn: str):
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "full_name": full_name,
            "cnic": cnic,
            "ntn": ntn,
            "taxpayer_segment": "FREELANCER_IT",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    return data, headers


def test_health_and_rules_endpoints(client):
    h = client.get("/api/v1/health")
    assert h.status_code == 200
    body = h.json()
    assert body["status"] == "ok"
    assert body["db_ok"] is True
    assert body["supported_tax_years"] == [2026, 2027]

    r27 = client.get("/api/v1/tax/rules/2027")
    assert r27.status_code == 200
    assert r27.json()["sec154b_enabled"] is True

    r_bad = client.get("/api/v1/tax/rules/2035")
    assert r_bad.status_code == 400


def test_pii_encrypted_at_rest_in_sqlite_and_decrypted_for_owner(client):
    raw_cnic = "35202-9988776-3"
    raw_ntn = "4455667-8"
    reg, headers = _register_and_auth(client, "ali@example.pk", "Ali Raza", raw_cnic, raw_ntn)

    # Verify raw SQLite rows do NOT store plaintext PII
    conn = sqlite3.connect(client.test_db_path)
    row = conn.execute(
        "SELECT full_name_enc, cnic_enc, ntn_enc FROM users WHERE id = ?",
        (reg["user"]["id"],),
    ).fetchone()
    conn.close()
    assert row is not None
    assert all(col.startswith("v1:") for col in row)
    assert raw_cnic not in row[1]
    assert raw_ntn not in row[2]
    assert "Ali Raza" not in row[0]

    # Verify /auth/me decrypts cleanly for owner
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["cnic"] == raw_cnic
    assert me.json()["ntn"] == raw_ntn


def test_auth_login_refresh_and_tenant_isolation(client):
    _, headers_a = _register_and_auth(client, "usera@example.pk", "Ayesha Khan", "61101-1111111-2", "1111111-1")
    _, headers_b = _register_and_auth(client, "userb@example.pk", "Bilal Ahmed", "42101-2222222-3", "2222222-2")

    # User A updates profile with secret PSEB number
    put_a = client.put(
        "/api/v1/profile/2027",
        headers=headers_a,
        json={
            "taxpayer_segment": "FREELANCER_IT",
            "is_atl_filer": True,
            "is_pseb_registered": True,
            "pseb_number": "PSEB-LHR-99001",
            "opening_wealth_pkr": "2500000",
        },
    )
    assert put_a.status_code == 200
    assert put_a.json()["pseb_number"] == "PSEB-LHR-99001"

    # User B reading own profile never sees User A's PSEB number or opening wealth
    prof_b = client.get("/api/v1/profile/2027", headers=headers_b)
    assert prof_b.status_code == 200
    assert prof_b.json()["pseb_number"] is None
    assert prof_b.json()["is_pseb_registered"] is False

    # User B audit log only contains User B's own events
    audit_b = client.get("/api/v1/security/audit-log", headers=headers_b)
    assert audit_b.status_code == 200
    assert all(item["action"] != "PROFILE_UPDATED" for item in audit_b.json())

    # Unauthenticated request rejected
    assert client.get("/api/v1/profile/2027").status_code == 401

    # Login + refresh works
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "usera@example.pk", "password": "StrongPassword123!"},
    )
    assert login_resp.status_code == 200
    ref_resp = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": login_resp.json()["refresh_token"]},
    )
    assert ref_resp.status_code == 200
    assert ref_resp.json()["user"]["email"] == "usera@example.pk"


def test_full_api_tax_simulate_wealth_iris_and_audit_verify(client):
    _, headers = _register_and_auth(client, "freelancer@example.pk", "Hamza Tariq", "35201-5555555-7", "7788990-1")

    calc_payload = {
        "tax_year": 2027,
        "is_atl_filer": True,
        "is_pseb_registered": False,
        "exports_it_fx_pkr": "6000000",
        "salary_income_pkr": "0",
        "wht_236_telecom_paid_pkr": "12000",
    }
    calc = client.post("/api/v1/tax/calculate", headers=headers, json=calc_payload)
    assert calc.status_code == 200, calc.text
    assert calc.json()["ftr_154a_tax_pkr"] == "60000.00"

    sim = client.post("/api/v1/tax/simulate", headers=headers, json={"baseline_input": calc_payload})
    assert sim.status_code == 200
    scenarios = {s["scenario_id"]: s for s in sim.json()["scenarios"]}
    assert scenarios["pseb_registration"]["tax_savings_pkr"] == "45000.00"

    wealth_payload = {
        "tax_year": 2027,
        "opening_assets_pkr": "2000000",
        "closing_assets_pkr": "5500000",
        "inflow_ftr_income_7033_pkr": "6000000",
        "declared_personal_expenses_7089_pkr": "2440000",
        "tax_paid_outflow_pkr": "60000",
        "bank_inferred_expense_floor_pkr": "2400000",
    }
    wealth = client.post("/api/v1/wealth/reconcile", headers=headers, json=wealth_payload)
    assert wealth.status_code == 200
    assert wealth.json()["reconciliation_status"] == "RECONCILED"
    assert wealth.json()["expense_underdeclaration_flag"] is False

    iris = client.post(
        "/api/v1/tax/iris-map",
        headers=headers,
        json={"tax_input": calc_payload, "wealth_input": wealth_payload},
    )
    assert iris.status_code == 200
    assert len(iris.json()["wealth_statement_lines"]) > 0

    verify = client.get("/api/v1/security/audit-log/verify", headers=headers)
    assert verify.status_code == 200
    assert verify.json()["valid"] is True
    assert verify.json()["total_entries"] >= 4


def test_auth_error_cases_and_persist_false_calculate(client):
    _, headers = _register_and_auth(client, "edge@example.pk", "Sana Malik", "61101-7777777-8", "9988776-1")

    # Duplicate email returns 409
    dup = client.post(
        "/api/v1/auth/register",
        json={
            "email": "edge@example.pk",
            "password": "StrongPassword123!",
            "full_name": "Sana Malik",
        },
    )
    assert dup.status_code == 409

    # Wrong password returns 401
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "edge@example.pk", "password": "WrongPassword123!"},
    )
    assert bad_login.status_code == 401

    # Invalid bearer token returns 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"}).status_code == 401

    # persist=false computes without saving audit event for calculation
    before_count = len(client.get("/api/v1/security/audit-log", headers=headers).json())
    calc = client.post(
        "/api/v1/tax/calculate?persist=false",
        headers=headers,
        json={"tax_year": 2027, "salary_income_pkr": "2400000"},
    )
    assert calc.status_code == 200
    after_count = len(client.get("/api/v1/security/audit-log", headers=headers).json())
    assert after_count == before_count


def test_audit_m1_validation_aad_swap_and_whitespace_pii(client):
    # Invalid taxpayer_segment rejected with 422
    bad_seg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "badseg@example.pk",
            "password": "StrongPassword123!",
            "full_name": "Bad Segment",
            "taxpayer_segment": "CORPORATE_PVT_LTD",
        },
    )
    assert bad_seg.status_code == 422

    # Whitespace-only CNIC/NTN normalized to None in SQLite (no encrypted blank string)
    reg, headers = _register_and_auth(client, "blankpii@example.pk", "Nadia Khan", "   ", "  ")
    conn = sqlite3.connect(client.test_db_path)
    row = conn.execute(
        "SELECT cnic_enc, ntn_enc FROM users WHERE id = ?",
        (reg["user"]["id"],),
    ).fetchone()
    conn.close()
    assert row == (None, None)

    # Unsupported tax year on /wealth/reconcile returns 400
    bad_wealth = client.post(
        "/api/v1/wealth/reconcile",
        headers=headers,
        json={"tax_year": 2035},
    )
    assert bad_wealth.status_code == 400

    # Cross-column ciphertext swap blocked by AES-256-GCM AAD
    reg2, headers2 = _register_and_auth(client, "swap@example.pk", "Tariq Mehmood", "35202-1111111-1", "9999999-1")
    conn = sqlite3.connect(client.test_db_path)
    cnic_enc, ntn_enc = conn.execute(
        "SELECT cnic_enc, ntn_enc FROM users WHERE id = ?",
        (reg2["user"]["id"],),
    ).fetchone()
    conn.execute("UPDATE users SET cnic_enc = ? WHERE id = ?", (ntn_enc, reg2["user"]["id"]))
    conn.commit()
    conn.close()

    with pytest.raises(InvalidTag):
        client.get("/api/v1/auth/me", headers=headers2)

