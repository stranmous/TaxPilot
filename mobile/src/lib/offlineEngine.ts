import seedBundleRaw from '../data/offlineSeedBundle.json';
import type { StoredSession } from './api';
import { askCopilotOffline } from './offlineCopilot';
import {
  CATEGORY_TO_TAX_SECTION,
  classifyNarrationOffline,
  detectOfflineDocType,
  parseBankCsvOffline,
} from './offlineCsv';
import {
  type ForecasterModelBundle,
  type FullTaxComputationInput,
  calculateTaxOffline,
  dNum,
  fmt2,
  forecastYearEndTaxOffline,
  q2,
  reconcileWealthOffline,
  recomputeRiskAssessmentOffline,
} from './offlineTaxEngine';
import type {
  ComplianceCalendarResponse,
  ComplianceEventOut,
  CopilotAskResponse,
  CopilotMessageOut,
  CopilotSessionOut,
  DocumentOut,
  LatestRiskAssessmentOut,
  TaxCategory,
  TaxProfileOut,
  TaxSummaryResponse,
  TaxpayerSegment,
  TokenResponse,
  TransactionOut,
  TransactionSummaryOut,
  UserOut,
  WealthSummaryResponse,
} from './types';

export const OFFLINE_TOKEN_PREFIX = 'offline-demo:';
export const OFFLINE_REFRESH_PREFIX = 'offline-refresh:';

export function isOfflineToken(token: string | null | undefined): boolean {
  return Boolean(token && token.startsWith(OFFLINE_TOKEN_PREFIX));
}

export class OfflineApiError extends Error {
  status: number;
  detail: string;
  isNetworkError: boolean;

  constructor(status: number, detail: string, isNetworkError = false) {
    super(detail);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
    this.isNetworkError = isNetworkError;
  }
}

interface YearState {
  profile: TaxProfileOut;
  taxSummary: TaxSummaryResponse & { tax_input: FullTaxComputationInput };
  wealthSummary: WealthSummaryResponse & { wealth_input: Record<string, any> };
  riskLatest: LatestRiskAssessmentOut | null;
  documents: DocumentOut[];
  transactions: TransactionOut[];
  txSummary: TransactionSummaryOut;
  compliance: ComplianceCalendarResponse;
}

interface CopilotThread {
  session: CopilotSessionOut;
  messages: CopilotMessageOut[];
}

interface UserWorkspace {
  email: string;
  password: string;
  user: UserOut;
  years: Record<string, YearState>;
  copilotThreads: Record<string, CopilotThread>;
}

const SEED_BUNDLE = seedBundleRaw as {
  version: string;
  demo_as_of_date: string;
  forecaster_model: ForecasterModelBundle;
  personas: Record<
    string,
    {
      key: string;
      demo_password: string;
      user: UserOut;
      years: Record<string, any>;
    }
  >;
};

let nextIdCounter = 1;
function nextLocalId(prefix: string): string {
  nextIdCounter++;
  return `${prefix}_offline_${Date.now()}_${nextIdCounter}`;
}

function deepClone<T>(val: T): T {
  return JSON.parse(JSON.stringify(val)) as T;
}

function hydrateSeedWorkspace(emailKey: string): UserWorkspace | null {
  const persona = SEED_BUNDLE.personas[emailKey];
  if (!persona) return null;
  const years: Record<string, YearState> = {};
  for (const [yr, raw] of Object.entries(persona.years)) {
    years[yr] = {
      profile: deepClone(raw.profile),
      taxSummary: {
        tax_year: raw.tax_summary.tax_year,
        has_saved_computation: raw.tax_summary.has_saved_computation,
        computed_at: raw.tax_summary.computed_at,
        tax_input: deepClone(raw.tax_summary.tax_input),
        tax_result: deepClone(raw.tax_summary.tax_result),
      },
      wealthSummary: {
        tax_year: raw.wealth_summary.tax_year,
        wealth_input: deepClone(raw.wealth_summary.wealth_input),
        wealth_result: deepClone(raw.wealth_summary.wealth_result),
      },
      riskLatest: raw.risk_latest ? deepClone(raw.risk_latest) : null,
      documents: deepClone(raw.documents),
      transactions: deepClone(raw.transactions),
      txSummary: deepClone(raw.tx_summary),
      compliance: deepClone(raw.compliance),
    };
  }
  return {
    email: emailKey.toLowerCase(),
    password: persona.demo_password,
    user: deepClone(persona.user),
    years,
    copilotThreads: {},
  };
}

