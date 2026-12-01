import type { TaxCategory } from './types';

export const CATEGORY_TO_TAX_SECTION: Record<TaxCategory, string> = {
  SALARY: '149',
  IT_EXPORT_FX_154A: '154A',
  CREATOR_INCOME_154B: '154B',
  LOCAL_SERVICE_153: '153',
  PROFIT_ON_DEBT_151: '151',
  BUSINESS_EXPENSE: 'DEDUCTIBLE_18',
  PERSONAL_LIVING_EXPENSE: 'WEALTH_7089',
  UTILITY_BILL_235: '235',
  TELECOM_BILL_236: '236',
  CASH_WITHDRAWAL_231AB: '231AB',
  CHARITABLE_DONATION_61: '61',
  VPS_PENSION_63: '63',
};

const BANK_PATTERNS: Array<[string, RegExp]> = [
  ['Meezan Bank', /\bMEEZAN\b|\bMEZN\b/i],
  ['HBL', /\bHABIB\s+BANK\b|\bHBL\b|\bHABB\b/i],
  ['UBL', /\bUNITED\s+BANK\b|\bUBL\b|\bUNIL\b/i],
  ['Bank Alfalah', /\bALFALAH\b|\bBAFL\b|\bALFH\b/i],
  ['MCB', /\bMCB\b|\bMUCB\b/i],
  ['Standard Chartered PK', /\bSTANDARD\s+CHARTERED\b|\bSCB\b/i],
  ['Faysal Bank', /\bFAYSAL\b|\bFAYS\b/i],
  ['SadaPay', /\bSADAPAY\b|\bSADA\b/i],
  ['NayaPay', /\bNAYAPAY\b|\bNAYA\b/i],
  ['JazzCash', /\bJAZZCASH\b/i],
  ['EasyPaisa', /\bEASYPAISA\b|\bTELENOR\s+MICROFINANCE\b/i],
  ['Payoneer', /\bPAYONEER\b/i],
];

const RETAIL_LIVING_GUARD_RE =
  /\b(CARREFOUR|IMTIAZ|AL[- ]?FATAH|METRO\s+CASH|NAHEED|SAFA\s+GOLD|HYPERMARKET|SUPERMARKET|GROCER(?:Y|IES)|FAMILY\s+LIVING|HOUSEHOLD\s+EXPENSE|FOODPANDA|POS\s+PURCHASE)\b/i;

export interface ParsedOfflineTx {
  txDate: string;
  bankOrWallet: string;
  rawNarration: string;
  amountPkr: number;
  direction: 'CREDIT' | 'DEBIT';
  whtAmountPkr: number;
  sbpPurposeCode: string | null;
  runningBalancePkr: number | null;
  predictedCategory: TaxCategory;
  confidence: number;
  taxSection: string;
}

export interface ParsedCsvResult {
  detectedBank: string;
  transactions: ParsedOfflineTx[];
  arithmeticValid: boolean;
  arithmeticIssues: string[];
  skippedRows: number;
}

function splitCsvRow(line: string): string[] {
  const out: string[] = [];
  let cur = '';
  let inQuotes = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') {
      if (inQuotes && line[i + 1] === '"') {
        cur += '"';
        i++;
      } else {
        inQuotes = !inQuotes;
      }
    } else if (ch === ',' && !inQuotes) {
      out.push(cur);
      cur = '';
    } else {
      cur += ch;
    }
  }
  out.push(cur);
  return out;
}

function normCol(name: string): string {
  return name.trim().toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
}

function findCol(headers: string[], candidates: string[]): number {
  const normed = headers.map(normCol);
  for (const cand of candidates) {
    const idx = normed.findIndex((h) => h === cand || h.includes(cand));
    if (idx !== -1) return idx;
  }
  return -1;
}

function parseAmount(raw: string | undefined): number | null {
  if (!raw) return null;
  let s = raw.trim();
  if (!s || ['-', '--', 'N/A', 'na', 'null', 'None'].includes(s)) return null;
  let neg = false;
  if (s.startsWith('(') && s.endsWith(')')) {
    neg = true;
    s = s.slice(1, -1).trim();
  }
  s = s.replace(/(?:pkr|rs\.?)/gi, '').replace(/,/g, '').trim();
  if (!s) return null;
  const n = Number(s);
  if (!Number.isFinite(n)) return null;
  return Math.round((neg ? -n : n) * 100) / 100;
}

