# TaxPilot — System & Security Architecture

## 1. Selected Stack (Option A)

| Layer | Technology | Rationale |
|---|---|---|
| **Backend & AI Runtime** | Python 3.12 (`uv`), FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2 | Single Python runtime for deterministic Decimal tax math, local CPU OCR, ML inference, RAG, and ReportLab PDF generation; SQLite WAL locally, PostgreSQL-compatible schema for deployment. |
| **Document AI** | `pymupdf` + `rapidocr-onnxruntime` | Pure CPU ONNX OCR + native PDF text/table extraction on Windows without system Tesseract installation. |
| **ML & RAG** | `scikit-learn`, `lightgbm`, `onnxruntime`, `rank-bm25`, `fastembed`, `google-genai` (`gemini-3.5-flash-lite`) | Fast local CPU inference (<1 ms/tx) after Colab Pro training; Gemini Developer API (`gemini-3.5-flash-lite`, Interactions API `store=False`) called only on PII-redacted text, with offline extractive fallback when `GEMINI_API_KEY` is unset. |
| **Web Command Center** | Next.js 15 (App Router), TypeScript, Tailwind CSS, Recharts | Typed fintech command center sharing API contracts with mobile. |
| **Android Companion** | Expo React Native (TypeScript), native Android build (`expo run:android` on `Pixel_6` AVD) | Native camera (`expo-camera`), document picker, `expo-secure-store`, local notifications (`expo-notifications`), connecting to host via `adb reverse tcp:8000 tcp:8000`. |

---

## 2. System Component & Privacy Boundary Diagram

```mermaid
flowchart TB
    subgraph Clients["Client Applications (TypeScript)"]
        Web["Web Command Center\nNext.js 15 + Tailwind + Recharts\n(localhost:3000)"]
        Android["Android Companion App\nExpo Native APK on Pixel_6 AVD\nCamera, WHT Scanner, Alerts, Copilot"]
    end

    subgraph Backend["FastAPI Core Backend (Python 3.12 via uv, localhost:8000)"]
        Auth["Auth & Tenant Guard\nArgon2id + JWT"]
        TaxEng["Deterministic FBR Tax Engine\nTY2026 & TY2027 Decimal Rules\n+ §116 Wealth Solver + Simulator"]
        DocAI["Local Document AI\nPyMuPDF + RapidOCR (CPU)\nParsers + Arithmetic & Dup Checks"]
        ML["Local ML Inference\nTx Classifier + Forecaster\n+ Anomaly Risk Scorer"]
        RAG["Legal RAG Engine\nBM25 + fastembed RRF\n(ITO 2001 + FA2026 Corpus)"]
        PIIGate["Mandatory PII Redaction Gate\nCNIC / IBAN / Phone / Email / Name"]
        Export["IRIS Pack & PDF Builder\nReportLab PDF + JSON/CSV\n+ SHA-256 Manifest ZIP"]
        Audit["Tamper-Evident Audit Log\nSHA-256 Hash Chain"]
    end

    subgraph Storage["Encrypted Local Storage"]
        DB[("SQLite WAL / PostgreSQL\nAES-256-GCM PII Columns")]
        Vault[("Encrypted Evidence Vault\nAES-256-GCM Blobs + SHA-256")]
        Models[("ML Artifacts & Eval JSON\nTrained on Colab Pro")]
    end

    ExtLLM["Gemini Developer API\ngemini-3.5-flash-lite (store=False)\nRedacted Text ONLY"]

    Web -->|REST JSON / Multipart| Auth
    Android -->|adb reverse :8000| Auth
    Auth --> TaxEng & DocAI & ML & RAG & Export
    DocAI --> Vault
    DocAI -.->|Low-conf text ONLY| PIIGate
    RAG --> PIIGate
    PIIGate -->|Redacted Prompt Only| ExtLLM
    TaxEng & DocAI & ML & Export --> DB
    ML --> Models
    Auth & TaxEng & DocAI & PIIGate & Export --> Audit --> DB
```