function createBlankYearState(
  userId: string,
  taxYear: number,
  segment: TaxpayerSegment,
): YearState {
  const profile: TaxProfileOut = {
    tax_year: taxYear,
    taxpayer_segment: segment,
    is_atl_filer: true,
    is_pseb_registered: segment === 'FREELANCER_IT',
    pseb_number: null,
    pseb_expiry_date: null,
    sales_tax_compliant_flag: true,
    opt_out_154a_ftr: false,
    is_resident: true,
    prior_year_assessed_tax: '0.00',
    prior_year_non_salary_income: '0.00',
    opening_wealth_pkr: '0.00',
    cnic: null,
    ntn: null,
  };
  const taxInput: FullTaxComputationInput = {
    tax_year: taxYear,
    is_atl_filer: true,
    is_resident: true,
    is_pseb_registered: segment === 'FREELANCER_IT',
    sales_tax_compliant_flag: true,
    sec154a_return_and_wht_filed: true,
    opt_out_154a_ftr: false,
    salary_income_pkr: '0.00',
    exports_it_fx_pkr: '0.00',
    exports_other_fx_pkr: '0.00',
    exports_expenses_pkr: '0.00',
    creator_income_154b_gross_pkr: '0.00',
    creator_expenses_pkr: '0.00',
    local_services_153_gross_pkr: '0.00',
    local_business_other_gross_pkr: '0.00',
    local_business_expenses_pkr: '0.00',
    profit_on_debt_bank_pkr: '0.00',
    profit_on_debt_other_pkr: '0.00',
    other_taxable_income_pkr: '0.00',
    exempt_income_pkr: '0.00',
    zakat_deductible_pkr: '0.00',
    charitable_donations_61_pkr: '0.00',
    vps_contribution_63_pkr: '0.00',
    wht_149_salary_paid_pkr: '0.00',
    wht_235_electricity_min_pkr: '0.00',
    wht_235_electricity_adj_pkr: '0.00',
    wht_236_telecom_paid_pkr: '0.00',
    advance_tax_147_paid_pkr: '0.00',
  };
  const taxResult = calculateTaxOffline(taxInput);
  const wealthInput: Record<string, any> = {
    tax_year: taxYear,
    opening_assets_pkr: '0.00',
    opening_liabilities_pkr: '0.00',
    closing_assets_pkr: '0.00',
    closing_liabilities_pkr: '0.00',
    declared_personal_expenses_7089_pkr: '0.00',
    tax_paid_outflow_pkr: '0.00',
    bank_inferred_expense_floor_pkr: '0.00',
  };
  const wealthResult = reconcileWealthOffline(wealthInput);
  const dueYear = taxYear;
  const dueIso = `${dueYear}-09-30`;
  const returnEvent: ComplianceEventOut = {
    id: nextLocalId(`ev_${userId}_${taxYear}`),
    tax_year: taxYear,
    event_type: 'ANNUAL_RETURN_FILING',
    event_key: `ANNUAL_RETURN_${taxYear}`,
    title: `File TY${taxYear} Income Tax Return & Sec 116 Wealth Statement`,
    due_date: dueIso,
    severity: 'MEDIUM',
    status: 'OPEN',
    statutory_ref: 'Sec 114(1), Sec 116 & Sec 118 ITO 2001',
    days_until_due: taxYear === 2027 ? 312 : -53,
    metadata_json: {},
  };
  return {
    profile,
    taxSummary: {
      tax_year: taxYear,
      has_saved_computation: false,
      computed_at: new Date().toISOString(),
      tax_input: taxInput,
      tax_result: taxResult,
    },
    wealthSummary: {
      tax_year: taxYear,
      wealth_input: wealthInput,
      wealth_result: wealthResult,
    },
    riskLatest: {
      id: nextLocalId(`risk_${taxYear}`),
      tax_year: taxYear,
      overall_score: 5,
      ml_anomaly_score: 12.5,
      rule_risk_score: 0,
      risk_band: 'LOW',
      statutory_red_flags: [],
      computed_at: new Date().toISOString(),
    },
    documents: [],
    transactions: [],
    txSummary: {
      tax_year: taxYear,
      total_transactions: 0,
      needs_review_count: 0,
      total_credits_pkr: '0.00',
      total_debits_pkr: '0.00',
      total_wht_recorded_pkr: '0.00',
      bank_inferred_personal_expense_floor_pkr: '0.00',
      unmatched_fx_export_count: 0,
      sbp_9471_warning_count: 0,
    },
    compliance: {
      tax_year: taxYear,
      as_of: SEED_BUNDLE.demo_as_of_date,
      summary: {
        total_events: 1,
        open_count: 1,
        critical_count: 0,
        high_count: 0,
        medium_count: 1,
        info_count: 0,
        completed_count: 0,
        dismissed_count: 0,
        resolved_count: 0,
      },
      events: [returnEvent],
    },
  };
}

let workspacesById = new Map<string, UserWorkspace>();
let emailToUserId = new Map<string, string>();
let seededInitialized = false;

function ensureSeededInitialized(): void {
  if (seededInitialized) return;
  seededInitialized = true;
  for (const email of Object.keys(SEED_BUNDLE.personas)) {
    const ws = hydrateSeedWorkspace(email);
    if (ws) {
      workspacesById.set(ws.user.id, ws);
      emailToUserId.set(ws.email, ws.user.id);
    }
  }
}

