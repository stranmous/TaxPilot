# TaxPilot — Product Requirements Document (PRD)

**Jurisdiction & Currency:** Pakistan (Federal Board of Revenue — FBR), `PKR`  
**Supported Tax Years (v1):** `TY2026` (Jul 2025 – Jun 2026, Finance Act 2025) & `TY2027` (Jul 2026 – Jun 2027, Finance Act 2026)  
**Deliverables:** Web Command Center (Next.js) + Android Companion App (Expo React Native) + FastAPI & AI/ML Backend

---

## 1. Product Vision & Commercial Wedge

**TaxPilot** is an AI-powered year-round Pakistan tax intelligence, evidence management, and filing-preparation platform.

- **Market Position:** FBR's free **Tax Asaan** app handles simple salaried filing and *Maloomat*, while consultant-led platforms (Befiler, PakFiler, EasyFiling) focus on once-a-year manual filing. TaxPilot owns the **continuous pre-filing intelligence layer**: automated Pakistani bank/wallet transaction classification, independent §116 wealth-gap detection, §154A PRC & SBP purpose-code compliance protection, June 30 slab-jump forecasting, and one-click IRIS-mapped filing & evidence packs.
- **Statutory Legal Boundary (§223 ITO 2001):** TaxPilot is strictly a **taxpayer self-preparation and compliance automation tool**. It does not represent taxpayers before FBR or perform live portal scraping/auto-submission on IRIS/PRAL.

---

## 2. Target Taxpayer Segments (v1)

| Segment | UX Priority | Core Workflows |
|---|---|---|
| **Freelancers & IT/ITeS Exporters** | **Primary Flagship UX** | §154A `0.25%` PSEB vs `1.0%` non-PSEB FTR routing; §154A(2) compliance checklist & §154A(3) annual opt-out simulator; PRC verification & SBP purpose-code (`9186`/`9185` vs `9471` Home Remittance trap) detection; §154B social-media creator `5%`/`10%` minimum-tax split; Payoneer/Upwork/Fiverr/Wise bank narration classification; §116 reconciliation |
| **Salaried Individuals** | **Full Engine + Clean UI** | >75% salary threshold classification; TY2026 (6 slabs + 9% surcharge >10M) & TY2027 (8 slabs, 0% surcharge) computation; salary slip local OCR + arithmetic validation; §149 payroll WHT tracking; §61/§63 credit optimization; adjustable §236/§236Y WHT recovery |
| **Solo Business / Mixed-Income** | **Full Engine + Clean UI** | Non-salaried slabs (`0–45%` + 10% surcharge >10M); §153(1)(b) local services (`15%` independent professionals incl. software developers / `14%` other) minimum-tax floor; §7B/§151 profit on debt (`20%` bank / `15%` other; Final ≤5M, Minimum >5M); §147 quarterly advance tax schedule (`15 Sep, 15 Dec, 15 Mar, 15 Jun`) |

---

## 3. Core Functional Modules & Acceptance Criteria

### M1. Deterministic FBR Tax Engine & §116 Wealth Reconciliation Solver
- Pure `Decimal` PKR math; **zero LLM calls in tax calculations**.
- Versioned rule packs (`TY2026` FA2025 & `TY2027` FA2026) covering progressive slabs, §4AB surcharges, FTR segregation (§154A, §7B ≤5M, non-resident §154B), Minimum Tax floors (resident §154B, §153, §151 >5M, §235 ≤360k), Adjustable credits (§149, §231AB, §235 >30k/mo, §236, §236Y, §147), Tenth Schedule non-ATL multipliers & Rule 10 exemptions, and §61/§63 statutory credits (`(A/B)*C`).
- **§116 Anti-Plug Wealth Solver:** Reconciles `Opening Net Wealth + Inflows − Outflows − Tax Paid == Closing Net Wealth` and compares declared personal expenses (`7089`) against an independent bank-inferred expense floor to catch lifestyle under-declaration / balancing plugs.
- **What-If Simulator:** 6 deterministic optimization scenarios returning exact PKR deltas in <100 ms.

### M2. Local Document AI & Encrypted Evidence Vault
- Supports CSV bank statements (HBL, Meezan, UBL, Alfalah, NayaPay, SadaPay, Payoneer) and PDFs/photos (PRCs, salary slips, LESCO/KE/SNGPL/PTCL/mobile WHT bills, expense/donation/VPS receipts).
- **Local CPU OCR (`pymupdf` + `rapidocr-onnxruntime`)** — raw images never leave our backend.
- Computes per-field confidence scores, exact SHA-256 + fuzzy duplicate detection, and arithmetic consistency validation (e.g., `gross - deductions == net`, `rate * amount == wht`).

### M3. Genuine ML & Predictive Analytics
1. **Transaction Tax-Category Classifier (12 classes):** Trained on Colab Pro across realistic Pakistan socio-economic profiles; evaluated on both In-Distribution and strictly separated Out-of-Distribution (OOD) test splits with live metrics UI.
2. **Year-End Tax & Slab-Jump Forecaster:** Projects YTD inflows to June 30 with P10/P50/P90 uncertainty bands routed through the deterministic FBR engine, flagging imminent slab jumps and monthly tax-reserve targets.
3. **Audit-Risk & Anomaly Scorer:** Hybrid unsupervised `IsolationForest` + peer robust z-scores + 10 deterministic statutory red-flag checks with explainable factor attributions (evaluated on planted labeled anomalies; never mislabeled as FBR audit outcome prediction).

### M4. Grounded Legal Tax Copilot (RAG)
- Hybrid retrieval (`rank-bm25` + local `fastembed` ONNX embeddings fused with RRF) over chunked statutory text from `ITO2001_2026.pdf` and `FinanceAct2026.pdf`.
- Mandatory **PII Redaction Gate** scrubs CNIC, IBAN, account numbers, phones, emails, NTN, and user name before calling `gemini-3.5-flash-lite` (`store=False`).
- Post-generation citation verifier enforces real section citations `[§...]` and refuses out-of-scope queries (corporate tax, GST/PST, customs).

### M5. Compliance Monitoring & Filing-Ready IRIS Pack
- Data-driven compliance calendar (Sep 30 return/wealth deadline, §147 quarterly dates, PSEB renewal, unmatched remittances, SBP `9471` purpose-code trap, §182A Rs 25,000 ATL surcharge risk).
- One-click ZIP export containing: IRIS-code-aligned Return Summary (PDF + JSON), §116 Wealth Reconciliation Report (PDF + CSV), and SHA-256 Evidence Manifest covering every encrypted vault artifact.

### M6. Security & Privacy by Design
- Argon2id password hashing + JWT access/refresh tokens + strict tenant ownership checks.
- Field-level `AES-256-GCM` encryption for CNIC, NTN, PSEB#, and full name + encrypted vault blobs.
- Append-only SHA-256 hash-chained audit log with live tamper verification.

---

## 4. Explicit Non-Goals (v1)
- Private-Limited / corporate taxation.
- Federal/Provincial Sales Tax (GST, SRB, PRA, KPRA, BRA) calculation (only yes/no compliance flag input for §154A(2)(c)).
- Customs duties, live FBR IRIS/PRAL submission or scraping, iOS build, live payment gateway billing.
