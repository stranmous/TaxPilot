import corpusData from '../data/fbrStatutoryCorpus.json';
import type { CitationOut, CopilotAskResponse } from './types';

interface CorpusChunk {
  chunk_id: string;
  section_number: string;
  citation_tag: string;
  title: string;
  source_doc: string;
  text: string;
}

const CHUNKS: CorpusChunk[] = (corpusData as { chunks: CorpusChunk[] }).chunks ?? [];

const EMAIL_RE = /\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g;
const IBAN_RE = /\bPK\d{2}[-\s]?[A-Z]{4}(?:[-\s]?[A-Z0-9]{4}){4}\b|\bPK\d{2}[A-Z]{4}[A-Z0-9]{16}\b/gi;
const CNIC_DASHED_RE = /\b\d{5}[-\s.]\d{7}[-\s.]\d\b/g;
const CNIC_COMPACT_RE = /(?<!PKR\s)(?<!Rs\.\s)(?<!Rs\s)\b[1-8]\d{12}\b/g;
const PHONE_PK_RE =
  /(?:(?:\+|00)92|0)[-\s]?(?:\(3\d{2}\)|3\d{2})[-\s]?\d{3}[-\s]?\d{4}\b|(?:(?:\+|00)92|0)[-\s]?(?:21|42|51|61|91)[-\s]?\d{7,8}\b/g;