export function resetOfflineStoreForTests(): void {
  workspacesById = new Map();
  emailToUserId = new Map();
  seededInitialized = false;
  nextIdCounter = 1;
}

function getWorkspaceForSession(session?: StoredSession | null): UserWorkspace {
  ensureSeededInitialized();
  if (!session) {
    throw new OfflineApiError(401, 'Not authenticated.');
  }
  const userIdFromToken = session.accessToken.startsWith(OFFLINE_TOKEN_PREFIX)
    ? session.accessToken.slice(OFFLINE_TOKEN_PREFIX.length)
    : session.user.id;

  const existing =
    workspacesById.get(userIdFromToken) ?? workspacesById.get(emailToUserId.get(session.user.email.toLowerCase()) ?? '');
  if (existing) return existing;

  // Cold restart with locally registered offline user
  const ws: UserWorkspace = {
    email: session.user.email.toLowerCase(),
    password: '',
    user: deepClone(session.user),
    years: {
      '2026': createBlankYearState(session.user.id, 2026, 'FREELANCER_IT'),
      '2027': createBlankYearState(session.user.id, 2027, 'FREELANCER_IT'),
    },
    copilotThreads: {},
  };
  workspacesById.set(ws.user.id, ws);
  emailToUserId.set(ws.email, ws.user.id);
  return ws;
}

function getYearState(ws: UserWorkspace, taxYear: number): YearState {
  const key = String(taxYear);
  if (!ws.years[key]) {
    ws.years[key] = createBlankYearState(ws.user.id, taxYear, 'FREELANCER_IT');
  }
  return ws.years[key];
}

function applyTxDeltaToTaxInput(
  taxInput: FullTaxComputationInput,
  category: string | null | undefined,
  direction: 'CREDIT' | 'DEBIT',
  amountPkr: number,
  whtPkr: number,
  sign: 1 | -1,
): void {
  const eff = (category || '').trim();
  const add = (field: keyof FullTaxComputationInput, val: number) => {
    const cur = dNum(taxInput[field]);
    const next = Math.max(0, q2(cur + sign * val));
    (taxInput as unknown as Record<string, unknown>)[field] = fmt2(next);
  };

  if (eff === 'CHARITABLE_DONATION_61' && direction === 'DEBIT') {
    add('charitable_donations_61_pkr', amountPkr);
  } else if (eff === 'VPS_PENSION_63' && direction === 'DEBIT') {
    add('vps_contribution_63_pkr', amountPkr);
  } else if (eff === 'TELECOM_BILL_236' && direction === 'DEBIT') {
    add('wht_236_telecom_paid_pkr', whtPkr);
  } else if (eff === 'UTILITY_BILL_235' && direction === 'DEBIT') {
    const existingAdj = dNum(taxInput.wht_235_electricity_adj_pkr);
    if (amountPkr > 360000 || existingAdj > 0) {
      add('wht_235_electricity_adj_pkr', whtPkr);
    } else {
      add('wht_235_electricity_min_pkr', whtPkr);
    }
  } else if (eff === 'BUSINESS_EXPENSE' && direction === 'DEBIT') {
    add('local_business_expenses_pkr', amountPkr);
  } else if (eff === 'IT_EXPORT_FX_154A' && direction === 'CREDIT') {
    add('exports_it_fx_pkr', amountPkr);
    if (taxInput.wht_154a_paid_pkr !== null && taxInput.wht_154a_paid_pkr !== undefined && whtPkr > 0) {
      add('wht_154a_paid_pkr', whtPkr);
    }
  } else if (eff === 'CREATOR_INCOME_154B' && direction === 'CREDIT') {
    add('creator_income_154b_gross_pkr', amountPkr);
  } else if (eff === 'LOCAL_SERVICE_153' && direction === 'CREDIT') {
    add('local_services_153_gross_pkr', amountPkr);
  } else if (eff === 'SALARY' && direction === 'CREDIT') {
    add('salary_income_pkr', amountPkr);
    add('wht_149_salary_paid_pkr', whtPkr);
  } else if (eff === 'PROFIT_ON_DEBT_151' && direction === 'CREDIT') {
    add('profit_on_debt_bank_pkr', amountPkr);
  }
}

function summarizeCompliance(events: ComplianceEventOut[]) {
  const openEvs = events.filter((e) => e.status === 'OPEN');
  return {
    total_events: events.length,
    open_count: openEvs.length,
    critical_count: openEvs.filter((e) => e.severity === 'CRITICAL').length,
    high_count: openEvs.filter((e) => e.severity === 'HIGH').length,
    medium_count: openEvs.filter((e) => e.severity === 'MEDIUM').length,
    info_count: openEvs.filter((e) => e.severity === 'INFO').length,
    completed_count: events.filter((e) => e.status === 'COMPLETED').length,
    dismissed_count: events.filter((e) => e.status === 'DISMISSED').length,
    resolved_count: events.filter((e) => e.status === 'RESOLVED').length,
  };
}

