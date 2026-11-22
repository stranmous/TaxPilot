# TaxPilot — Technical Defense & Professor Viva Q&A Guide

Prepared for technical defense and live demonstration of **TaxPilot** across its statutory FBR engine, ML/RAG architecture, cryptographic security guarantees, and multi-client engineering. All file references and evaluation figures reflect the verified repository state.

---

## 1. Why enforce "Zero LLM Tax Math" instead of letting Gemini calculate taxes?

**Answer:** Progressive slab tax law has discontinuities, surcharge thresholds, regime elections (`FTR` vs `NTR` vs `Minimum Tax`), and exact rounding rules where even minor arithmetic hallucination makes a filing legally invalid.
- In TaxPilot, **100% of tax calculations execute in pure Python `Decimal(..., ROUND_HALF_UP)`** inside [`backend/app/tax_engine/calculator.py`](../backend/app/tax_engine/calculator.py) using versioned frozen rulesets ([`ty2026.py`](../backend/app/tax_engine/rules/ty2026.py), [`ty2027.py`](../backend/app/tax_engine/rules/ty2027.py)).
- In [`backend/app/copilot/service.py`](../backend/app/copilot/service.py), `_BASE_SYSTEM_INSTRUCTION` embeds `ZERO_LLM_TAX_MATH`, and when `requires_deterministic_math_disclaimer()` detects calculation requests, the Copilot explicitly explains statutory rules while delegating numeric calculations to `/api/v1/tax/calculate`.
- Every line item emits a structured `TraceStep` (`step_id`, `label`, `statutory_ref`, `formula`, `amount_pkr`) inspectable in the Web Audit Trace drawer and PDF export.

---

## 2. How does TaxPilot handle FBR rule changes between TY2026 (Finance Act 2025) and TY2027 (Finance Act 2026)?

**Answer:** Rules are immutably versioned per `tax_year` via `TaxYearRules` (`FBR-TY2026-FA2025-v1` vs `FBR-TY2027-FA2026-v1`), enabling instant side-by-side comparison across the API, Web switcher, and Android app:
- **Salaried Slabs (`First Sched. Pt I Div I(2)`):** TY2026 uses 6 slabs (`0%` to `35% > 4.1M`); TY2027 introduces 8 revised slabs (`20%` on `2.2M–3.2M`, `25%` `3.2M–4.1M`, `29%` `4.1M–5.6M`, `32%` `5.6M–7.0M`, `35% > 7.0M`).
- **§4AB Surcharge:** TY2026 applies `9%` surcharge on salaried tax when taxable salary exceeds `Rs 10M` (`salaried_surcharge_rate=0.09`); Finance Act 2026 abolishes it in TY2027 (`salaried_surcharge_rate=0.00`), while keeping `10%` on non-salaried income above `Rs 10M`.
- **§154B Social Media Creators (`Div IIIAB`):** Disabled in TY2026 (`sec154b_enabled=False`); active in TY2027 (`5%` ATL / `10%` non-ATL; minimum tax under normal slabs for residents, final tax for non-residents without permanent establishment).
- **§153(1)(b) Local Services:** `IND_PROF` (`15%` ATL / `30%` non-ATL), `OTHER_SERVICES` (`11% -> 14%`), `SPECIFIED_SERVICES` (`6% -> 7%`).
- **§236Y Foreign Card:** Cut from `5%`/`10%` in TY2026 to `0.5%`/`1.0%` in TY2027.
- **§182A Late-Filer ATL Surcharge:** Increased from `Rs 1,000` (TY2026) to `Rs 25,000` (TY2027).

---

## 3. How did you prevent data leakage in synthetic ML training, and why did LogisticRegression beat LightGBM on OOD?