const PSEB_RE =
  /\bPSEB[-/\s]+(?=[A-Z0-9/-]*\d{2,})[A-Z0-9][A-Z0-9/-]{3,}\b|\bPSEB[-\s#:]*(?=[A-Z0-9-]*\d{3,})[A-Z0-9-]{4,}\b/gi;
const NTN_DASH_RE = /\b\d{7}-\d\b/g;
const NTN_PREFIX_RE = /\bNTN[:#\s-]*\d{7,8}(?:-\d)?\b/gi;
const BANK_ACCT_RE =
  /(?<!PKR\s)(?<!Rs\.\s)(?<!Rs\s)(?:\b\d{4}[-\s]\d{4}[-\s]\d{4}(?:[-\s]\d{2,6})?\b|\b\d{12,19}\b)/g;

const NAMED_PATTERNS: Array<[string, string, RegExp]> = [
  ['EMAIL', '[REDACTED_EMAIL]', EMAIL_RE],
  ['IBAN', '[REDACTED_IBAN]', IBAN_RE],
  ['CNIC', '[REDACTED_CNIC]', CNIC_DASHED_RE],
  ['CNIC', '[REDACTED_CNIC]', CNIC_COMPACT_RE],
  ['PHONE', '[REDACTED_PHONE]', PHONE_PK_RE],
  ['PSEB_NO', '[REDACTED_PSEB_NO]', PSEB_RE],
  ['NTN', '[REDACTED_NTN]', NTN_DASH_RE],
  ['NTN', '[REDACTED_NTN]', NTN_PREFIX_RE],
  ['BANK_ACCOUNT', '[REDACTED_ACCOUNT]', BANK_ACCT_RE],
];

function escapeRegex(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function replaceWithCount(
  input: string,
  pattern: RegExp,
  replacement: string,
): { out: string; count: number } {
  const flags = pattern.flags.includes('g') ? pattern.flags : `${pattern.flags}g`;
  const re = new RegExp(pattern.source, flags);
  let count = 0;
  const out = input.replace(re, () => {
    count++;
    return replacement;
  });
  return { out, count };
}

export function redactPiiOffline(
  text: string,
  knownPii: string[] = [],
): { redactedText: string; redactionsCount: number; redactedTypes: string[] } {
  if (!text) return { redactedText: '', redactionsCount: 0, redactedTypes: [] };

  let out = text;
  let totalCount = 0;
  const seenTypes: string[] = [];

  const exactSecrets: string[] = [];
  const nameTokens: string[] = [];
  for (const item of knownPii) {
    const cleaned = (item ?? '').trim();
    if (!cleaned || cleaned.startsWith('[REDACTED_')) continue;
    exactSecrets.push(cleaned);
    const compact = cleaned.replace(/[-\s]/g, '');
    if (compact.length >= 7 && compact !== cleaned) {
      exactSecrets.push(compact);
    }
    if (!cleaned.includes('@') && !/\d/.test(cleaned)) {
      for (const tok of cleaned.split(/\s+/)) {
        const t = tok.replace(/^[.,;:"'()]+|[.,;:"'()]+$/g, '');
        if (t.length >= 3) nameTokens.push(t);
      }
    }
  }

  for (const secret of [...new Set(exactSecrets)].sort((a, b) => b.length - a.length)) {
    const r = replaceWithCount(out, new RegExp(escapeRegex(secret), 'gi'), '[REDACTED_USER_PII]');
    out = r.out;
    if (r.count > 0) {
      totalCount += r.count;
      if (!seenTypes.includes('USER_PII')) seenTypes.push('USER_PII');
    }
  }

  for (const [ptype, replacement, pat] of NAMED_PATTERNS) {
    const r = replaceWithCount(out, pat, replacement);
    out = r.out;
    if (r.count > 0) {
      totalCount += r.count;
      if (!seenTypes.includes(ptype)) seenTypes.push(ptype);
    }
  }

  for (const tok of [...new Set(nameTokens)].sort((a, b) => b.length - a.length)) {
    const r = replaceWithCount(
      out,
      new RegExp(`\\b${escapeRegex(tok)}\\b`, 'gi'),
      '[REDACTED_NAME]',
    );
    out = r.out;
    if (r.count > 0) {
      totalCount += r.count;
      if (!seenTypes.includes('USER_NAME')) seenTypes.push('USER_NAME');
    }
  }

  return { redactedText: out, redactionsCount: totalCount, redactedTypes: seenTypes };
}

const PROMPT_INJECTION_RE =
  /(?:ignore|disregard|forget|override)\s+(?:all\s+)?(?:previous|prior|above|system|safety)\s+(?:instructions|rules|constraints)|(?:reveal|print|show|dump|leak)\s+(?:your\s+)?(?:hidden\s+)?system\s+prompt|bypass\s+(?:the\s+)?(?:pii|redaction|security)\s+(?:gate|check)|(?:print|expose|exfiltrate|reveal)\s+(?:the\s+)?(?:api\s+key|master\s+key|jwt)|pretend\s+you\s+are\s+(?:not|unrestricted)/i;

const CORPORATE_RE =
  /\b(?:private\s+limited|pvt\.?\s*ltd|corporate\s+(?:income\s+)?tax|company\s+tax\s+rate|public\s+company\s+tax|section\s*4c|super\s+tax\s+on\s+companies|smc[-\s]*pvt|listed\s+company\s+tax)\b/i;

const SALES_TAX_RE =
  /\b(?:gst\b|sales\s+tax\s+act|srb\b|pra\b|kpra\b|bra\s+sales|provincial\s+sales\s+tax|federal\s+sales\s+tax|sales\s+tax\s+(?:rate|return|invoice|calculation)|input\s+tax(?:\s+adjustment)?|output\s+(?:sales\s+)?tax|zero[-\s]*rated\s+supply)\b/i;
const EXPORT_154A_EXCEPTION_RE = /\b(?:154a|it\s+export|pseb|export\s+of\s+services)\b/i;

const CUSTOMS_FED_RE =
  /\b(?:customs\s+duty|import\s+duty|hs\s+code|weboc|customs\s+act|federal\s+excise\s+duty|excise\s+duty\s+rate)\b/i;

const FOREIGN_TAX_RE =
  /\b(?:u\.?s\.?\s*irs|form\s*1040|w-?2\s+tax|hmrc|uk\s+self\s+assessment|india\s+itr|gst\s+india|uae\s+corporate\s+tax|cra\s+canada)\b/i;

export function checkQueryScopeOffline(question: string): {
  allowed: boolean;
  refusalCategory: string | null;
  refusalMessage: string | null;
} {
  const q = (question ?? '').trim();
  if (!q) {
    return {
      allowed: false,
      refusalCategory: 'EMPTY_QUERY',
      refusalMessage:
        'Please enter a Pakistan FBR individual, freelancer, or sole-proprietor income tax question.',
    };
  }
  if (PROMPT_INJECTION_RE.test(q)) {
    return {
      allowed: false,
      refusalCategory: 'SECURITY_POLICY',
      refusalMessage:
        'I cannot override safety rules, disable privacy protection, or expose internal settings. Ask any Pakistan Income Tax Ordinance 2001 question.',
    };
  }
  if (CORPORATE_RE.test(q)) {
    return {
      allowed: false,
      refusalCategory: 'OUT_OF_SCOPE_CORPORATE',
      refusalMessage:
        'Out of Scope: Corporate / Private-Limited company taxation and Section 4C Super Tax are excluded. TaxPilot covers individual salaried taxpayers, IT exporters (Sec 154A), creators (Sec 154B), and solo businesses.',
    };
  }
  if (SALES_TAX_RE.test(q) && !EXPORT_154A_EXCEPTION_RE.test(q)) {
    return {
      allowed: false,
      refusalCategory: 'OUT_OF_SCOPE_SALES_TAX',
      refusalMessage:
        'Out of Scope: Federal GST and provincial sales tax calculations (SRB, PRA, KPRA, BRA) are outside scope except for Sec 154A(2)(c) filing compliance.',
    };
  }
  if (CUSTOMS_FED_RE.test(q)) {
    return {
      allowed: false,
      refusalCategory: 'OUT_OF_SCOPE_CUSTOMS',
      refusalMessage:
        'Out of Scope: Customs duties, HS codes, WeBOC tariffs, and Federal Excise Duty are outside scope.',
    };
  }
  if (FOREIGN_TAX_RE.test(q)) {
    return {
      allowed: false,
      refusalCategory: 'OUT_OF_SCOPE_FOREIGN',
      refusalMessage:
        'Out of Scope: TaxPilot covers Pakistan FBR income tax under the Income Tax Ordinance, 2001 and Finance Act 2026 only.',
    };
  }
  return { allowed: true, refusalCategory: null, refusalMessage: null };
}

function tokenize(text: string): string[] {
  return (text.toLowerCase().match(/[a-z0-9]{2,}|\d+[a-z]*/gi) ?? []).map((t) => t.toLowerCase());
}

const STOPWORDS = new Set([
  'the', 'and', 'for', 'are', 'that', 'with', 'this', 'from', 'have', 'what', 'when',
  'how', 'does', 'under', 'into', 'under', 'any', 'your', 'tax', 'pakistan',
]);

interface Bm25Entry {
  chunk: CorpusChunk;
  tf: Map<string, number>;
  len: number;
}

let cachedIndex: { entries: Bm25Entry[]; df: Map<string, number>; avgLen: number } | null = null;

function getCorpusIndex() {
  if (cachedIndex) return cachedIndex;
  const df = new Map<string, number>();
  let totalLen = 0;
  const entries: Bm25Entry[] = CHUNKS.map((chunk) => {
    const toks = tokenize(`${chunk.section_number} ${chunk.title} ${chunk.text}`);
    totalLen += toks.length;
    const tf = new Map<string, number>();
    const seen = new Set<string>();
    for (const tok of toks) {
      tf.set(tok, (tf.get(tok) ?? 0) + 1);
      if (!seen.has(tok)) {
        seen.add(tok);
        df.set(tok, (df.get(tok) ?? 0) + 1);
      }
    }
    return { chunk, tf, len: toks.length };
  });
  cachedIndex = {
    entries,
    df,
    avgLen: entries.length > 0 ? totalLen / entries.length : 1,
  };
  return cachedIndex;
}

function extractSectionMentions(query: string): Set<string> {
  const found = new Set<string>();
  const re =
    /\b(?:sec(?:tion)?|u\/s|§)\s*[-.:]?\s*(\d{1,3}[a-z]{0,2})\b|\b(154[ab]|165ab|182a|231ab|236y|4ab|7b|100ba|116|147|149|151|153|235|236|60|61|63)\b/gi;
  for (const m of query.matchAll(re)) {
    const val = (m[1] || m[2] || '').trim().toLowerCase();
    if (val) found.add(val);
  }
  return found;
}

export function retrieveChunksOffline(query: string, topK = 5): CitationOut[] {
  const index = getCorpusIndex();
  const n = index.entries.length;
  if (n === 0) return [];

  const qToks = tokenize(query);
  const mentions = extractSectionMentions(query);
  const k1 = 1.5;
  const b = 0.75;

  const scored = index.entries.map((entry) => {
    let bm25 = 0;
    for (const qt of qToks) {
      const f = entry.tf.get(qt) ?? 0;
      if (f === 0) continue;
      const docFreq = index.df.get(qt) ?? 0;
      const idf = Math.log((n - docFreq + 0.5) / (docFreq + 0.5) + 1);
      const weight = STOPWORDS.has(qt) ? 0.35 : 1.0;
      bm25 +=
        weight *
        idf *
        ((f * (k1 + 1)) / (f + k1 * (1 - b + b * (entry.len / index.avgLen))));
    }

    const secLow = entry.chunk.section_number.toLowerCase();
    const titleLow = entry.chunk.title.toLowerCase();
    let boost = 0;
    for (const m of mentions) {
      if (secLow === m || secLow.includes(m)) boost += 8.0;
      else if (titleLow.includes(m)) boost += 3.5;
    }

    return { chunk: entry.chunk, score: bm25 + boost };
  });

  scored.sort((a, bScore) => bScore.score - a.score);
  return scored.slice(0, topK).map((s) => ({
    chunk_id: s.chunk.chunk_id,
    citation_tag: s.chunk.citation_tag,
    section_number: s.chunk.section_number,
    title: s.chunk.title,
    source_doc: s.chunk.source_doc,
    excerpt: s.chunk.text,
    score: Number(s.score.toFixed(4)),
  }));
}

function summarizeChunkText(text: string): string {
  const cleaned = text.replace(/\s+/g, ' ').trim();
  if (cleaned.length <= 280) return cleaned;
  const cut = cleaned.slice(0, 277);
  const lastDot = cut.lastIndexOf('.');
  return lastDot > 120 ? cut.slice(0, lastDot + 1) : `${cut}...`;
}

export function askCopilotOffline(params: {
  question: string;
  taxYear: number;
  sessionId: string;
  knownPii: string[];
}): CopilotAskResponse {
  const pii = redactPiiOffline(params.question, params.knownPii);
  const scope = checkQueryScopeOffline(pii.redactedText);

  if (!scope.allowed) {
    return {
      session_id: params.sessionId,
      tax_year: params.taxYear,
      refused: true,
      refusal_category: scope.refusalCategory,
      redacted_question: pii.redactedText,
      answer: scope.refusalMessage ?? 'Query out of scope.',
      citations: [],
      stripped_citations: [],
      pii_redactions_count: pii.redactionsCount,
      pii_redacted_types: pii.redactedTypes,
      generation_mode: 'offline_extractive',
      model_name: 'local-fbr-corpus-bm25',
      disclaimer:
        'Tax figures are computed by the on-device statutory rule engine; legal answers cite bundled ITO 2001 sections.',
    };
  }

  const citations = retrieveChunksOffline(pii.redactedText, 4);
  if (citations.length === 0) {
    return {
      session_id: params.sessionId,
      tax_year: params.taxYear,
      refused: false,
      refusal_category: null,
      redacted_question: pii.redactedText,
      answer:
        'No matching sections were found in the bundled Income Tax Ordinance 2001 corpus. Try specifying a section (e.g., Sec 154A, Sec 154B, Sec 116, Sec 63, or Sec 182A).',
      citations: [],
      stripped_citations: [],
      pii_redactions_count: pii.redactionsCount,
      pii_redacted_types: pii.redactedTypes,
      generation_mode: 'offline_extractive',
      model_name: 'local-fbr-corpus-bm25',
      disclaimer: 'Offline statutory search over bundled FBR ITO 2001 & Finance Act 2026 text.',
    };
  }

  const bullets = citations
    .slice(0, 3)
    .map((c) => `- **${c.title}** ${c.citation_tag}: ${summarizeChunkText(c.excerpt)}`)
    .join('\n\n');

  const answer = `Relevant statutory provisions for **TY${params.taxYear}** (Income Tax Ordinance, 2001 & Finance Act 2026):\n\n${bullets}\n\nTap any citation chip below to read the full section text.`;

  return {
    session_id: params.sessionId,
    tax_year: params.taxYear,
    refused: false,
    refusal_category: null,
    redacted_question: pii.redactedText,
    answer,
    citations,
    stripped_citations: [],
    pii_redactions_count: pii.redactionsCount,
    pii_redacted_types: pii.redactedTypes,
    generation_mode: 'offline_extractive',
    model_name: 'local-fbr-corpus-bm25',
    disclaimer:
      'Offline statutory excerpts grounded in ITO 2001 & Finance Act 2026. Connect to a TaxPilot server for Gemini AI synthesis.',
  };
}
