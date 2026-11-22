import os

import pytest
from cryptography.exceptions import InvalidTag
from sqlalchemy import select

from app.db.models import AuditLog
from app.security.audit_chain import append_audit_event, verify_audit_chain
from app.security.auth import hash_password, verify_password
from app.security.crypto import CryptoService


def test_aes_256_gcm_round_trip_and_unique_nonces():
    crypto = CryptoService(os.urandom(32))
    cnic = "35202-1234567-1"
    c1 = crypto.encrypt_str(cnic)
    c2 = crypto.encrypt_str(cnic)

    assert c1.startswith("v1:")
    assert c1 != c2  # Random 96-bit nonce guarantees distinct ciphertexts
    assert crypto.decrypt_str(c1) == cnic
    assert crypto.decrypt_str(c2) == cnic


def test_aes_256_gcm_tamper_or_wrong_key_fails():
    key1 = os.urandom(32)
    key2 = os.urandom(32)
    c1 = CryptoService(key1).encrypt_bytes(b"secret-prc-pdf-bytes")

    # Wrong key
    with pytest.raises(InvalidTag):
        CryptoService(key2).decrypt_bytes(c1)

    # Bit-flip tamper in ciphertext
    tampered = bytearray(c1)
    tampered[-1] ^= 0xFF
    with pytest.raises(InvalidTag):
        CryptoService(key1).decrypt_bytes(bytes(tampered))


def test_argon2id_password_hashing():
    pw = "TaxPilot!2027#Secure"
    hashed = hash_password(pw)
    assert hashed.startswith("$argon2id$")
    assert verify_password(pw, hashed) is True
    assert verify_password("wrong-password", hashed) is False


def test_audit_chain_passes_and_detects_tamper_and_deletion(db_session):
    append_audit_event(db_session, user_id="u1", action="LOGIN", resource_type="user", resource_id="u1")
    append_audit_event(
        db_session,
        user_id="u1",
        action="TAX_CALC",
        resource_type="tax_computation",
        resource_id="c1",
        payload={"tax": "125000"},
    )
    append_audit_event(db_session, user_id="u1", action="EXPORT", resource_type="bundle", resource_id="b1")

    ok = verify_audit_chain(db_session)
    assert ok.valid is True
    assert ok.total_entries == 3

    # Tamper row 2 action silently directly in DB
    row2 = db_session.execute(select(AuditLog).where(AuditLog.seq_no == 2)).scalar_one()
    original_action = row2.action
    row2.action = "TAX_TAMPERED"
    db_session.commit()

    broken = verify_audit_chain(db_session)
    assert broken.valid is False
    assert broken.broken_at_seq == 2
    assert "tampered" in (broken.reason or "").lower()

    # Restore action, delete row 2 to test deletion / sequence gap detection
    row2.action = original_action
    db_session.commit()
    assert verify_audit_chain(db_session).valid is True

    db_session.delete(row2)
    db_session.commit()
    gap = verify_audit_chain(db_session)
    assert gap.valid is False
    assert gap.broken_at_seq == 3
    assert "gap" in (gap.reason or "").lower()


def test_aes_256_gcm_aad_blocks_cross_column_or_cross_user_swap():
    crypto = CryptoService(os.urandom(32))
    enc_cnic = crypto.encrypt_str("35202-1234567-1", aad="user:u1:cnic")
    assert crypto.decrypt_str(enc_cnic, aad="user:u1:cnic") == "35202-1234567-1"

    for wrong_aad in ("user:u2:cnic", "user:u1:ntn", None):
        with pytest.raises(InvalidTag):
            crypto.decrypt_str(enc_cnic, aad=wrong_aad)


def test_audit_chain_thread_safe_concurrent_appends(test_db_engine):
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy.orm import sessionmaker

    engine, _ = test_db_engine
    SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def _worker(i: int) -> int:
        s = SessionFactory()
        try:
            row = append_audit_event(
                s,
                user_id=f"u-{i % 3}",
                action="CONCURRENT_EVENT",
                resource_type="test",
                resource_id=str(i),
                payload={"idx": i},
            )
            return row.seq_no
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=6) as pool:
        seqs = list(pool.map(_worker, range(18)))

    assert sorted(seqs) == list(range(1, 19))
    check_s = SessionFactory()
    try:
        res = verify_audit_chain(check_s)
        assert res.valid is True
        assert res.total_entries == 18
    finally:
        check_s.close()


def test_alembic_upgrade_and_downgrade_clean_sqlite(tmp_path, monkeypatch):
    import sqlite3
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    from app.core.config import get_settings

    db_path = tmp_path / "alembic_roundtrip.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    get_settings.cache_clear()
    try:
        backend_root = Path(__file__).resolve().parents[1]
        cfg = Config(str(backend_root / "alembic.ini"))
        cfg.set_main_option("script_location", str(backend_root / "alembic"))
        command.upgrade(cfg, "head")

        conn = sqlite3.connect(db_path)
        tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        conn.close()
        expected_tables = {
            "users", "tax_profiles", "documents", "transactions", "wealth_items",
            "tax_computations", "compliance_events", "risk_assessments",
            "copilot_sessions", "copilot_messages", "export_bundles", "audit_logs",
        }
        assert expected_tables.issubset(tables)

        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")
        conn2 = sqlite3.connect(db_path)
        tables2 = {
            r[0]
            for r in conn2.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        conn2.close()
        assert expected_tables.issubset(tables2)
    finally:
        get_settings.cache_clear()