**Answer:**
1. **Strict Generator Separation & Domain-Invariant Features:**
   - In-distribution data (`75,257` transactions across `600` profiles: `train=52,696`, `val=11,214`, `id_test=11,347`) comes from [`ml/data_gen/pakistan_profiles.py`](../ml/data_gen/pakistan_profiles.py).
   - OOD stress-test data (`5,000` transactions in [`ml/data_gen/ood_stress_gen.py`](../ml/data_gen/ood_stress_gen.py)) uses 100% disjoint entity/merchant substrings, unseen bank phrasing, Roman-Urdu narrations (`tankhwah`, `bijli bill`, `kiraya`, `chanda`), truncations, and OCR noise (`0/O`, `1/I`, `5/S`), and is verified by `backend/tests/test_ml_m2.py` for zero OOD entity leakage.
   - [`backend/app/ml/feature_engineering.py`](../backend/app/ml/feature_engineering.py) omits bank names from TF-IDF inputs (`build_text_input` only concatenates OCR-normalized narration + direction token) and restricts tabular features to 8 bank-agnostic signals (`PakistanTxTabularExtractor`).
2. **Why `tfidf_tabular_logreg` (`0.9406`) beat `tfidf_tabular_lightgbm` (`0.7683`) on OOD:**
   - `LightGBM` achieves slightly higher ID accuracy (`0.9986` vs `0.9984`), but decision trees over `~12,000` sparse high-dimensional word+char TF-IDF dimensions greedily split on narrow ID token indicators that disappear under OOD lexical shift.
   - Regularized multinomial `LogisticRegression` over dense linear combinations of **character `char_wb` + word n-grams** preserves distributed partial evidence across morphological stems, Roman-Urdu transliterations, and OCR-perturbed substrings, delivering **`0.9406` OOD Macro-F1** (`+0.3946` above the `0.5460` keyword baseline) at **`0.092 ms/tx`**.

---

## 4. How does the Year-End Tax Forecaster compute uncertainty bounds?

**Answer:** Implemented in [`ml/training/train_forecaster.py`](../ml/training/train_forecaster.py) and [`backend/app/ml/forecaster.py`](../backend/app/ml/forecaster.py):
- First, segment-specific seasonal cumulative income shares (`SALARIED`, `FREELANCER_IT`, `SOLO_BUSINESS_MIXED`, `CREATOR`) yield a seasonal annualization baseline `seas_est = ytd_sum / cum_share[segment][k]`.
- Next, `Ridge(alpha=5.0)` predicts a bounded log-ratio adjustment `log(actual / seas_est)` from YTD CV, recent-vs-early trend, last-month ratio, ATL/PSEB flags, and segment one-hots.
- **5-fold out-of-fold Split-Conformal calibration** collects relative residuals `|actual - pred| / pred` across `train+val` to calibrate finite-sample `P025`, `P10`, `P90`, and `P975` income bounds.
- Crucially, **`P10`, `P50`, and `P90` income projections are passed through `calculate_tax()`** rather than applying a heuristic tax multiplier, capturing exact marginal slab transitions (`Month 5`: income MAPE `3.02%` vs naive `4.34%`, tax MAPE `4.58%` vs naive `6.85%`, `80%/95%` empirical coverage `83.33%/98.89%`; `Month 8`: income MAPE `1.96%` vs `2.84%`, tax MAPE `3.15%` vs `4.86%`, coverage `76.67%/97.78%`).

---

## 5. Does your Anomaly Scorer predict actual FBR audit selection?

