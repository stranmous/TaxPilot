# TaxPilot — Master Project Tasks & Milestone Tracker

**Status Legend:** `[ ]` Pending · `[-]` In Progress · `[x]` Verified Complete

> Updated incrementally as each milestone and task is implemented and verified.

---

## Mandatory Post-Milestone Adversarial Audit Gate (Applies to Every Milestone M1–M7)
Before marking any milestone complete or starting the next milestone, execute and pass a dedicated adversarial audit covering:
1. **Scientific & Statutory Integrity Audit** — Verify zero data/OOD leakage across splits and feature pipelines, exact FBR statutory math (pure `Decimal`), zero LLM tax math, and grounded RAG/Document AI checks.
2. **Adversarial Security, API & Edge-Case Audit** — Verify auth (`401` on protected routes), cross-tenant isolation, AES-256-GCM AAD / PII redaction, input bounds (`400`/`422`), negative/boundary tests, concurrency safety, and clean `alembic` migrations.
3. **Portability & Build Hygiene Audit** — Verify configurable paths (Docker/standalone compatibility), zero dead code/buttons, full `pytest -v` green, `web` production build exit `0`, and `mobile` checks clean.

---

## Milestone 0: Scope Audit, Design Docs & Repo Initialization
- [x] **M0.1** Complete statutory FBR TY2026 (`FA2025`) & TY2027 (`FA2026`) audit against primary FBR gazette/ordinance PDFs & TY2024 IRIS return workbook
- [x] **M0.2** Initialize Git repository and root `.gitignore`
- [x] **M0.3** Commit approved design artifacts: `docs/PRD.md`, `docs/ARCHITECTURE.md`, `docs/ML_EVAL_PLAN.md`
- [x] **M0.4** Create `TASKS.md` master tracker

---

## Milestone 1: Backend Foundation, Security Core & Deterministic FBR Tax Engine
- [x] **M1.1** Pin Python 3.12 (`uv`), create `backend/pyproject.toml`, `.env.example`, and `app/core/config.py`
- [x] **M1.2** Implement SQLAlchemy 2.0 12-table schema (`app/db/models.py`), SQLite WAL / Postgres-ready session (`app/db/session.py`), and Alembic initial migration (`001_initial_schema`)
- [x] **M1.3** Implement Security Core: Argon2id + JWT auth (`app/security/auth.py`), AES-256-GCM field & vault encryption (`app/security/crypto.py`), and SHA-256 hash-chained audit log + tamper verifier (`app/security/audit_chain.py`)
- [x] **M1.4** Implement versioned FBR statutory rulesets (`rules/base.py`, `rules/ty2026.py`, `rules/ty2027.py`) covering Salaried, Non-Salaried, §4AB surcharges, §154A, §154B, §153, §7B/§151, §231AB, §235, §236, §236Y, Tenth Schedule, §61/§63, §147, §182A
- [x] **M1.5** Implement pure-`Decimal` deterministic Tax Calculator (`calculator.py`), §116 Anti-Plug Wealth Solver (`wealth_solver.py`), 6-Scenario What-If Simulator (`simulator.py`), and IRIS Code Mapper (`iris_mapper.py`)
- [x] **M1.6** Expose FastAPI v1 endpoints (`/health`, `/auth/*`, `/profile/*`, `/tax/*`, `/wealth/*`, `/security/audit-log*`)
- [x] **M1.7** Scaffold `web/` (Next.js 15 + TypeScript + Tailwind) and `mobile/` (Expo React Native Android-only skeleton) — verified `web pnpm build` exit 0 & `mobile` SDK 58 deps + `tsc --noEmit` exit 0
- [x] **M1.8** Write & pass 60+ `pytest` tests (TY2026, TY2027, §116 anti-plug, simulator, IRIS codes, AES-256-GCM, audit-chain tamper detection, API integration) and verify `web/` production build — verified `65 passed` in 1.97s
- [x] **M1.A** **Post-Milestone Audit Gate:** Hardened audit chain (`threading.Lock`), bound AES-256-GCM AAD on user/profile PII (`user:{id}:{field}`, `profile:{id}:{year}:pseb_number`), added `IntegrityError` `409` handling & `Literal` segment validation, fixed TY2026 non-resident creator routing, validated `tax_year` in `wealth_solver.py`, fixed simulator associate cap label & IRIS `3009` / mixed `64060290`+`64060285` split, added `Settings.eval_reports_path`, and verified clean `alembic upgrade head -> downgrade base -> upgrade head` + concurrent audit appends
  - **M1 Gate:** `cd backend && uv run pytest -v` (M1 tests + new security/API/tax audit tests all pass) & `cd web && pnpm build` (exit 0)