function parseIsoDate(raw: string, fallbackYear: number): string | null {
  const clean = raw.trim().split('T')[0].split(' ')[0];
  if (/^\d{4}-\d{2}-\d{2}$/.test(clean)) return clean;
  const dmy = clean.match(/^(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})$/);
  if (dmy) {
    const day = Number(dmy[1]);
    const mon = Number(dmy[2]);
    let yr = Number(dmy[3]);
    if (yr < 100) yr += 2000;
    if (day >= 1 && day <= 31 && mon >= 1 && mon <= 12) {
      return `${yr}-${String(mon).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
    }
  }
  const monthNames = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
  const named = raw.trim().match(/^(\d{1,2})[-\s]([A-Za-z]{3,9})[-\s](\d{2,4})$/);
  if (named) {
    const mIdx = monthNames.indexOf(named[2].slice(0, 3).toLowerCase());
    let yr = Number(named[3]);
    if (yr < 100) yr += 2000;
    if (mIdx !== -1) {
      return `${yr}-${String(mIdx + 1).padStart(2, '0')}-${String(Number(named[1])).padStart(2, '0')}`;
    }
  }
  return `${fallbackYear - 1}-11-15`;
}

export function classifyNarrationOffline(
  rawNarration: string,
  direction: 'CREDIT' | 'DEBIT',
): { category: TaxCategory; confidence: number; taxSection: string } {
  const text = rawNarration.toUpperCase();
  if (direction === 'CREDIT') {
    if (/(UPWORK|TOPTAL|FIVERR|PAYONEER|DEEL|REMOTE|INWARD\s+FX|9186|9471|WIRE\s+TRANSFER.*FOREIGN|IT\s+EXPORT)/i.test(text)) {
      return { category: 'IT_EXPORT_FX_154A', confidence: 0.96, taxSection: '154A' };
    }
    if (/(YOUTUBE|ADSENSE|TIKTOK|META\s+PAYOUT|PATREON|CREATOR|154B)/i.test(text)) {
      return { category: 'CREATOR_INCOME_154B', confidence: 0.95, taxSection: '154B' };
    }
    if (/(SALARY|PAYROLL|MONTHLY\s+PAY|149)/i.test(text)) {
      return { category: 'SALARY', confidence: 0.96, taxSection: '149' };
    }
    if (/(PROFIT\s+ON\s+DEBT|PROFIT\s+CREDIT|SAVINGS.*PROFIT|151|7B)/i.test(text)) {
      return { category: 'PROFIT_ON_DEBT_151', confidence: 0.94, taxSection: '151' };
    }
    return { category: 'LOCAL_SERVICE_153', confidence: 0.88, taxSection: '153' };
  }

  if (RETAIL_LIVING_GUARD_RE.test(text)) {
    return { category: 'PERSONAL_LIVING_EXPENSE', confidence: 0.93, taxSection: 'WEALTH_7089' };
  }
  if (/(LESCO|IESCO|K-ELECTRIC|KE\s+BILL|WAPDA|GEPCO|MEPCO|FESCO|ELECTRICITY|235)/i.test(text)) {
    return { category: 'UTILITY_BILL_235', confidence: 0.95, taxSection: '235' };
  }
  if (/(PTCL|NAYATEL|STORMFIBER|JAZZ|ZONG|UFONE|TELENOR|BROADBAND|INTERNET|236)/i.test(text)) {
    return { category: 'TELECOM_BILL_236', confidence: 0.94, taxSection: '236' };
  }
  if (/(SHAUKAT\s+KHANUM|SKMCH|EDHI|INDUS\s+HOSPITAL|SAYLANI|DONATION|CHARITY|SEC\s*61)/i.test(text)) {
    return { category: 'CHARITABLE_DONATION_61', confidence: 0.92, taxSection: '61' };
  }
  if (/(VPS|VOLUNTARY\s+PENSION|MIF\s+PENSION|NIT\s+PENSION|SEC\s*63)/i.test(text)) {
    return { category: 'VPS_PENSION_63', confidence: 0.92, taxSection: '63' };
  }
  if (/\b(ATM|CASH\s+WITHDRAWAL|CASH\s+WDL|231AB|SELF\s+COUNTER)\b/i.test(text)) {
    return { category: 'CASH_WITHDRAWAL_231AB', confidence: 0.91, taxSection: '231AB' };
  }
  if (/(AWS|GITHUB|DIGITALOCEAN|OPENAI|STUDIO|RENT|OFFICE|SOFTWARE|HOSTING|EQUIPMENT|VENDOR|CLOUD)/i.test(text)) {
    return { category: 'BUSINESS_EXPENSE', confidence: 0.89, taxSection: 'DEDUCTIBLE_18' };
  }
  return { category: 'PERSONAL_LIVING_EXPENSE', confidence: 0.78, taxSection: 'WEALTH_7089' };
}

export function parseBankCsvOffline(
  csvText: string,
  defaultBank: string,
  filename: string,
  taxYear: number,
): ParsedCsvResult {
  const cleanText = csvText.replace(/^\uFEFF/, '');
  const lines = cleanText.split(/\r?\n/);
  const rows = lines.map(splitCsvRow).filter((r) => r.some((c) => c.trim().length > 0));
  if (rows.length === 0) {
    throw new Error('CSV contains no readable rows.');
  }

  let headerIdx = -1;
  for (let i = 0; i < Math.min(12, rows.length); i++) {
    const cols = rows[i].map(normCol).filter(Boolean);
    const hasDate = cols.some((c) => c.includes('date'));
    const hasDesc = cols.some((c) =>
      ['narration', 'description', 'particular', 'detail', 'memo', 'remark'].some((k) => c.includes(k)),
    );
    const hasAmt = cols.some((c) =>
      ['amount', 'debit', 'credit', 'withdrawal', 'deposit'].some((k) => c.includes(k)),
    );
    if (hasDate && hasDesc && hasAmt) {
      headerIdx = i;
      break;
    }
  }
  if (headerIdx === -1) {
    throw new Error(
      'Unable to locate bank CSV header row (expected Date, Narration/Description, and Debit/Credit or Amount columns).',
    );
  }

  const preamble = `${rows.slice(0, headerIdx).map((r) => r.join(' ')).join(' ')} ${filename}`;
  let detectedBank = defaultBank.trim();
  if (!detectedBank || ['unknown', 'auto'].includes(detectedBank.toLowerCase())) {
    const matched = BANK_PATTERNS.find(([, pat]) => pat.test(preamble));
    detectedBank = matched ? matched[0] : 'Unknown';
  }

  const headers = rows[headerIdx];
  const dateI = findCol(headers, ['tx_date', 'transaction_date', 'value_date', 'posting_date', 'date']);
  const narrI = findCol(headers, ['raw_narration', 'narration', 'description', 'particulars', 'details', 'remarks', 'memo']);
  const debitI = findCol(headers, ['debit', 'withdrawal', 'dr', 'paid_out', 'outflow']);
  const creditI = findCol(headers, ['credit', 'deposit', 'cr', 'paid_in', 'inflow']);
  const amtI = findCol(headers, ['amount_pkr', 'amount', 'tx_amount']);
  const dirI = findCol(headers, ['direction', 'type', 'dr_cr', 'drcr']);
  const balI = findCol(headers, ['running_balance', 'balance', 'closing_balance', 'bal']);
  const whtI = findCol(headers, ['wht_amount', 'wht', 'tax_deducted', 'tax']);
  const sbpI = findCol(headers, ['sbp_purpose_code', 'purpose_code', 'sbp_code']);

  if (dateI === -1 || narrI === -1) {
    throw new Error('Bank CSV header missing required Date or Narration/Description column.');
  }

  const parsed: ParsedOfflineTx[] = [];
  let skipped = 0;

  for (let rIdx = headerIdx + 1; rIdx < rows.length && rIdx <= 5000; rIdx++) {
    const row = rows[rIdx];
    if (Math.max(dateI, narrI) >= row.length) {
      skipped++;
      continue;
    }
    const txDate = parseIsoDate(row[dateI] ?? '', taxYear);
    const narration = (row[narrI] ?? '').trim();
    if (!txDate || !narration) {
      skipped++;
      continue;
    }

    let amount: number | null = null;
    let direction: 'CREDIT' | 'DEBIT' | null = null;
    const drVal = debitI >= 0 ? parseAmount(row[debitI]) : null;
    const crVal = creditI >= 0 ? parseAmount(row[creditI]) : null;

    if (crVal !== null && Math.abs(crVal) > 0) {
      amount = Math.abs(crVal);
      direction = 'CREDIT';
    } else if (drVal !== null && Math.abs(drVal) > 0) {
      amount = Math.abs(drVal);
      direction = 'DEBIT';
    } else if (amtI >= 0) {
      const rawAmt = parseAmount(row[amtI]);
      if (rawAmt !== null && rawAmt !== 0) {
        amount = Math.abs(rawAmt);
        const dirStr = dirI >= 0 ? (row[dirI] ?? '').trim().toUpperCase() : '';
        if (['CR', 'CREDIT', 'C', 'IN', 'DEPOSIT'].includes(dirStr)) direction = 'CREDIT';
        else if (['DR', 'DEBIT', 'D', 'OUT', 'WITHDRAWAL'].includes(dirStr)) direction = 'DEBIT';
        else direction = rawAmt > 0 ? 'CREDIT' : 'DEBIT';
      }
    }

    if (amount === null || direction === null || amount <= 0) {
      skipped++;
      continue;
    }

    const whtVal = whtI >= 0 ? parseAmount(row[whtI]) : null;
    const balVal = balI >= 0 ? parseAmount(row[balI]) : null;
    let sbpCode = sbpI >= 0 && (row[sbpI] ?? '').trim() ? row[sbpI].trim() : null;
    if (!sbpCode) {
      const m = narration.match(/\b(9186|9185|9471)\b/);
      if (m) sbpCode = m[1];
    }

    const clf = classifyNarrationOffline(narration, direction);
    parsed.push({
      txDate,
      bankOrWallet: detectedBank,
      rawNarration: narration,
      amountPkr: amount,
      direction,
      whtAmountPkr: whtVal !== null ? Math.abs(whtVal) : 0,
      sbpPurposeCode: sbpCode,
      runningBalancePkr: balVal,
      predictedCategory: clf.category,
      confidence: clf.confidence,
      taxSection: clf.taxSection,
    });
  }

  if (parsed.length === 0) {
    throw new Error('No valid financial transactions were extracted from the CSV file.');
  }

  const issues: string[] = [];
  const balPairs = parsed
    .map((tx, idx) => ({ idx, tx }))
    .filter((x) => x.tx.runningBalancePkr !== null);
  if (balPairs.length >= 2) {
    let ascOk = 0;
    let descOk = 0;
    for (let i = 1; i < balPairs.length; i++) {
      const prev = balPairs[i - 1];
      const cur = balPairs[i];
      if (cur.idx !== prev.idx + 1) continue;
      const prevBal = prev.tx.runningBalancePkr ?? 0;
      const curBal = cur.tx.runningBalancePkr ?? 0;
      const curSigned = cur.tx.direction === 'CREDIT' ? cur.tx.amountPkr : -cur.tx.amountPkr;
      const prevSigned = prev.tx.direction === 'CREDIT' ? prev.tx.amountPkr : -prev.tx.amountPkr;
      if (Math.abs(prevBal + curSigned - curBal) <= 1.0) ascOk++;
      if (Math.abs(curBal + prevSigned - prevBal) <= 1.0) descOk++;
    }
    const reverseOrder = descOk > ascOk;
    for (let i = 1; i < balPairs.length; i++) {
      const prev = balPairs[i - 1];
      const cur = balPairs[i];
      if (cur.idx !== prev.idx + 1) continue;
      const prevBal = prev.tx.runningBalancePkr ?? 0;
      const curBal = cur.tx.runningBalancePkr ?? 0;
      const curSigned = cur.tx.direction === 'CREDIT' ? cur.tx.amountPkr : -cur.tx.amountPkr;
      const prevSigned = prev.tx.direction === 'CREDIT' ? prev.tx.amountPkr : -prev.tx.amountPkr;
      if (!reverseOrder && Math.abs(prevBal + curSigned - curBal) > 1.0) {
        issues.push(`Running balance mismatch on row ${cur.idx + 1}.`);
        break;
      }
      if (reverseOrder && Math.abs(curBal + prevSigned - prevBal) > 1.0) {
        issues.push(`Running balance mismatch on row ${cur.idx + 1}.`);
        break;
      }
    }
  }

  return {
    detectedBank,
    transactions: parsed,
    arithmeticValid: issues.length === 0,
    arithmeticIssues: issues,
    skippedRows: skipped,
  };
}

export function detectOfflineDocType(
  filename: string,
  mimeType: string,
  requestedType: string,
): string {
  const req = requestedType.trim().toUpperCase();
  if (req && req !== 'AUTO') return req;
  const low = filename.toLowerCase();
  if (low.endsWith('.csv') || mimeType.includes('csv')) return 'BANK_CSV';
  if (/(prc|9186|9471|proceeds|realization)/i.test(low)) return 'PRC';
  if (/(salary|payslip|payroll)/i.test(low)) return 'SALARY_SLIP';
  if (/(lesco|iesco|wapda|ke|electric|utility|bill)/i.test(low)) return 'UTILITY_BILL';
  if (/(ptcl|jazz|zong|telenor|ufone|nayatel|telecom|fiber)/i.test(low)) return 'TELECOM_BILL';
  if (/(donation|skmch|edhi|charity|zakat)/i.test(low)) return 'DONATION_RECEIPT';
  if (/(vps|pension|mutual)/i.test(low)) return 'VPS_STATEMENT';
  return 'RECEIPT';
}