**Answer:** **No — and we explicitly disclose that limitation in [`ml/eval_reports/anomaly_metrics.json`](../ml/eval_reports/anomaly_metrics.json), the API response (`methodology_note`), and the UI.** FBR does not publish labeled taxpayer audit-selection datasets.
- We measure **statistical peer deviation + statutory non-compliance risk**:
  - **ML arm (`IsolationForest`):** Fit exclusively on `350` clean profiles (`segment_stats` median/IQR peer robust Z-scores bounds-clipped asymmetrically so hyper-compliant `0.0` wealth gaps are never penalized as outliers). Out-of-sample ML-only ROC-AUC is **`0.9225`** (`PR-AUC = 0.9136`).
  - **Deterministic rule arm:** Checks 10 explicit ITO 2001/FA 2026 violations (`SEC116_UNEXPLAINED_WEALTH_GAP`, `SEC116_EXPENSE_PLUG_BELOW_BANK_FLOOR`, `SEC154A_MISSING_OR_UNMATCHED_PRC`, `SBP_9471_HOME_REMITTANCE_MISCLASSIFICATION`, `EXPIRED_PSEB_CLAIMED_025_RATE`, `SEC154B_MISROUTED_AS_FTR`, §165AB `Rs 100M` reporting, etc.).
  - Combined hybrid OOS evaluation on `150` unseen clean + `150` injected anomalies achieves **`0.9994` ROC-AUC**, **`0.9994` PR-AUC**, and **`1.0` (`100%`) statutory rule recall**.

---

## 6. What is the "Anti-Plug Guard" in the §116 Wealth Statement Solver?

**Answer:** Under **§116** of the Income Tax Ordinance 2001, taxpayers must reconcile opening + inflows (`IRIS 7049`) against closing net assets + outflows (`IRIS 7089` personal living expenses + taxes/losses). In real filings, taxpayers sometimes artificially "plug" personal expenses (`7089`) downward to make wealth balance without declaring omitted income (§111 risk).
- [`backend/app/tax_engine/wealth_solver.py`](../backend/app/tax_engine/wealth_solver.py) cross-checks declared `7089` expenses against an **independent bank-inferred living/utility/cash outflow floor** (`bank_inferred_expense_floor_pkr`).
- If declared `7089` is below the bank floor, `expense_underdeclaration_flag = True`, exposing `expense_floor_shortfall_pkr` and computing `stress_tested_unreconciled_pkr` using `max(declared_7089, bank_floor)` alongside the user's baseline figures.

---

## 7. How does local Document AI protect privacy and handle Pakistani traps like SBP Code `9471`?

**Answer:** All document ingestion runs locally on CPU inside [`backend/app/doc_ai/`](../backend/app/doc_ai/):
- **Zero External OCR:** `pymupdf` (native PDF text + `2x` rasterized fallback) and `rapidocr-onnxruntime` extract text locally without uploading receipts/statements to any cloud API.
- **CSV & Image Hardening:** `bank_csv_parser.py` supports 12 Pakistani banks/wallets, verifies running-balance arithmetic, and blocks >`5,000`-row CSV DoS payloads + NUL bytes; `ocr_engine.py` rejects >25-page PDFs, password-locked PDFs, invalid PDF magic headers, and decompression bombs (`Image.MAX_IMAGE_PIXELS = 40_000_000`).
- **SBP `9471` Trap:** Many Pakistani banks mistakenly tag freelancer IT export inflows under home remittance purpose code `9471` (exempt remittance) instead of IT export code `9186` (`§154A`). Both `bank_csv_parser.py` and `extractors.py`/`calendar_engine.py` flag `9471` entries automatically so freelancers obtain bank code correction + e-PRC evidence before filing.
- **Duplicates:** `duplicates.py` detects exact `SHA-256` duplicates and near-identical `(doc_type, amount, date)` fuzzy duplicates across the user's encrypted vault.

---

## 8. How does the Legal Copilot guarantee zero PII leakage and grounded citations?