---

## Milestone 2: Pakistan Synthetic/OOD Data, Colab Pro ML Training & Local Runtime
- [x] **M2.1** Build `ml/data_gen/pakistan_profiles.py` (600 socio-economic taxpayer profiles, 75,257 transactions across TY2026–TY2027 [train: 52,696 / val: 11,214 / ID test: 11,347], 10,200 monthly trajectories)
- [x] **M2.2** Build strictly separated `ml/data_gen/ood_stress_gen.py` (5,000 OOD transactions with 100% disjoint entities/entities-substrings & unseen Roman-Urdu/OCR patterns) & `ml/data_gen/anomaly_injector.py` (650 profiles: 350 clean fit + 150 OOS clean + 150 injected anomalies)
- [x] **M2.3** Create & run training/evaluation pipeline + `ml/notebooks/TaxPilot_ML_Training_ColabPro.ipynb` (`tfidf_tabular_logreg` winner ID F1 `0.9983` / OOD F1 `0.9406` [+0.3946 vs `keyword_baseline` `0.5460`], ECE `0.066`, lat `0.092ms/tx`; `tfidf_tabular_lightgbm` OOD F1 `0.7683`; `tfidf_tabular_hybrid_ensemble` OOD F1 `0.8816`; Conformal Forecaster M5/M8 MAPE `3.02%`/`1.96%` vs naive `4.34%`/`2.84%`, 80%/95% coverage M5 `0.8333`/`0.9889`, M8 `0.7667`/`0.9778`; IsolationForest + rule scorer OOS Hybrid ROC-AUC `0.9994`, PR-AUC `0.9994`, ML-only ROC-AUC `0.9225`, 100% statutory rule recall)
- [x] **M2.4** Export runtime ML artifacts (`backend/app/ml/artifacts/tx_classifier.joblib`, `forecaster_model.json`, `anomaly_model.joblib`) + `ml/eval_reports/*.json` (`classifier_metrics.json`, `forecaster_metrics.json`, `anomaly_metrics.json`)
- [x] **M2.5** Wire local ML inference modules (`classifier_runtime.py`, `forecaster.py`, `risk_scorer.py`) & `/api/v1/analytics/*` endpoints + `backend/tests/test_ml_m2.py`
- [x] **M2.A** **Post-Milestone Audit Gate:** Eliminated all OOD token/template/wallet leakage across `pakistan_profiles.py`, `ood_stress_gen.py`, and `feature_engineering.py` (removed leaked FX/wallet tokens, shared ambiguous narrations realistically, bank-agnostic 8-feature tabular extractor); hardened `TxClassifyInput.direction` `Literal`, `TaxForecastRequest` finite/non-negative inflow & zero-sum handling, fixed non-PSEB §154A slab-jump messaging, constrained `BatchClassifyRequest` (`max_length=500`, `review_threshold`), wired `TX_CLASSIFIED` audit logging + `Settings.eval_reports_path`, added automated zero-leakage & 401/422 tests — verified `80 passed, 0 failed` in 6.60s, `web pnpm build` exit 0, `mobile tsc --noEmit` exit 0
  - **M2 Gate:** Zero OOD leakage verified by test; OOD Macro-F1 `0.9406` (≥ 0.85, +0.3946 over baseline), Anomaly OOS Hybrid ROC-AUC `0.9994` (≥ 0.90) & ML-only ROC-AUC `0.9225` (≥ 0.85), Forecaster beats naive MAPE M5/M8 with empirical coverage within ±8%, `cd backend && uv run pytest -v` (`80 passed`)

---

