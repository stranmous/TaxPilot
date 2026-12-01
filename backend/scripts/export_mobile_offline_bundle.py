from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

_BACKEND_DIR = Path(__file__).resolve().parent.parent
_REPO_ROOT = _BACKEND_DIR.parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.api.v1.analytics import get_latest_risk_score
from app.api.v1.auth import _serialize_user
from app.api.v1.compliance import get_calendar
from app.api.v1.documents import list_documents
from app.api.v1.profile import _to_profile_out
from app.api.v1.tax import get_tax_summary
from app.api.v1.transactions import list_transactions, summarize_transactions
from app.api.v1.wealth import get_wealth_summary
from app.compliance.calendar_engine import sync_compliance_calendar
from app.core.config import get_settings
from app.db import models as _models  # noqa: F401
from app.db.models import TaxProfile, User
from app.db.seed_demo import DEMO_AS_OF_DATE, DEMO_PERSONAS, seed_demo_data
from app.db.session import Base


def build_offline_seed_bundle(tmp_root: Path | None = None) -> dict[str, Any]:
    """Builds a self-contained, zero-secret snapshot of all 3 demo personas for TY2026 & TY2027."""
    env_keys = (
        "TAXPILOT_ENV",
        "DATABASE_URL",
        "JWT_SECRET_KEY",
        "TAXPILOT_MASTER_KEY",
        "VAULT_DIR",
        "EXPORTS_DIR",
        "GEMINI_API_KEY",
    )
    prior_env = {k: os.environ.get(k) for k in env_keys}
    temp_ctx = tempfile.TemporaryDirectory() if tmp_root is None else None
    work_dir = Path(temp_ctx.name) if temp_ctx is not None else tmp_root
    assert work_dir is not None
    work_dir.mkdir(parents=True, exist_ok=True)

    engine = None
    try:
        db_path = work_dir / "offline_export.db"
        export_master_key = base64.urlsafe_b64encode(
            hashlib.sha256(b"taxpilot-mobile-offline-export-key").digest()
        ).decode("ascii")

        os.environ["TAXPILOT_ENV"] = "test"
        os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
        os.environ["JWT_SECRET_KEY"] = "offline-export-jwt-secret-key-32-bytes"
        os.environ["TAXPILOT_MASTER_KEY"] = export_master_key
        os.environ["VAULT_DIR"] = str(work_dir / "vault")
        os.environ["EXPORTS_DIR"] = str(work_dir / "exports")
        os.environ["GEMINI_API_KEY"] = ""
        get_settings.cache_clear()

        engine = create_engine(
            f"sqlite:///{db_path}",
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(engine, "connect")
        def _pragmas(conn, _rec):
            cur = conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON;")
            cur.close()

        Base.metadata.create_all(bind=engine)
        SessionLocalExport = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        db = SessionLocalExport()
        try:
            seed_demo_data(db, write_sample_docs=False)

            personas_out: dict[str, Any] = {}
            for p_meta in DEMO_PERSONAS:
                email = p_meta["email"]
                user = db.execute(select(User).where(User.email == email)).scalar_one()
                user_out = _serialize_user(user).model_dump(mode="json")

                years_out: dict[str, Any] = {}
                for yr in (2026, 2027):
                    sync_compliance_calendar(db, user=user, tax_year=yr, as_of=DEMO_AS_OF_DATE)
                    prof = db.execute(
                        select(TaxProfile).where(
                            TaxProfile.user_id == user.id,
                            TaxProfile.tax_year == yr,
                        )
                    ).scalar_one()
                    risk = get_latest_risk_score(tax_year=yr, current_user=user, db=db)

                    docs = list_documents(
                        tax_year=yr,
                        doc_type=None,
                        limit=200,
                        offset=0,
                        current_user=user,
                        db=db,
                    )
                    txs = list_transactions(
                        tax_year=yr,
                        category=None,
                        direction=None,
                        needs_review_only=False,
                        search=None,
                        limit=300,
                        offset=0,
                        current_user=user,
                        db=db,
                    )
                    years_out[str(yr)] = {
                        "profile": _to_profile_out(prof, user).model_dump(mode="json"),
                        "tax_summary": get_tax_summary(tax_year=yr, current_user=user, db=db).model_dump(mode="json"),
                        "wealth_summary": get_wealth_summary(tax_year=yr, current_user=user, db=db).model_dump(mode="json"),
                        "risk_latest": risk.model_dump(mode="json") if risk is not None else None,
                        "documents": [d.model_dump(mode="json") for d in docs],
                        "transactions": [t.model_dump(mode="json") for t in txs],
                        "tx_summary": summarize_transactions(tax_year=yr, current_user=user, db=db).model_dump(mode="json"),
                        "compliance": get_calendar(
                            tax_year=yr,
                            as_of=DEMO_AS_OF_DATE,
                            refresh=False,
                            current_user=user,
                            db=db,
                        ).model_dump(mode="json"),
                    }

                personas_out[email] = {
                    "key": p_meta["key"],
                    "demo_password": p_meta["password"],
                    "user": user_out,
                    "years": years_out,
                }
        finally:
            db.close()

        forecaster_path = _BACKEND_DIR / "app" / "ml" / "artifacts" / "forecaster_model.json"
        forecaster_model = json.loads(forecaster_path.read_text(encoding="utf-8"))

        return {
            "version": "1.0.0",
            "demo_as_of_date": DEMO_AS_OF_DATE.isoformat(),
            "forecaster_model": forecaster_model,
            "personas": personas_out,
        }
    finally:
        if engine is not None:
            engine.dispose()
        for k, prev in prior_env.items():
            if prev is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = prev
        get_settings.cache_clear()
        if temp_ctx is not None:
            temp_ctx.cleanup()


def export_mobile_bundles(output_dir: Path | None = None) -> tuple[Path, Path]:
    target_dir = output_dir or (_REPO_ROOT / "mobile" / "src" / "data")
    target_dir.mkdir(parents=True, exist_ok=True)

    bundle = build_offline_seed_bundle()
    seed_path = target_dir / "offlineSeedBundle.json"
    seed_path.write_text(json.dumps(bundle, indent=2), encoding="utf-8")

    src_corpus = _BACKEND_DIR / "app" / "copilot" / "corpus" / "fbr_statutory_corpus.json"
    corpus_path = target_dir / "fbrStatutoryCorpus.json"
    shutil.copyfile(src_corpus, corpus_path)
    return seed_path, corpus_path


if __name__ == "__main__":
    seed_out, corpus_out = export_mobile_bundles()
    print(f"Exported offline bundle: {seed_out} ({seed_out.stat().st_size} bytes)")
    print(f"Copied FBR corpus: {corpus_out} ({corpus_out.stat().st_size} bytes)")