function syncYearDerivedState(ys: YearState): void {
  ys.taxSummary.tax_result = calculateTaxOffline(ys.taxSummary.tax_input);

  let totalCredits = 0;
  let totalDebits = 0;
  let totalWht = 0;
  let personalFloor = 0;
  let unmatchedFx = 0;
  let sbp9471 = 0;
  let needsReview = 0;

  for (const tx of ys.transactions) {
    const amt = dNum(tx.amount_pkr);
    const wht = dNum(tx.wht_amount_pkr);
    const eff = tx.user_confirmed_category || tx.predicted_category || 'UNKNOWN';
    tx.effective_category = eff;
    tx.needs_review =
      tx.user_confirmed_category === null &&
      (tx.prediction_confidence === null || tx.prediction_confidence < 0.72);

    if (tx.direction === 'CREDIT') totalCredits = q2(totalCredits + amt);
    else totalDebits = q2(totalDebits + amt);
    totalWht = q2(totalWht + wht);
    if (['PERSONAL_LIVING_EXPENSE', 'UTILITY_BILL_235', 'TELECOM_BILL_236'].includes(eff)) {
      personalFloor = q2(personalFloor + amt);
    }
    if (eff === 'IT_EXPORT_FX_154A' && !tx.linked_prc_doc_id) unmatchedFx++;
    if (tx.sbp_purpose_code === '9471') sbp9471++;
    if (tx.needs_review) needsReview++;
  }

  ys.txSummary = {
    tax_year: ys.profile.tax_year,
    total_transactions: ys.transactions.length,
    needs_review_count: needsReview,
    total_credits_pkr: fmt2(totalCredits),
    total_debits_pkr: fmt2(totalDebits),
    total_wht_recorded_pkr: fmt2(totalWht),
    bank_inferred_personal_expense_floor_pkr: fmt2(personalFloor),
    unmatched_fx_export_count: unmatchedFx,
    sbp_9471_warning_count: sbp9471,
  };

  ys.wealthSummary.wealth_input.bank_inferred_expense_floor_pkr = fmt2(personalFloor);
  ys.wealthSummary.wealth_result = reconcileWealthOffline(ys.wealthSummary.wealth_input);

  const hasWealthGap = Math.abs(dNum(ys.wealthSummary.wealth_result.unreconciled_amount_pkr)) > 1.0;
  const hasWhtClaimed = dNum(ys.taxSummary.tax_result.total_wht_and_advance_paid_pkr) > 0;
  const hasMissingWhtEvidence =
    ys.riskLatest?.statutory_red_flags.some((f) => f.flag_code === 'MISSING_WHT_EVIDENCE_CERTIFICATE') ===
      true &&
    hasWhtClaimed &&
    ys.documents.length < 3;

  ys.riskLatest = recomputeRiskAssessmentOffline(ys.riskLatest, {
    unmatchedFxCount: unmatchedFx,
    hasSbp9471: sbp9471 > 0,
    hasWealthGap,
    hasMissingWhtDoc: hasMissingWhtEvidence,
  });

  // Auto-resolve or reopen FX / SBP compliance alerts
  for (const ev of ys.compliance.events) {
    if (ev.event_key.startsWith('MISSING_PRC_FOR_FX') && ev.status !== 'DISMISSED' && ev.status !== 'COMPLETED') {
      ev.status = unmatchedFx === 0 ? 'RESOLVED' : 'OPEN';
    }
    if (ev.event_key.startsWith('SBP_9471_CODE_TRAP') && ev.status !== 'DISMISSED' && ev.status !== 'COMPLETED') {
      ev.status = sbp9471 === 0 ? 'RESOLVED' : 'OPEN';
    }
  }
  ys.compliance.summary = summarizeCompliance(ys.compliance.events);
}

async function readUploadText(uri: string): Promise<string | null> {
  if (uri.startsWith('data:')) {
    const commaIdx = uri.indexOf(',');
    if (commaIdx !== -1) {
      const meta = uri.slice(0, commaIdx);
      const raw = uri.slice(commaIdx + 1);
      if (meta.includes(';base64')) {
        try {
          return globalThis.atob ? globalThis.atob(raw) : raw;
        } catch {
          return raw;
        }
      }
      return decodeURIComponent(raw);
    }
  }
  if (uri.startsWith('memory://')) return null;
  try {
    const resp = await fetch(uri);
    return await resp.text();
  } catch {
    return null;
  }
}