---

## 3. Relational Data Schema (12 Tables)

1. `users`: `id`, `email`, `password_hash`, `full_name_enc`, `cnic_enc`, `ntn_enc`, `created_at`
2. `tax_profiles`: `id`, `user_id`, `tax_year`, `taxpayer_segment`, `is_atl_filer`, `is_pseb_registered`, `pseb_number_enc`, `pseb_expiry_date`, `sales_tax_compliant_flag`, `opt_out_154a_ftr`, `is_resident`, `prior_year_assessed_tax`, `prior_year_non_salary_income`, `opening_wealth_pkr`
3. `documents`: `id`, `user_id`, `tax_year`, `doc_type`, `original_filename`, `mime_type`, `sha256_hash`, `encrypted_blob_path`, `ocr_status`, `overall_confidence`, `extracted_json`, `arithmetic_valid`, `arithmetic_issues_json`, `is_duplicate_of`, `created_at`
4. `transactions`: `id`, `user_id`, `tax_year`, `source_doc_id`, `tx_date`, `bank_or_wallet`, `raw_narration`, `amount_pkr`, `direction`, `predicted_category`, `prediction_confidence`, `user_confirmed_category`, `tax_section`, `wht_amount_pkr`, `sbp_purpose_code`, `linked_prc_doc_id`, `created_at`
5. `wealth_items`: `id`, `user_id`, `tax_year`, `iris_code`, `item_type`, `label`, `amount_pkr`, `source`, `created_at`
6. `tax_computations`: `id`, `user_id`, `tax_year`, `rule_version`, `input_snapshot_json`, `result_json`, `trace_json`, `computed_at`
7. `compliance_events`: `id`, `user_id`, `tax_year`, `event_type`, `title`, `due_date`, `severity`, `status`, `statutory_ref`, `metadata_json`, `created_at`
8. `risk_assessments`: `id`, `user_id`, `tax_year`, `overall_score`, `ml_anomaly_score`, `rule_risk_score`, `attributions_json`, `computed_at`
9. `copilot_sessions`: `id`, `user_id`, `tax_year`, `title`, `created_at`
10. `copilot_messages`: `id`, `session_id`, `role`, `content`, `citations_json`, `pii_redactions_count`, `created_at`
11. `export_bundles`: `id`, `user_id`, `tax_year`, `zip_path`, `manifest_sha256`, `iris_version_tag`, `created_at`
12. `audit_logs`: `id`, `seq_no`, `timestamp`, `user_id`, `action`, `resource_type`, `resource_id`, `payload_sha256`, `prev_hash`, `entry_hash`

---

## 4. Security Controls

1. **Encryption at Rest (`AES-256-GCM`):** 32-byte `TAXPILOT_MASTER_KEY` encrypts CNIC, NTN, PSEB#, and full name in the database, plus every raw uploaded file in `vault/` using unique 96-bit random nonces (`v1:<base64url>`).
2. **Authentication & Tenant Isolation:** Argon2id password hashing (`argon2-cffi`), short-lived HS256 JWT access tokens (60 min) + refresh tokens (7 days). Every domain query filters strictly by `current_user.id`.
3. **Mandatory PII Redaction Gate:** Regex + token scrubber runs before any `gemini-3.5-flash-lite` Interactions API request (`store=False`), replacing CNICs, IBANs, 10–19 digit account numbers, `+92`/`03xx` phone numbers, emails, NTNs, PSEB numbers, and the logged-in user's name. Raw document images are never sent externally.
4. **Tamper-Evident Hash-Chained Audit Log:** Sequential `seq_no` + `prev_hash` + `SHA-256` `entry_hash` across canonical payload digests. `GET /api/v1/security/audit-log/verify` replays the entire chain from `GENESIS` and catches any altered or missing entry.