## Milestone 3: Local Document AI, Evidence Vault & Grounded Legal RAG Copilot
- [x] **M3.1** Build local CPU OCR & extraction pipeline (`pymupdf` + `rapidocr-onnxruntime`), Pakistani bank CSV parsers (`bank_csv_parser.py`, 12 banks/wallets, running-balance audit), and PRC / Salary Slip / Utility / Telecom / Donation / VPS / Receipt extractors (`extractors.py`, including SBP `9471` home-remittance trap warning)
- [x] **M3.2** Implement confidence scoring, SHA-256 + fuzzy duplicate detection (`duplicates.py`), pure-`Decimal` arithmetic consistency validator, and AES-256-GCM AAD-bound Evidence Vault storage (`vault.py`, `/api/v1/documents/*`, `/api/v1/transactions/*` with strict cross-tenant guards)
- [x] **M3.3** Build FBR statutory RAG corpus from `ITO2001_2026.pdf` + `FinanceAct2026.pdf` (`ml/rag/build_corpus.py`: `189` chunks across `51` sections/schedules, footnote-stripped) and hybrid BM25 + `fastembed` (`BAAI/bge-small-en-v1.5`) RRF retriever (`retriever.py`)
- [x] **M3.4** Implement mandatory fail-closed PII Redaction Gate (`pii_redactor.py`), scope/injection guard (`scope_guard.py`), `gemini-3.8-flash` (`store=False`, `thinking_level="low"`) Interactions client + offline extractive synthesizer (`llm_client.py`), post-gen citation verifier (`citation_verifier.py`), and `/api/v1/copilot/*` endpoints
- [x] **M3.5** Run Document AI (`test_doc_ai_m3.py`), 0-PII-leakage security suite (`test_copilot_m3.py`), and 30-question RAG evaluation benchmark (`ml/rag/eval_rag.py` -> `ml/eval_reports/rag_metrics.json`: 25 in-scope [11 plain-English + 14 section-referenced] + 5 traps; Hybrid RRF `Recall@5 = 1.0`, `plain_english_recall_at_5 = 1.0`, `MRR@5 = 0.9413`, `Citation Precision = 1.0`, `Out-of-Scope Refusal = 1.0`, `PII Leak Count = 0`; all 4 gates `true`)
- [x] **M3.A** **Post-Milestone Audit Gate:** Fixed `CopilotSession.title` raw-PII leak in `backend/app/copilot/service.py` (now creates session title from redacted question) + extended DB/`GET /sessions` PII-leak test (`test_zero_pii_leakage_to_llm_and_db_across_turns`); added `max_rows=5000` CSV DoS guard in `bank_csv_parser.py` + `test_bank_csv_row_limit_dos_guard`; upgraded 10 RAG benchmark questions to sectionless plain-English and verified `Recall@5 = 1.0` (`Dense` `0.9091` -> `Hybrid` `1.0`); verified decompression-bomb (`MAX_IMAGE_PIXELS`), password-PDF rejection, path-traversal/AAD vault guards, `pytest` (`92 passed, 0 failed, 0 skipped, 0 warnings` in `22.99s`), `web pnpm build` exit `0`, and `mobile npx tsc --noEmit` exit `0`
  - **M3 Gate:** 0 PII leaks (LLM prompt + `CopilotSession.title` + `CopilotMessage` + `AuditLog`), Citation Precision = 100%, 100% out-of-scope/injection refusal, arithmetic & duplicate flags + CSV DoS guard + adversarial M3 audit pass `pytest` (`92 passed`)

---

## Milestone 4: Compliance Monitor, IRIS Export Pack & Seeded Demo Personas
- [x] **M4.1** Implement data-driven Compliance Calendar & rule alert generator (`app/compliance/calendar_engine.py`: 11 triggers covering Sep 30 return deadline, §182A Rs 1,000 TY2026 / Rs 25,000 TY2027 FA2026 ATL surcharge, §147 Q1–Q4 dates, PSEB renewal/missing expiry & unregistered `0.75%` savings, unmatched FX PRCs, SBP `9471` trap across TX + OCR docs, §154A(2)(c) non-PSEB sales tax risk, arithmetic/duplicate doc alerts, §116 anti-plug bank floor, §165AB Rs 100M reporting; idempotent sync preserving `COMPLETED`/`DISMISSED` & auto-resolving cleared alerts) + `/api/v1/compliance/*`
- [x] **M4.2** Build ReportLab A4 IRIS Return Summary PDF (`01_iris_return_summary.pdf`), §116 Wealth Reconciliation PDF/CSV (`03_wealth_reconciliation_116.pdf`, `04_wealth_reconciliation_116.csv`), Transaction Ledger CSV, and SHA-256 Evidence Manifest ZIP packager (`app/exports/pdf_builder.py`, `app/exports/packager.py`, `/api/v1/exports/*` with byte-for-byte `/verify`)
- [x] **M4.3** Build `backend/app/db/seed_demo.py` with 3 idempotent realistic Pakistani taxpayer demo accounts (`hamza.freelancer@taxpilot.pk`, `ayesha.salaried@taxpilot.pk`, `bilal.mixed@taxpilot.pk`, password `DemoPass123!`) across TY2026–TY2027 + real RapidOCR/PyMuPDF/ML-ingested encrypted sample documents & `backend/app/db/sample_docs/demo_prc_trap_9471.png`
- [x] **M4.4** Verify export ZIP integrity, PyMuPDF PDF contents, manifest SHA-256 byte-for-byte verification, compliance alert boundaries, and all 3 demo personas end-to-end (`tests/test_compliance_and_exports_m4.py`)
- [x] **M4.A** **Post-Milestone Audit Gate:** Audited compliance date/PSEB-expiry boundaries, added missing-PSEB-expiry reminder (`calendar_engine.py`), tightened direction-filtered transaction fallback & Sec 235 min/adj split (`packager.py`), computed Bilal's exact `fx_to_total_income_ratio` (`0.2647`) for authentic RiskAssessment red-flag surfacing, verified ZIP 1-byte tamper, forged-manifest vs DB digest, rogue file, ZIP-Slip `../../` traversal, Vault SHA-256 mismatch fail-closed `400`, ReportLab XML tag escaping, CSV formula neutralization, auth `401`/cross-tenant `404`, `pytest` (`96 passed in 28.96s`, 0 failed, 0 warnings), `web pnpm build` exit `0`, and `mobile npx tsc --noEmit` exit `0`
  - **M4 Gate:** One-click ZIP validates byte-for-byte cleanly; all 3 demo personas reconcile §116 to `PKR 0.00` discrepancy and pass end-to-end M4 audit (`96 passed`)

