# TaxPilot — AI/ML Data, Modeling & Evaluation Plan

## 1. Synthetic + Separated OOD Data Architecture

Because real private Pakistani bank statements are unavailable, TaxPilot avoids single-generator leakage by keeping two strictly independent generators:

1. **In-Distribution Generator (`ml/data_gen/pakistan_profiles.py`):**
   - 400 longitudinal Pakistani taxpayer profiles across TY2025, TY2026, TY2027 (~40,000 transactions).
   - Socio-economic tiers in `PKR`: Salaried professionals (PKR 80k–850k/mo), IT/ITeS freelancers (USD 600–8,000/mo via Payoneer, Wise, Upwork, Fiverr, Deel), content creators (YouTube AdSense, Meta payouts), and solo businesses/consultants.
   - Local entities: HBL, Meezan, UBL, Bank Alfalah, MCB, SCB PK, SadaPay, NayaPay, JazzCash, EasyPaisa; LESCO, K-Electric, IESCO, SNGPL, SSGC, PTCL, StormFiber, Nayatel, Jazz, Zong; Shaukat Khanum, Edhi, Saylani, SIUT, Akhuwat; Al-Meezan VPS, NBP Funds.
   - Realistic seasonal patterns (Eid/Ramadan outflow spikes, annual bonuses, USD/PKR fluctuations, quarterly retainers).

2. **Out-of-Distribution Stress-Test Generator (`ml/data_gen/ood_stress_gen.py`):**
   - 5,000 held-out test transactions generated with **unseen bank narration formats**, unseen merchants, Roman-Urdu phrasing (`tankhwah`, `bijli bill`, `kiraya`, `chanda`, `zakat`, `bheja`), truncation (`PAYONR*REM 9186`), and OCR noise (`0/O`, `1/I`, `5/S`).
   - Never touched during training or model selection; evaluated strictly at the end and displayed alongside ID metrics in the UI.

---

## 2. ML Models, Targets & Pass Gates

### Engine 1 — Transaction Tax-Category Classifier (12 Classes)
- **Classes:** `SALARY`, `IT_EXPORT_FX_154A`, `CREATOR_INCOME_154B`, `LOCAL_SERVICE_153`, `PROFIT_ON_DEBT_151`, `BUSINESS_EXPENSE`, `PERSONAL_LIVING_EXPENSE`, `UTILITY_BILL_235`, `TELECOM_BILL_236`, `CASH_WITHDRAWAL_231AB`, `CHARITABLE_DONATION_61`, `VPS_PENSION_63`.
- **Benchmarked Candidates (trained on Google Colab Pro):**
  1. Rule / keyword regex baseline
  2. Word+Char TF-IDF + Logistic Regression
  3. TF-IDF + engineered tabular features (`log_amount`, `direction`, `day_of_month`, `is_fx`, `amount_mod_1000`, `channel`) + LightGBM
  4. Fine-tuned multilingual transformer (`distilbert-base-multilingual-cased` -> ONNX INT8)
- **Metrics:** Macro-F1, Weighted-F1, per-class P/R/F1, 12×12 confusion matrix, ECE calibration — reported separately for **ID test** and **OOD test**.
- **Pass Gate:** Winner beats keyword baseline by **≥ +10% Macro-F1 on OOD** and hits **≥ 0.85 Macro-F1 on OOD**, with <15 ms/tx CPU inference latency.

### Engine 2 — Year-End Tax & Slab-Jump Forecaster
- **Method:** Monthly inflow time-series modeling comparing Seasonal Naive, Ridge Regression with calendar/trend features, and Quantile Gradient Boosting / conformal residual intervals (`P10`, `P50`, `P90`). Forecasted annual inflows route into the **deterministic FBR engine** to project year-end tax and slab-jump distance.
- **Metrics (Backtested on TY2026 at Month 5 & Month 8 cutoffs):** Income & tax MAPE/sMAPE, 80%/95% empirical coverage, Slab-Jump Warning Precision/Recall.
- **Pass Gate:** Beats naive annualization MAPE and achieves empirical interval coverage within ±8% of nominal.

### Engine 3 — Audit-Risk & Compliance Anomaly Scorer
- **Method:** Hybrid **Unsupervised `IsolationForest` + peer-segment Robust Z-Scores** on 10 financial ratios (expense ratio, cash ratio, §116 gap %, WHT ratio, inflow CV, FX share) + **10 Deterministic Statutory Red-Flag Rules** (missing PRC for §154A, SBP code `9471` trap, expired PSEB, §154B misrouted as FTR, §116 bank-expense-floor breach, §165AB >100M alert).
- **Evaluation:** Tested on **500 clean + 150 injected labeled anomaly scenarios** (clearly disclosed as Anomaly & Compliance Risk Score, never claiming FBR audit outcome ground truth).
- **Pass Gate:** **ROC-AUC ≥ 0.90**, **PR-AUC ≥ 0.85**, **100% recall on statutory red flags**.

### Engine 4 — Grounded Legal Tax Copilot (Hybrid RAG)
- **Corpus:** ~150 structured chunks parsed directly from `ITO2001_2026.pdf` and `FinanceAct2026.pdf`.
- **Retrieval:** `rank-bm25` + `fastembed` (`BAAI/bge-small-en-v1.5`) fused with Reciprocal Rank Fusion (RRF).
- **Synthesis:** PII-redacted `gemini-3.5-flash-lite` (`store=False`, `thinking_level="low"`) + deterministic post-generation citation verifier.
- **Benchmark (30 curated questions incl. 5 out-of-scope traps):** **Recall@5 ≥ 0.90**, **Citation Precision = 100%**, **100% refusal on out-of-scope questions**, **0% PII leakage**.