export async function dispatchOfflineUpload<T>(
  path: string,
  file: { uri: string; name: string; mimeType: string },
  fields: Record<string, string>,
  session: StoredSession,
): Promise<T> {
  const cleanPath = path.split('?')[0];
  if (cleanPath !== '/documents/upload') {
    throw new OfflineApiError(404, `Offline upload route not supported: ${cleanPath}`);
  }
  const ws = getWorkspaceForSession(session);
  const taxYear = Number(fields.tax_year || '2027');
  const ys = getYearState(ws, taxYear);
  const requestedType = fields.doc_type || 'AUTO';
  const bankHint = fields.bank_or_wallet || 'Unknown';
  const safeName = file.name.trim() || `document_${Date.now()}`;
  const docType = detectOfflineDocType(safeName, file.mimeType || '', requestedType);
  const docId = nextLocalId('doc');
  const nowIso = new Date().toISOString();

  if (docType === 'BANK_CSV') {
    const csvText = await readUploadText(file.uri);
    if (!csvText) {
      throw new OfflineApiError(400, 'Unable to read CSV contents from selected file.');
    }
    let parsed;
    try {
      parsed = parseBankCsvOffline(csvText, bankHint, safeName, taxYear);
    } catch (err) {
      throw new OfflineApiError(400, err instanceof Error ? err.message : 'Invalid bank CSV.');
    }

    const fakeHash = `offline_csv_${safeName.toLowerCase()}_${parsed.transactions.length}`;
    const dupDoc = ys.documents.find((d) => d.sha256_hash === fakeHash);
    const createdTxs: TransactionOut[] = [];

    if (!dupDoc) {
      for (const ptx of parsed.transactions) {
        const tx: TransactionOut = {
          id: nextLocalId('tx'),
          tax_year: taxYear,
          source_doc_id: docId,
          tx_date: ptx.txDate,
          bank_or_wallet: ptx.bankOrWallet,
          raw_narration: ptx.rawNarration,
          amount_pkr: fmt2(ptx.amountPkr),
          direction: ptx.direction,
          predicted_category: ptx.predictedCategory,
          prediction_confidence: ptx.confidence,
          user_confirmed_category: null,
          effective_category: ptx.predictedCategory,
          needs_review: ptx.confidence < 0.72,
          tax_section: ptx.taxSection,
          wht_amount_pkr: fmt2(ptx.whtAmountPkr),
          sbp_purpose_code: ptx.sbpPurposeCode,
          linked_prc_doc_id: null,
          created_at: nowIso,
        };
        ys.transactions.unshift(tx);
        createdTxs.push(tx);
        applyTxDeltaToTaxInput(
          ys.taxSummary.tax_input,
          tx.effective_category,
          tx.direction,
          dNum(tx.amount_pkr),
          dNum(tx.wht_amount_pkr),
          1,
        );
      }
    }

    const doc: DocumentOut = {
      id: docId,
      tax_year: taxYear,
      doc_type: 'BANK_CSV',
      original_filename: safeName,
      mime_type: file.mimeType || 'text/csv',
      sha256_hash: fakeHash,
      ocr_status: dupDoc ? 'DUPLICATE' : parsed.arithmeticValid ? 'VERIFIED' : 'NEEDS_REVIEW',
      overall_confidence: parsed.arithmeticValid ? 1.0 : 0.75,
      extracted_json: {
        ocr_method: 'OFFLINE_CSV_PARSER',
        detected_bank: parsed.detectedBank,
        parsed_row_count: parsed.transactions.length,
        skipped_rows: parsed.skippedRows,
        duplicate_check: dupDoc
          ? {
              is_duplicate: true,
              match_type: 'FILENAME',
              duplicate_of_doc_id: dupDoc.id,
              reason: `Duplicate of '${dupDoc.original_filename}'.`,
            }
          : { is_duplicate: false, match_type: null, duplicate_of_doc_id: null, reason: null },
      },
      arithmetic_valid: parsed.arithmeticValid,
      arithmetic_issues: parsed.arithmeticIssues,
      is_duplicate_of: dupDoc ? dupDoc.id : null,
      transactions_created: createdTxs.length,
      created_at: nowIso,
    };
    ys.documents.unshift(doc);
    syncYearDerivedState(ys);
    return doc as T;
  }

  // Image / PDF capture offline metadata
  const fakeHash = `offline_file_${safeName.toLowerCase()}_${docType}`;
  const dupDoc = ys.documents.find((d) => d.sha256_hash === fakeHash);
  const warnings: string[] = [];
  if (docType === 'PRC' && /9471/i.test(safeName)) {
    warnings.push(
      'Home Remittance (SBP 9471) detected in filename: confirm bank tagged proceeds under IT export code 9186.',
    );
  } else {
    warnings.push(
      'Saved locally in Offline Mode (connect to TaxPilot server for full image/PDF text extraction).',
    );
  }

  const doc: DocumentOut = {
    id: docId,
    tax_year: taxYear,
    doc_type: docType,
    original_filename: safeName,
    mime_type: file.mimeType || 'image/jpeg',
    sha256_hash: fakeHash,
    ocr_status: dupDoc ? 'DUPLICATE' : 'NEEDS_REVIEW',
    overall_confidence: docType === 'PRC' ? 0.85 : 0.75,
    extracted_json: {
      ocr_method: 'OFFLINE_CAPTURE',
      fields: {
        document_type: { value: docType, confidence: 0.9 },
        capture_mode: { value: 'On-Device Offline Storage', confidence: 1.0 },
      },
      statutory_warnings: warnings,
      duplicate_check: dupDoc
        ? {
            is_duplicate: true,
            match_type: 'FILENAME',
            duplicate_of_doc_id: dupDoc.id,
            reason: `Duplicate of '${dupDoc.original_filename}'.`,
          }
        : { is_duplicate: false, match_type: null, duplicate_of_doc_id: null, reason: null },
    },
    arithmetic_valid: true,
    arithmetic_issues: [],
    is_duplicate_of: dupDoc ? dupDoc.id : null,
    transactions_created: 0,
    created_at: nowIso,
  };
  ys.documents.unshift(doc);
  syncYearDerivedState(ys);
  return doc as T;
}