---

## Milestone 5: Web Command Center (`web/`)
- [x] **M5.1** Build editorial light-mode AuthGate (`auth/login` + `auth/register` with `autofill-sign-in-form` & `:user-invalid` validation), responsive `CommandShell` sidebar + mobile `<dialog>` drawer, `TY2026`/`TY2027` segmented switcher, and quick-launch demo persona selector
- [x] **M5.2** Build `OverviewAndForecastView` (`GET /api/v1/tax/summary`, Recharts P10/P50/P90 conformal band chart, slab headroom, monthly reserve target, interactive Tax Workbench & audit trace table)
- [x] **M5.3** Build `VaultAndLedgerView` (drag-drop document upload, per-field OCR confidence bars, arithmetic & duplicate/SBP `9471` warnings, decrypted download, delete `<dialog>`, and responsive ML transaction ledger with 1-tap category override & PRC link selector)
- [x] **M5.4** Build `WealthAndOptimizerView` (`GET /api/v1/wealth/summary`, §116 reconciliation solver + Recharts bank-inferred floor anti-plug chart, and 6-scenario What-If optimizer with savings bar chart)
- [x] **M5.5** Build `RiskAndMlLabView` (`GET /api/v1/analytics/risk-score/latest`, z-score attributions, ID vs OOD Macro-F1 chart & 12×12 class-labeled confusion matrix, Forecaster/Anomaly/RAG benchmark cards), `CopilotView` (PII Redaction Gate shield & modal statutory citation chips), `ComplianceView` (rule sync, date evaluator & status controls), and `ExportsAndAuditView` (IRIS mapping preview, SHA-256 ZIP generate/verify/download & hash-chain tamper verifier)
- [x] **M5.A** **Post-Milestone Audit Gate:** Verified `pnpm lint` (0 errors/warnings), `pnpm build` clean, `uv run pytest -v` (`97 passed in 44.64s`, 0 warnings), `mobile npx tsc --noEmit` exit `0`, plus live Next.js + FastAPI E2E walkthrough across all 3 personas (Hamza, Ayesha, Bilal), `TY2026`/`TY2027` switching, and full multi-viewport responsive audit across `AuthGate` + all 7 tabs at `375x812` mobile, `768x1024` tablet, and `1440x900` desktop (`0px` horizontal overflow, `0` console errors, `0` uncaught page errors, `0` HTTP `>=400` responses); visually inspected host screenshots and fixed mobile Vault/view `min-w-0` wrapping, 12×12 confusion matrix scroll containment, stacked `.tp-stack-mobile` cell wrapping, IRIS tab bar wrapping, optimizer 5-input breakpoints & short chart labels, Amount `whitespace-nowrap`, and typography scaling (`0.8125rem`–`1.6875rem`)
  - **M5 Gate:** `pnpm build` clean + full live browser E2E walkthrough across all 3 personas & 7 modules passed cleanly + visual/responsive M5.A audit passed

