# TaxPilot — AI-Powered Pakistan Tax Management & Automation System

TaxPilot is a full-stack Pakistan FBR tax intelligence, encrypted evidence vault, ML forecasting/anomaly, and grounded legal copilot platform built for **Tax Year 2026** (Finance Act, 2025) and **Tax Year 2027** (Finance Act, 2026).

It enforces a strict boundary between **probabilistic AI** (OCR extraction, transaction classification, year-end forecasting, anomaly scoring, RAG retrieval) and **deterministic statutory accounting**: **zero LLMs ever perform rupee tax arithmetic**. Every slab, surcharge, WHT adjustment, §116 reconciliation, and IRIS form line is computed in pure Python `Decimal` (`ROUND_HALF_UP`).

---

## Core Capabilities

- **Versioned FBR Statutory Engine (`backend/app/tax_engine/`)**:
  - `TY2026` (`FBR-TY2026-FA2025-v1`) & `TY2027` (`FBR-TY2027-FA2026-v1`) rulesets: salaried & non-salaried progressive slabs, §4AB high-earner surcharge (9% -> 0% salaried in TY2027; 10% non-salaried), §154A IT/ITeS exports (`0.25%` PSEB / `1.0%` non-PSEB FTR), §154B Finance Act 2026 creator tax (`5%` ATL / `10%` non-ATL minimum/final), §153(1)(b) local services, §7B/§151 profit on debt, §231AB cash withdrawal, §235 electricity, §236 telecom, §236Y foreign card, Tenth Schedule non-ATL, §61/§63 credits, §147 advance tax, §182A ATL surcharge (Rs 1,000 TY2026 / Rs 25,000 TY2027).
  - **§116 Anti-Plug Wealth Solver (`wealth_solver.py`)**: reconciles net wealth change (`closing - opening`) against inflows (IRIS `7049`) and outflows (`7089` personal + tax + other) while stress-testing declared personal expenses against bank-inferred living/utility outflow floors.
  - **6-Scenario What-If Simulator & IRIS Mapper**: evaluates PSEB registration, VPS §63 & charity §61 credits, §154A opt-out vs FTR, ATL vs non-ATL, and business expense substantiation; maps all figures to official FBR IRIS field codes (`1000`–`920000`, `7001`–`7099`).
- **ML Inference Engines (`ml/`, `backend/app/ml/`)**:
  - **12-Class Transaction Classifier** (`Direction-Conditioned TF-IDF + Tabular + LogisticRegression`), trained on Google Colab Pro with 100% unseen OOD entity stress testing.
  - **Year-End Conformal Forecaster** (Segment-seasonal trend + Ridge + 5-fold split-conformal prediction intervals `P025`/`P10`/`P50`/`P90`/`P975`) routed into the deterministic FBR engine for slab-jump warnings and monthly reserve planning.
  - **Hybrid Anomaly & Statutory Risk Scorer** (`IsolationForest` on peer-segment robust Z-scores + 10 deterministic FBR statutory red-flag triggers).
- **Local Document AI & Encrypted Evidence Vault (`backend/app/doc_ai/`)**:
  - Local CPU OCR via `pymupdf` (native text + scanned PDF rasterization) + `rapidocr-onnxruntime` + 12-bank/wallet Pakistani CSV parser (`Meezan Bank`, `HBL`, `UBL`, `Bank Alfalah`, `MCB`, `Standard Chartered PK`, `Faysal Bank`, `SadaPay`, `NayaPay`, `JazzCash`, `EasyPaisa`, `Payoneer`).
  - Automatic running-balance & receipt arithmetic validation, SBP `9471` home-remittance trap warning vs `9186` IT export realization, exact SHA-256 + fuzzy duplicate checks, `Image.MAX_IMAGE_PIXELS` & CSV 5,000-row DoS guards, and `AES-256-GCM` AAD-bound blob encryption.
- **Grounded Legal RAG Copilot (`backend/app/copilot/`)**:
  - Hybrid `rank-bm25` + `fastembed` (`BAAI/bge-small-en-v1.5`) Reciprocal Rank Fusion over `189` footnote-stripped chunks across `51` ITO 2001 & Finance Act 2026 sections/schedules.
  - Mandatory fail-closed **PII Redaction Gate** (`CNIC`, `IBAN`, `Phone`, `Email`, `NTN`, `PSEB#`, bank account, logged-in user tokens) before calling Gemini Developer API (`gemini-3.5-flash-lite`, Interactions API `store=False`, with offline extractive fallback when `GEMINI_API_KEY` is unset) + post-generation citation verifier & out-of-scope/prompt-injection guard.