export async function dispatchOfflineApi<T>(
  pathWithQuery: string,
  options: {
    method?: string;
    body?: unknown;
    session?: StoredSession | null;
  } = {},
): Promise<T> {
  ensureSeededInitialized();
  const method = (options.method ?? 'GET').toUpperCase();
  const qIdx = pathWithQuery.indexOf('?');
  const path = qIdx === -1 ? pathWithQuery : pathWithQuery.slice(0, qIdx);
  const queryStr = qIdx === -1 ? '' : pathWithQuery.slice(qIdx + 1);
  const params = new URLSearchParams(queryStr);

  // 1. Auth endpoints
  if (path === '/auth/login' && method === 'POST') {
    const body = (options.body ?? {}) as { email?: string; password?: string };
    const email = (body.email ?? '').trim().toLowerCase();
    const password = body.password ?? '';
    const uid = emailToUserId.get(email);
    const ws = uid ? workspacesById.get(uid) : undefined;
    if (!ws) {
      throw new OfflineApiError(
        404,
        'Account not found offline. Use a Demo Account or tap Create Account.',
      );
    }
    if (ws.password && ws.password !== password) {
      throw new OfflineApiError(401, 'Invalid email or password.');
    }
    const resp: TokenResponse = {
      access_token: `${OFFLINE_TOKEN_PREFIX}${ws.user.id}`,
      refresh_token: `${OFFLINE_REFRESH_PREFIX}${ws.user.id}`,
      token_type: 'bearer',
      user: deepClone(ws.user),
    };
    return resp as T;
  }

  if (path === '/auth/register' && method === 'POST') {
    const body = (options.body ?? {}) as {
      email?: string;
      password?: string;
      full_name?: string;
      taxpayer_segment?: TaxpayerSegment;
    };
    const email = (body.email ?? '').trim().toLowerCase();
    const password = body.password ?? '';
    const fullName = (body.full_name ?? '').trim();
    const segment: TaxpayerSegment = body.taxpayer_segment ?? 'FREELANCER_IT';
    if (!email || !email.includes('@')) {
      throw new OfflineApiError(400, 'Enter a valid taxpayer email address.');
    }
    if (emailToUserId.has(email)) {
      throw new OfflineApiError(409, 'An account with this email already exists.');
    }
    const userId = nextLocalId('user');
    const user: UserOut = {
      id: userId,
      email,
      full_name: fullName || 'Taxpayer',
      cnic: null,
      ntn: null,
    };
    const ws: UserWorkspace = {
      email,
      password,
      user,
      years: {
        '2026': createBlankYearState(userId, 2026, segment),
        '2027': createBlankYearState(userId, 2027, segment),
      },
      copilotThreads: {},
    };
    workspacesById.set(userId, ws);
    emailToUserId.set(email, userId);

    const resp: TokenResponse = {
      access_token: `${OFFLINE_TOKEN_PREFIX}${userId}`,
      refresh_token: `${OFFLINE_REFRESH_PREFIX}${userId}`,
      token_type: 'bearer',
      user: deepClone(user),
    };
    return resp as T;
  }

  if (path === '/auth/refresh' && method === 'POST') {
    const body = (options.body ?? {}) as { refresh_token?: string };
    const rt = body.refresh_token ?? '';
    const uid = rt.startsWith(OFFLINE_REFRESH_PREFIX)
      ? rt.slice(OFFLINE_REFRESH_PREFIX.length)
      : '';
    const ws = workspacesById.get(uid);
    if (!ws) {
      throw new OfflineApiError(401, 'Session expired.');
    }
    const resp: TokenResponse = {
      access_token: `${OFFLINE_TOKEN_PREFIX}${ws.user.id}`,
      refresh_token: `${OFFLINE_REFRESH_PREFIX}${ws.user.id}`,
      token_type: 'bearer',
      user: deepClone(ws.user),
    };
    return resp as T;
  }

  // Authenticated endpoints below
  const ws = getWorkspaceForSession(options.session);
  const taxYear = Number(params.get('tax_year') || '2027');

  if (path === '/tax/summary' && method === 'GET') {
    const ys = getYearState(ws, taxYear);
    return deepClone({
      tax_year: ys.taxSummary.tax_year,
      has_saved_computation: ys.taxSummary.has_saved_computation,
      computed_at: ys.taxSummary.computed_at,
      tax_input: ys.taxSummary.tax_input,
      tax_result: ys.taxSummary.tax_result,
    }) as T;
  }

  const profMatch = path.match(/^\/profile\/(\d{4})$/);
  if (profMatch && method === 'GET') {
    const ys = getYearState(ws, Number(profMatch[1]));
    return deepClone(ys.profile) as T;
  }

  if (path === '/wealth/summary' && method === 'GET') {
    const ys = getYearState(ws, taxYear);
    return deepClone({
      tax_year: ys.wealthSummary.tax_year,
      wealth_result: ys.wealthSummary.wealth_result,
    }) as T;
  }

  if (path === '/analytics/risk-score/latest' && method === 'GET') {
    const ys = getYearState(ws, taxYear);
    return deepClone(ys.riskLatest) as T;
  }

  if (path === '/analytics/forecast' && method === 'POST') {
    const body = (options.body ?? {}) as {
      tax_year: number;
      segment: TaxpayerSegment;
      ytd_monthly_inflows_pkr: number[];
      is_atl_filer: boolean;
      is_pseb_registered: boolean;
      is_resident: boolean;
      annualized_expense_ratio: number;
      tax_already_paid_or_withheld_pkr: number;
    };
    return forecastYearEndTaxOffline(body, SEED_BUNDLE.forecaster_model) as T;
  }

  if (path === '/transactions' && method === 'GET') {
    const ys = getYearState(ws, taxYear);
    const limit = Number(params.get('limit') || '100');
    return deepClone(ys.transactions.slice(0, limit)) as T;
  }

  if (path === '/transactions/summary' && method === 'GET') {
    const ys = getYearState(ws, taxYear);
    return deepClone(ys.txSummary) as T;
  }

  const txPatchMatch = path.match(/^\/transactions\/([^/]+)$/);
  if (txPatchMatch && method === 'PATCH') {
    const txId = txPatchMatch[1];
    const body = (options.body ?? {}) as {
      user_confirmed_category?: TaxCategory;
      linked_prc_doc_id?: string | null;
      tax_section?: string;
      wht_amount_pkr?: number;
      sbp_purpose_code?: string | null;
    };

    for (const ys of Object.values(ws.years)) {
      const tx = ys.transactions.find((t) => t.id === txId);
      if (!tx) continue;

      const oldCat = tx.effective_category || tx.predicted_category || 'PERSONAL_LIVING_EXPENSE';
      const oldAmt = dNum(tx.amount_pkr);
      const oldWht = dNum(tx.wht_amount_pkr);

      if (body.linked_prc_doc_id !== undefined) {
        if (body.linked_prc_doc_id !== null) {
          const foundDoc = ys.documents.find((d) => d.id === body.linked_prc_doc_id);
          if (!foundDoc) throw new OfflineApiError(404, 'Linked PRC document not found.');
        }
        tx.linked_prc_doc_id = body.linked_prc_doc_id;
      }

      if (body.wht_amount_pkr !== undefined) {
        tx.wht_amount_pkr = fmt2(body.wht_amount_pkr);
      }
      if (body.sbp_purpose_code !== undefined) {
        tx.sbp_purpose_code = body.sbp_purpose_code ? body.sbp_purpose_code.trim() : null;
      }

      if (body.user_confirmed_category !== undefined) {
        tx.user_confirmed_category = body.user_confirmed_category;
        tx.effective_category = body.user_confirmed_category;
        tx.needs_review = false;
        if (!body.tax_section) {
          tx.tax_section = CATEGORY_TO_TAX_SECTION[body.user_confirmed_category] ?? 'NONE';
        }
      }
      if (body.tax_section !== undefined) {
        tx.tax_section = body.tax_section.trim().toUpperCase();
      }

      const newCat = tx.effective_category || tx.predicted_category || 'PERSONAL_LIVING_EXPENSE';
      const newAmt = dNum(tx.amount_pkr);
      const newWht = dNum(tx.wht_amount_pkr);

      if (oldCat !== newCat || oldWht !== newWht) {
        applyTxDeltaToTaxInput(ys.taxSummary.tax_input, oldCat, tx.direction, oldAmt, oldWht, -1);
        applyTxDeltaToTaxInput(ys.taxSummary.tax_input, newCat, tx.direction, newAmt, newWht, 1);
      }

      syncYearDerivedState(ys);
      return deepClone(tx) as T;
    }
    throw new OfflineApiError(404, 'Transaction not found.');
  }

  if (path === '/documents' && method === 'GET') {
    const ys = getYearState(ws, taxYear);
    const filterDocType = params.get('doc_type')?.trim().toUpperCase();
    const list = filterDocType
      ? ys.documents.filter((d) => d.doc_type.toUpperCase() === filterDocType)
      : ys.documents;
    return deepClone(list) as T;
  }

  const docDelMatch = path.match(/^\/documents\/([^/]+)$/);
  if (docDelMatch && method === 'DELETE') {
    const docId = docDelMatch[1];
    for (const ys of Object.values(ws.years)) {
      const idx = ys.documents.findIndex((d) => d.id === docId);
      if (idx === -1) continue;
      ys.documents.splice(idx, 1);

      for (const tx of ys.transactions) {
        if (tx.linked_prc_doc_id === docId) {
          tx.linked_prc_doc_id = null;
        }
      }

      const removedTxs = ys.transactions.filter((t) => t.source_doc_id === docId);
      if (removedTxs.length > 0) {
        ys.transactions = ys.transactions.filter((t) => t.source_doc_id !== docId);
        for (const tx of removedTxs) {
          applyTxDeltaToTaxInput(
            ys.taxSummary.tax_input,
            tx.effective_category,
            tx.direction,
            dNum(tx.amount_pkr),
            dNum(tx.wht_amount_pkr),
            -1,
          );
        }
      }

      syncYearDerivedState(ys);
      return { deleted: true, id: docId } as T;
    }
    throw new OfflineApiError(404, 'Document not found.');
  }

  if ((path === '/compliance/calendar' && method === 'GET') || (path === '/compliance/sync' && method === 'POST')) {
    const ys = getYearState(ws, taxYear);
    syncYearDerivedState(ys);
    return deepClone(ys.compliance) as T;
  }

  const evPatchMatch = path.match(/^\/compliance\/events\/([^/]+)$/);
  if (evPatchMatch && method === 'PATCH') {
    const evId = evPatchMatch[1];
    const body = (options.body ?? {}) as { status?: 'OPEN' | 'COMPLETED' | 'DISMISSED' };
    for (const ys of Object.values(ws.years)) {
      const ev = ys.compliance.events.find((e) => e.id === evId);
      if (!ev) continue;
      if (body.status) ev.status = body.status;
      ys.compliance.summary = summarizeCompliance(ys.compliance.events);
      return deepClone(ev) as T;
    }
    throw new OfflineApiError(404, 'Compliance event not found.');
  }

  if (path === '/copilot/sessions' && method === 'GET') {
    const list = Object.values(ws.copilotThreads)
      .map((t) => t.session)
      .sort((a, b) => b.created_at.localeCompare(a.created_at));
    return deepClone(list) as T;
  }

  const copMsgsMatch = path.match(/^\/copilot\/sessions\/([^/]+)\/messages$/);
  if (copMsgsMatch && method === 'GET') {
    const thread = ws.copilotThreads[copMsgsMatch[1]];
    if (!thread) throw new OfflineApiError(404, 'Session not found.');
    return deepClone(thread.messages) as T;
  }

  if (path === '/copilot/ask' && method === 'POST') {
    const body = (options.body ?? {}) as {
      question?: string;
      tax_year?: number;
      session_id?: string | null;
    };
    const yr = body.tax_year ?? 2027;
    const ys = getYearState(ws, yr);
    const knownPii = [
      ws.user.email,
      ws.user.full_name,
      ws.user.cnic ?? '',
      ws.user.ntn ?? '',
      ys.profile.pseb_number ?? '',
    ].filter(Boolean);

    let sessionId = body.session_id || '';
    if (!sessionId || !ws.copilotThreads[sessionId]) {
      sessionId = nextLocalId('cop');
      const nowIso = new Date().toISOString();
      const rawQ = (body.question ?? '').trim();
      ws.copilotThreads[sessionId] = {
        session: {
          id: sessionId,
          tax_year: yr,
          title: rawQ.length > 42 ? `${rawQ.slice(0, 41)}…` : rawQ || 'Tax Law Query',
          created_at: nowIso,
        },
        messages: [],
      };
    }

    const res: CopilotAskResponse = askCopilotOffline({
      question: body.question ?? '',
      taxYear: yr,
      sessionId,
      knownPii,
    });
    const nowIso = new Date().toISOString();
    const thread = ws.copilotThreads[sessionId];
    if (thread.messages.length === 0 && res.redacted_question) {
      thread.session.title =
        res.redacted_question.length > 42
          ? `${res.redacted_question.slice(0, 41)}…`
          : res.redacted_question;
    }
    thread.messages.push(
      {
        id: nextLocalId('msg_u'),
        role: 'USER',
        content: res.redacted_question,
        citations: [],
        pii_redactions_count: res.pii_redactions_count,
        created_at: nowIso,
      },
      {
        id: nextLocalId('msg_a'),
        role: 'ASSISTANT',
        content: res.answer,
        citations: res.citations,
        pii_redactions_count: res.pii_redactions_count,
        created_at: nowIso,
      },
    );
    return deepClone(res) as T;
  }

  throw new OfflineApiError(404, `Offline route not supported: ${method} ${path}`);
}