**Answer:** Every Copilot turn traverses a 5-stage pipeline in [`backend/app/copilot/service.py`](../backend/app/copilot/service.py):
1. **Per-User PII Gathering & Scrubbing (`pii_redactor.py`):** Decrypts the user's known name, email, CNIC, NTN, and PSEB numbers from the DB and scrubs both regex patterns (Pakistani CNICs, `PK` IBANs, `+92`/`03xx` phones, emails, NTNs, 12–19 digit account numbers) and user-specific tokens (before persisting `CopilotSession.title`, user `CopilotMessage`, or outbound prompt).
2. **Deterministic Scope & Injection Guard (`scope_guard.py`):** Blocks corporate §4C taxes, sales tax/GST, customs/FED, foreign taxes, and prompt-injection/key-exfiltration attempts locally before any retrieval or LLM call (`1.0` out-of-scope refusal on benchmark traps).
3. **Hybrid RRF Retrieval (`retriever.py`):** Fuses `BM25Okapi` + `fastembed` (`BAAI/bge-small-en-v1.5`) cosine similarity + statutory section-anchor boost over `189` footnote-stripped chunks (`51` sections) (`Recall@5 = 1.0`, `plain_english_recall_at_5 = 1.0`, `MRR@5 = 0.9413`).
4. **Fail-Closed Outbound Assertion & `store=False` LLM:** Re-runs `redact_pii` across the assembled prompt and calls `assert_no_raw_pii()` (raises `PIILeakPreventedError` if any PII survives). Only sanitized text reaches Gemini Developer API (`gemini-3.5-flash-lite`, Interactions API `store=False`, `thinking_level="low"`). When `GEMINI_API_KEY` is unset, `ExtractiveGroundedSynthesizer` responds locally (`PII Leak Count = 0`).
5. **Post-Generation Citation Verifier (`citation_verifier.py`):** Strips any bracketed tag `[§...]` not present in the retrieved top-k chunks (`Citation Precision = 1.0`).

---

## 9. How are Vault files, DB PII, audit logs, and export bundles secured against tampering?

**Answer:**
- **Authentication & Isolation:** Passwords hashed with `argon2-cffi`; HS256 JWT access/refresh tokens; every endpoint filters strictly by `current_user.id` (cross-tenant access returns `404`/`403`, verified by `pytest`).
- **AES-256-GCM with AAD:** `crypto.py` binds context AAD to both DB PII columns (`user:{user_id}:{field}`, `profile:{user_id}:{year}:pseb_number`) and encrypted Vault blobs (`doc:{user_id}:{doc_id}` in [`vault.py`](../backend/app/doc_ai/vault.py)) with random 96-bit nonces (`v1:...`), preventing ciphertext transplanting across users or fields.
- **SHA-256 Hash-Chained Audit Log:** [`audit_chain.py`](../backend/app/security/audit_chain.py) serializes appends with `threading.Lock`, computing canonical `payload_sha256` and chaining `seq_no|...|prev_hash` from `GENESIS`. Any modified or deleted DB row immediately breaks `verify_audit_chain()` (`/api/v1/security/audit-log/verify`).
- **Export Bundle Safety:** [`packager.py`](../backend/app/exports/packager.py) neutralizes CSV formula injection (`=`, `+`, `-`, `@`, `\t`, `\r`), validates ZIP member paths against `../../` ZIP-Slip traversal, verifies Vault blob SHA-256 integrity fail-closed, and validates `manifest.json` file digests against the DB-stored `manifest_sha256`.

---

## 10. How do the Web Command Center and Android Companion stay synchronized in real time?

**Answer:**
- Both clients talk to the same FastAPI REST backend (`POST /api/v1/documents/upload`, `GET /api/v1/tax/summary`, `DELETE /api/v1/documents/{id}`, `PATCH /api/v1/transactions/{id}`).
- `assemble_tax_input` in [`backend/app/exports/packager.py`](../backend/app/exports/packager.py) takes the latest persisted baseline `TaxComputation` snapshot and overlays **incremental pure-`Decimal` deltas from any post-snapshot `Transaction` rows** (`tx.created_at > snapshot_computed_at`), including extracted `wht_amount_pkr` and credits/expenses.
- Deleting a Vault document runs inside one SQLAlchemy transaction (`delete_document` in `documents.py`), clearing `linked_prc_doc_id` references, deleting transactions created by that document (`source_doc_id`), and deleting the encrypted vault blob — so both Web and Android immediately roll back to exact baseline tax numbers.