- **Compliance Monitor, Exports & Synchronized Clients**:
  - 11-trigger compliance calendar (`calendar_engine.py`), ReportLab A4 IRIS & §116 PDFs (`pdf_builder.py`), and byte-for-byte verifiable SHA-256 Evidence Manifest ZIP exports (`packager.py`).
  - **Web Command Center (`web/`)**: Next.js 15 + TypeScript + Tailwind v4 + Recharts (editorial light-mode multi-viewport UI).
  - **Android Companion (`mobile/`)**: Expo SDK 58 / React Native native Android app (`expo-camera`, `expo-document-picker`, `expo-secure-store`, `expo-notifications`, `expo-haptics`) sharing live state with Web.

---

## System & Privacy Architecture

```mermaid
flowchart TB
    subgraph Clients["Client Applications (TypeScript)"]
        Web["Web Command Center\nNext.js 15 + Tailwind v4 + Recharts\n(localhost:3000)"]
        Android["Android Companion App\nExpo Native Android on Pixel_6 AVD\nCamera, WHT Scanner, Alerts, Copilot"]
    end

    subgraph Backend["FastAPI Core Backend (Python 3.12 via uv, localhost:8000)"]
        Auth["Auth & Tenant Guard\nArgon2id + HS256 JWT"]
        TaxEng["Deterministic FBR Engine\nPure Decimal TY2026 & TY2027\n+ Sec 116 Solver + Simulator"]
        DocAI["Local Document AI (CPU)\nPyMuPDF + RapidOCR + 12-Bank CSV\nArithmetic, Duplicates & SBP 9471"]
        ML["Local ML Runtime\nLogReg Classifier + Conformal\n+ Hybrid IsolationForest"]
        RAG["Legal RAG Engine\nBM25 + fastembed RRF\n(189 Chunks / 51 Sections)"]
        PIIGate["Fail-Closed PII Redaction Gate\nCNIC / IBAN / Phone / Email / Name"]
        Export["IRIS Pack & PDF Builder\nReportLab PDF + CSV + SHA-256 ZIP"]
        Audit["Tamper-Evident Audit Log\nSHA-256 Hash Chain"]
    end

    subgraph Storage["Encrypted Local Storage"]
        DB[("SQLite WAL / PostgreSQL\nAES-256-GCM AAD PII Columns")]
        Vault[("Encrypted Evidence Vault\nAES-256-GCM AAD Blobs")]
        Models[("ML Artifacts & Reports\nml/eval_reports/*.json")]
    end

    ExtLLM["Gemini Developer API\ngemini-3.5-flash-lite (store=False)\nRedacted Prompt ONLY"]

    Web -->|REST JSON / Multipart| Auth
    Android -->|adb reverse tcp:8000| Auth
    Auth --> TaxEng & DocAI & ML & RAG & Export
    DocAI --> Vault
    RAG --> PIIGate
    PIIGate -->|Fail-closed check| ExtLLM
    TaxEng & DocAI & ML & Export --> DB
    ML --> Models
    Auth & TaxEng & DocAI & PIIGate & Export --> Audit --> DB
```

---

## Quickstart

### Option A — Docker Compose (Recommended Full Web Stack)

> **Prerequisites:** Docker Engine + Docker Compose v2+. Optional: create `backend/.env` from `backend/.env.example` with your `GEMINI_API_KEY` (leave unset for offline extractive RAG fallback).

```powershell
# From repository root
docker compose up --build -d
```

> **Slow PyPI CDN tip:** `backend/Dockerfile` accepts an optional `UV_DEFAULT_INDEX` build argument (defaults to `https://pypi.org/simple`). If PyPI throttles on your network, pass `UV_DEFAULT_INDEX=https://mirrors.aliyun.com/pypi/simple` before `docker compose up --build -d`.

- **Web Command Center:** `http://localhost:3000`
- **Backend API & Swagger Docs:** `http://localhost:8000/api/v1/health` · `http://localhost:8000/docs`
- On startup, [`backend/docker_entrypoint.py`](backend/docker_entrypoint.py) automatically runs `alembic upgrade head`, idempotently seeds the 3 demo personas into persistent volume `taxpilot_data`, and serves Uvicorn.
- Tear down & reset data volume: `docker compose down -v`

### Option B — Local Development (`backend` + `web` + `mobile`)

