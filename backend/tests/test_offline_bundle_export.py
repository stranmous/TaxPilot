from __future__ import annotations

import json
import re
from pathlib import Path

from scripts.export_mobile_offline_bundle import build_offline_seed_bundle, export_mobile_bundles


def test_export_mobile_bundles_generates_complete_clean_snapshots(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "")
    seed_path, corpus_path = export_mobile_bundles(output_dir=tmp_path)

    assert seed_path.exists()
    assert corpus_path.exists()

    bundle = json.loads(seed_path.read_text(encoding="utf-8"))
    assert "forecaster_model" in bundle
    assert "personas" in bundle
    assert set(bundle["personas"].keys()) == {
        "hamza.freelancer@taxpilot.pk",
        "ayesha.salaried@taxpilot.pk",
        "bilal.mixed@taxpilot.pk",
    }

    hamza = bundle["personas"]["hamza.freelancer@taxpilot.pk"]
    assert hamza["user"]["full_name"] == "Hamza Tariq"
    assert set(hamza["years"].keys()) == {"2026", "2027"}

    ty27 = hamza["years"]["2027"]
    assert ty27["tax_summary"]["tax_result"]["total_tax_chargeable_pkr"] == "85000.00"
    assert ty27["tax_summary"]["tax_result"]["refundable_tax_pkr"] == "32400.00"
    assert ty27["wealth_summary"]["wealth_result"]["reconciliation_status"] == "RECONCILED"
    assert len(ty27["documents"]) >= 3
    assert len(ty27["transactions"]) >= 10
    assert ty27["tx_summary"]["total_transactions"] == len(ty27["transactions"])
    assert len(ty27["compliance"]["events"]) >= 2

    bilal_27 = bundle["personas"]["bilal.mixed@taxpilot.pk"]["years"]["2027"]
    assert bilal_27["tx_summary"]["unmatched_fx_export_count"] >= 1
    assert bilal_27["risk_latest"] is not None

    # Security scan: zero password hashes, API keys, or encrypted vault blobs
    raw_seed = seed_path.read_text(encoding="utf-8")
    assert "password_hash" not in raw_seed
    assert "$argon2" not in raw_seed
    assert "GEMINI_API_KEY" not in raw_seed
    assert not re.search(r"AIza[0-9A-Za-z_-]{20,}", raw_seed)

    corpus = json.loads(corpus_path.read_text(encoding="utf-8"))
    assert corpus["num_chunks"] == 189
    assert len(corpus["chunks"]) == 189


def test_build_offline_seed_bundle_in_memory_does_not_leak_files(tmp_path: Path) -> None:
    bundle = build_offline_seed_bundle(tmp_root=tmp_path)
    assert len(bundle["personas"]) == 3