---

## 11. What are TaxPilot's honest current limitations and path to production?

**Answer:**
1. **Synthetic ML Training Data:** Real private Pakistani bank ledgers and FBR audit labels are not public; models are validated on domain-authentic synthetic + 100%-entity-disjoint OOD stress suites, requiring anonymized production feedback fine-tuning before commercial launch.
2. **Single-Node SQLite WAL Default:** Built with SQLAlchemy 2.0 + Alembic + PostgreSQL compatibility (`session.py`, `alembic/env.py` `render_as_batch`), but default local/Docker deployment uses SQLite WAL (`PRAGMA journal_mode=WAL`) and environment-supplied `TAXPILOT_MASTER_KEY` rather than cloud KMS/HSM rotation.
3. **No Unofficial FBR IRIS Scraping/Auto-Filing:** TaxPilot deliberately outputs audited IRIS form-code schedules, ReportLab PDFs, and SHA-256 evidence ZIPs for taxpayer review/upload rather than automating FBR IRIS credentials or bypassing portal controls.
4. **Income Tax v1 Scope Boundary:** Covers FBR Federal Income Tax Ordinance 2001 & Finance Act 2026 for individuals, freelancers/exporters (§154A), creators (§154B), and sole proprietors — corporate (§4C), provincial sales taxes (SRB/PRA/KPRA/BRA), and customs are intentionally out of scope.

---

## 12. 5-Minute Live Demo Script

1. **0:00–1:00 — Problem & Deterministic TY2026 vs TY2027 Engine (Web — Ayesha & Hamza):**
   - Launch Ayesha (`ayesha.salaried@taxpilot.pk`) on Web (`http://localhost:3000`); toggle `TY2026` vs `TY2027` to show Finance Act 2026 abolishing her `9%` §4AB surcharge and updating to 8 slabs + §61/§63 credits, then inspect **Audit Trace**.
2. **1:00–2:15 — Cross-Device Live Sync: Android Scan -> Web Command Center (Hamza):**
   - Open TaxPilot on `Pixel_6` Android AVD as `hamza.freelancer@taxpilot.pk` (`PKR 85,000` tax / `PKR 117,400` WHT / `PKR 32,400` refundable).
   - Scan/upload a Nayatel telecom WHT bill (`PKR 1,500` WHT u/s 236) -> RapidOCR parses & posts `TELECOM_BILL`; Android Status updates live to `PKR 33,900` refundable.
   - Switch to Web Vault & Overview -> refresh/navigate to see the uploaded encrypted document and identical `PKR 33,900` refundable figure immediately.
3. **2:15–3:30 — §116 Anti-Plug Wealth Solver, 6-Scenario Optimizer & ML/OOD Lab:**
   - Show Hamza's §116 reconciliation at `PKR 0.00` discrepancy + bank-inferred expense floor guard, plus the 6-scenario What-If savings chart (`PSEB`, `VPS §63`, `Donation §61`).
   - Show Bilal (`bilal.mixed@taxpilot.pk`) Compliance & Risk view surfacing his `SBP 9471` home-remittance warning and ML vs OOD Macro-F1 (`0.9406` vs `0.5460`).
4. **3:30–4:30 — Fail-Closed PII Redaction & Grounded Gemini Legal Copilot:**
   - Submit a query containing a real-format CNIC (`35202-1234567-1`) on §154A IT exports. Point out `[REDACTED_CNIC]`, PII Scrub Counter, clickable `[§154A]` citation drawer, and an out-of-scope refusal test.
5. **4:30–5:00 — Byte-for-Byte Export Pack & Hash-Chain Tamper Audit:**
   - In **Exports & Audit**, generate the IRIS ZIP bundle, click **Verify ZIP** (`VALID`), and click **Verify Hash Chain** (`VALID` across sequential `GENESIS` SHA-256 chain).