#### 1. Backend (`Python 3.12` + `uv`)
```powershell
cd backend
Copy-Item .env.example .env   # Optional: set GEMINI_API_KEY for live Gemini synthesis
uv sync --frozen
uv run alembic upgrade head
uv run python -m app.db.seed_demo
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

#### 2. Web Command Center (`Node 22+` + `pnpm`)
```powershell
cd web
pnpm install --frozen-lockfile
pnpm dev   # or: pnpm build; pnpm start
```

#### 3. Android Companion (`mobile/` on `Pixel_6` AVD or USB Android device)
> **Windows build note:** Requires **JDK 17** (`JAVA_HOME` pointing to JDK 17) and Android NDK CMake `4.1.2` (pinned in [`mobile/plugins/withLocalDevNetworkSecurity.js`](mobile/plugins/withLocalDevNetworkSecurity.js) to prevent Windows Ninja 260-char path errors).

```powershell
cd mobile
pnpm install   # or npm install
# Forward host FastAPI (8000) & Metro (8081) into emulator/device
adb reverse tcp:8000 tcp:8000
adb reverse tcp:8081 tcp:8081

$env:JAVA_HOME = "C:\Program Files\Microsoft\jdk-17.0.18.8-hotspot"
cd android
.\gradlew.bat assembleDebug -PreactNativeArchitectures=x86_64
.\gradlew.bat --stop
cd ..
adb install -r android/app/build/outputs/apk/debug/app-debug.apk
npx expo start --dev-client --port 8081 --localhost
```

#### 4. Android Release APK Download (GitHub Releases)
- A standalone release APK (`TaxPilot-v1.0.0-android.apk`, compiled with the embedded production Hermes JS bundle) is distributed via **GitHub Releases** rather than committed directly into Git.
- Download `TaxPilot-v1.0.0-android.apk` from the repository's **Releases** page, enable *"Install unknown apps"* on Android if prompted, and install it directly on your device.
- **Works Offline Out-of-the-Box:** Tapping any Demo Account (**Hamza Tariq**, **Ayesha Noor**, **Bilal Qureshi**) or creating a local account runs directly on-device with no PC/backend required—supporting live `TY2026`/`TY2027` tax recalculations, Section 116 reconciliation, bank `.csv` parsing, e-PRC linking, compliance deadlines + Android notifications, and offline ITO 2001 statutory search.
- **Optional Live Sync:** On the Sign-In screen (or inside **Switch Account**), expand **Server Address** to connect your live TaxPilot backend for full image/PDF OCR and Gemini AI synthesis.
- **Security Guarantee:** `.env` files, local databases (`taxpilot.db`), Vault files, keystores, and `GEMINI_API_KEY` are excluded from both Git and the compiled APK. Gemini API calls run exclusively on your backend server.

---

## Seeded Demo Personas (`Password: DemoPass123!`)

| Persona | Email | Profile & Highlights |
|---|---|---|
| **Hamza Tariq** | `hamza.freelancer@taxpilot.pk` | PSEB-registered IT/Software Exporter (`TY2027` & `TY2026`), Sec `154A` @ `0.25%` FTR with linked Meezan e-PRC (`9186`), LESCO §235 + telecom §236 WHT, §116 reconciled (`PKR 0.00`). Baseline `TY2027`: `PKR 85,000.00` chargeable tax, `PKR 117,400.00` WHT, `PKR 32,400.00` refundable. |
| **Ayesha Noor** | `ayesha.salaried@taxpilot.pk` | Senior Engineering VP (`SALARIED`), `TY2026` 9% §4AB surcharge vs `TY2027` 0% FA 2026 abolition + 8 salaried slabs, §61 SKMCH donation + §63 VPS credits, salary slip PDF OCR. |
| **Bilal Qureshi** | `bilal.mixed@taxpilot.pk` | Mixed consultant & creator (`SOLO_BUSINESS_MIXED`), §153 `15%` + §154B `5%` + §154A non-PSEB `1%`, §147 Q1–Q4 installments, PTCL WHT, and standalone SBP `9471` trap PRC asset in Vault. |

---

## Reproducing ML Training on Colab Pro / Local CPU

1. **Synthetic + OOD Dataset Generation** (`ml/data_gen/`):
   - Generates `600` longitudinal profiles / `75,257` ID transactions (`train: 52,696`, `val: 11,214`, `id_test: 11,347`) + `10,200` monthly trajectories (`pakistan_profiles.py`), `5,000` strictly entity/template-disjoint OOD transactions (`ood_stress_gen.py`), and `650` anomaly benchmark profiles (`anomaly_injector.py`).
2. **Training & Evaluation Notebook (`ml/notebooks/TaxPilot_ML_Training_ColabPro.ipynb`)** or modular local scripts:
   ```powershell
   cd backend
   uv run python -m ml.training.train_classifier
   uv run python -m ml.training.train_forecaster
   uv run python -m ml.training.train_anomaly
   uv run python -m ml.rag.eval_rag
   ```
   Outputs saved directly to `backend/app/ml/artifacts/` (`tx_classifier.joblib`, `forecaster_model.json`, `anomaly_model.joblib`) and `ml/eval_reports/*.json`.

---

## Verified ML & RAG Evaluation Summary

All figures below match [`ml/eval_reports/`](ml/eval_reports) verbatim:

### 1. 12-Class Transaction Classifier (`ml/eval_reports/classifier_metrics.json`)
Dataset: `train=52,696`, `val=11,214`, `id_test=11,347`, `ood_test=5,000` (100% disjoint OOD merchants, Roman-Urdu phrasing & OCR corruptions).

| Model | ID Macro-F1 | ID Acc | ID ECE | OOD Macro-F1 | OOD Acc | OOD ECE | OOD Latency (ms/tx) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `keyword_baseline` | `0.9574` | `0.9643` | — | `0.5460` | `0.5340` | — | `0.0072` |
| **`tfidf_tabular_logreg` (Winner)** | **`0.9983`** | **`0.9984`** | `0.00166` | **`0.9406`** | **`0.9416`** | `0.0660` | **`0.0920`** |
| `tfidf_tabular_lightgbm` | `0.9984` | `0.9986` | `0.00128` | `0.7683` | `0.7678` | `0.15803` | `0.1535` |
| `tfidf_tabular_hybrid_ensemble` | `0.9986` | `0.9987` | `0.00106` | `0.8816` | `0.8794` | `0.03224` | `0.1387` |

- **OOD Macro-F1 Lift over Keyword Baseline:** **`+0.3946`** (`0.9406` vs `0.5460`; gate ≥ `+0.10`, OOD ≥ `0.85`).

### 2. Year-End Split-Conformal Tax Forecaster (`ml/eval_reports/forecaster_metrics.json`)
Evaluated across `90` held-out TY2026 profiles routed into the deterministic FBR engine:

| Cutoff | Model Income MAPE | Naive Income MAPE | Model Tax MAPE | Naive Tax MAPE | 80% Emp. Cov. | 95% Emp. Cov. | Slab-Jump P / R |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Month 5** | `3.02%` | `4.34%` | `4.58%` | `6.85%` | `0.8333` | `0.9889` | `1.0000` / `1.0000` |
| **Month 8** | `1.96%` | `2.84%` | `3.15%` | `4.86%` | `0.7667` | `0.9778` | `0.9630` / `0.9630` |

### 3. Hybrid Anomaly & Statutory Risk Scorer (`ml/eval_reports/anomaly_metrics.json`)
Dataset: `350` fit clean, `150` OOS clean, `150` OOS injected anomalies (`650` total):
- **OOS Hybrid ROC-AUC:** `0.9994` · **OOS Hybrid PR-AUC:** `0.9994`
- **OOS ML-Only ROC-AUC (`IsolationForest`):** `0.9225` · **OOS ML-Only PR-AUC:** `0.9136`
- **Statutory Rule Recall on Injected Violations:** `1.0` (`100%`)
> **Disclaimer:** Evaluated on injected synthetic anomalies (FBR does not publish real taxpayer audit selection labels). Measures statutory compliance risk and statistical feature anomalies, not real FBR audit probability.

### 4. Grounded Legal RAG Copilot (`ml/eval_reports/rag_metrics.json`)
Corpus: `189` chunks covering `51` ITO 2001 & Finance Act 2026 sections/schedules · Benchmark: `30` queries (`25` in-scope [`11` plain-English, `14` section-referenced] + `5` out-of-scope/security traps):
- **Hybrid RRF:** `Recall@5 = 1.0` · `plain_english_recall_at_5 = 1.0` · `MRR@5 = 0.9413` · `Citation Precision = 1.0` · `Out-of-Scope Refusal = 1.0` · `PII Leak Count = 0`
- **Ablations:** BM25 (`Recall@5 = 1.0`, `MRR@5 = 0.98`) · Dense `BAAI/bge-small-en-v1.5` (`Recall@5 = 0.96`, `plain_english_recall_at_5 = 0.9091`, `MRR@5 = 0.96`)

---

## Security & Verification Checks

- **Encryption & Auth:** Argon2id password hashing + HS256 JWT; `AES-256-GCM` with tenant/resource AAD (`user:{id}:{field}`, `doc:{user_id}:{doc_id}`) across DB PII and Vault blobs.
- **Audit Integrity:** Thread-safe SHA-256 hash chain from `GENESIS` verified via `GET /api/v1/security/audit-log/verify`.
- **Tests & Builds:**
  - `cd backend && uv run pytest -v` (`98` unit, statutory, security, Document AI, ML, RAG, compliance & export tests)
  - `cd web && pnpm lint && pnpm build`
  - `cd mobile && npx tsc --noEmit`