---

## Milestone 6: Android Companion App (`mobile/` on `Pixel_6` AVD)
- [x] **M6.1** Verify native Android Gradle build (`expo prebuild --platform android` + APK built cleanly via Gradle `assembleDebug -PreactNativeArchitectures=x86_64` with CMake `4.1.2` + custom `withLocalDevNetworkSecurity` plugin & installed on `Pixel_6` AVD via `adb reverse tcp:8000 tcp:8000`)
- [x] **M6.2** Implement Auth (`expo-secure-store`), Tax Status Dashboard, and Transaction Quick-Review Queue (TY2026/TY2027 toggle, Conformal P10–P50–P90 interval, Sec 116 reconciliation, live reclassify mutation & `force-stop` session persistence verified on `Pixel_6` AVD)
- [x] **M6.3** Implement Native Camera & Document Picker WHT/Receipt Scanner with extraction confirmation (`CameraView` live capture + `DocumentsUI` `android_nayatel_wht_receipt.png` `sendMultipartXhr` upload -> `VERIFIED`, `TELECOM_BILL`, `TX Created: 1`, `PKR 1,500` WHT -> live update to `PKR 33,900` refundable & Vault delete rollback to `PKR 32,400`)
- [x] **M6.4** Implement Compliance Alerts + Android local push notifications (`expo-notifications` channel `taxpilot-compliance` verified in `dumpsys notification --noredact` with live alert record & 3 scheduled reminders) and Grounded Tax Copilot screen (`PII Scrubbed (1)`, `[REDACTED_CNIC]`, inline bold/bullet formatting, `[§154A]` citation excerpt sheet)
- [x] **M6.A** **Post-Milestone Audit Gate:** Adversarial mobile audit passed on `Pixel_6` AVD (camera permission denial fallback + grant, `127.0.0.1:8999` unreachable backend recovery + `Reset Localhost`, `SecureStore` logout wipe verified across `am force-stop` relaunch, live Android-to-backend Vault sync & delete rollback, `backend` `98 passed`, `web` `lint`/`build` exit `0`, `mobile` `tsc --noEmit` exit `0`, Gradle `assembleDebug` `BUILD SUCCESSFUL`)
  - **M6 Gate:** Live Android APK on `Pixel_6` AVD uploads receipts into shared encrypted Evidence Vault & updates live tax computations (`wht_236_telecom_paid_pkr` `14400.00 -> 15900.00`, `refundable_tax_pkr` `32400.00 -> 33900.00`) + M6 audit passes

---

## Milestone 7: Hardening, Docker Packaging & Demo Rehearsal
- [x] **M7.1** Full end-to-end verification pass (`backend/Dockerfile` + `web/Dockerfile` + `docker-compose.yml` live Compose build/health/HTTP smoke tests + `down -v`, `pytest` 98 passed, isolated SQLite audit-chain tamper detection verified, `web` `pnpm lint`/`build` exit 0, `mobile` `tsc --noEmit` exit 0, Android Debug APK `assembleDebug` `BUILD SUCCESSFUL`)
- [x] **M7.2** Write `README.md` (setup, architecture, Colab reproduction steps, evaluation summary) & `docs/PROFESSOR_QA_DEFENSE.md` (and harmonize `docs/ARCHITECTURE.md` to `gemini-3.5-flash-lite`)
- [x] **M7.3** Rehearse 5-minute end-to-end live synchronized Web + Android demo (`Pixel_6` AVD Nayatel §236 upload `VERIFIED`/`95%` conf -> Web Overview & Vault live sync `PKR 118,900` WHT / `PKR 33,900` refundable -> live `gemini-3.5-flash-lite` Copilot PII scrub `[REDACTED_CNIC]` + `[§154A]` citation -> SHA-256 ZIP manifest & hash-chain verify -> Vault delete live rollback to `PKR 32,400` on both Web & Android with `0` browser/logcat errors) & confirm all `TASKS.md` items complete
- [x] **M7.A** **Post-Milestone Audit Gate:** Final clean-room clone/build verification, hardened `.gitignore` (`backend/exports/`, `exports/`), secret scan (`0` hits across `184` non-ignored files, `backend/.env` verified gitignored), docs/metrics reconciliation verbatim against live `ml/eval_reports/*.json`, post-edit verification pass (`pytest` 98 passed, `web` lint/build, `mobile` `tsc --noEmit`, `docker compose config -q`), and professor defense readiness check
