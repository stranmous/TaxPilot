import type { TaxCategory, TaxpayerSegment } from "./types";

export const TAX_CATEGORIES: { value: TaxCategory; label: string; section: string }[] = [
  { value: "IT_EXPORT_FX_154A", label: "IT / Software Export FX", section: "Sec 154A" },
  { value: "SALARY", label: "Salary Income", section: "Sec 12 / 149" },
  { value: "CREATOR_INCOME_154B", label: "Digital Creator Payout", section: "Sec 154B" },
  { value: "LOCAL_SERVICE_153", label: "Local Service Fee", section: "Sec 153(1)(b)" },
  { value: "PROFIT_ON_DEBT_151", label: "Bank Profit on Debt", section: "Sec 7B / 151" },
  { value: "BUSINESS_EXPENSE", label: "Business Expense", section: "Sec 18 / 21" },
  { value: "PERSONAL_LIVING_EXPENSE", label: "Personal Living", section: "Sec 116(1)(d)" },
  { value: "UTILITY_BILL_235", label: "Electricity Bill WHT", section: "Sec 235" },
  { value: "TELECOM_BILL_236", label: "Telecom / Internet WHT", section: "Sec 236" },
  { value: "CASH_WITHDRAWAL_231AB", label: "Cash Withdrawal", section: "Sec 231AB" },
  { value: "CHARITABLE_DONATION_61", label: "Charitable Donation", section: "Sec 61" },
  { value: "VPS_PENSION_63", label: "VPS Pension Contribution", section: "Sec 63" },
];

export const SEGMENT_LABELS: Record<TaxpayerSegment, string> = {
  FREELANCER_IT: "Freelancer / IT Exporter",
  SALARIED: "Salaried Individual",
  SOLO_BUSINESS_MIXED: "Mixed-Income & Sole Business",
  CREATOR: "Digital & Social Media Creator",
};

export const DEMO_PERSONAS = [
  {
    key: "freelancer_it",
    email: "hamza.freelancer@taxpilot.pk",
    password: "DemoPass123!",
    name: "Hamza Tariq",
    city: "Lahore",
    segment: "FREELANCER_IT" as TaxpayerSegment,
    badge: "PSEB 0.25% FTR",
    summary: "Rs 8.4M IT exports · Linked e-PRCs · Reconciled Sec 116 wealth",
  },
  {
    key: "salaried_exec",
    email: "ayesha.salaried@taxpilot.pk",
    password: "DemoPass123!",
    name: "Ayesha Noor",
    city: "Karachi",
    segment: "SALARIED" as TaxpayerSegment,
    badge: "TY27 0% Surcharge",
    summary: "Rs 11.4M salary · Sec 60/61/63 credits · TY2026 vs TY2027",
  },
  {
    key: "mixed_creator",
    email: "bilal.mixed@taxpilot.pk",
    password: "DemoPass123!",
    name: "Bilal Qureshi",
    city: "Islamabad",
    segment: "SOLO_BUSINESS_MIXED" as TaxpayerSegment,
    badge: "Mixed Income + Alerts",
    summary: "Sec 153 consulting, Sec 154B creator income & quarterly deadlines",
  },
];

export function toNum(val: string | number | null | undefined): number {
  if (val === null || val === undefined || val === "") return 0;
  const n = typeof val === "number" ? val : Number(val);
  return Number.isFinite(n) ? n : 0;
}

export function formatPkr(val: string | number | null | undefined, decimals = 0): string {
  const num = toNum(val);
  return `PKR ${num.toLocaleString("en-PK", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })}`;
}

export function formatCompactPkr(val: string | number | null | undefined): string {
  const num = toNum(val);
  const abs = Math.abs(num);
  if (abs >= 1_000_000) return `Rs ${(num / 1_000_000).toFixed(2)}M`;
  if (abs >= 1_000) return `Rs ${(num / 1_000).toFixed(0)}k`;
  return `Rs ${num.toFixed(0)}`;
}

export function formatPct(val: number | string | null | undefined, decimals = 1): string {
  const num = toNum(val);
  return `${num.toFixed(decimals)}%`;
}

export function getCategoryLabel(cat: string | null | undefined): string {
  if (!cat) return "Unclassified";
  const match = TAX_CATEGORIES.find((c) => c.value === cat);
  return match ? match.label : cat.replace(/_/g, " ");
}

const DOC_TYPE_LABELS: Record<string, string> = {
  BANK_CSV: "Bank Statement (CSV)",
  PRC: "Bank e-PRC",
  SALARY_SLIP: "Salary Slip",
  UTILITY_BILL: "Utility Bill",
  TELECOM_BILL: "Telecom Bill",
  DONATION_RECEIPT: "Donation Receipt",
  VPS_STATEMENT: "VPS Statement",
  RECEIPT: "Receipt",
  UNKNOWN: "Document",
};

const OCR_STATUS_LABELS: Record<string, string> = {
  VERIFIED: "Verified",
  DUPLICATE: "Duplicate",
  NEEDS_REVIEW: "Needs Review",
  FAILED: "Failed",
  PENDING: "Pending",
};

export function formatClassification(cls: string | null | undefined): string {
  if (cls === "SALARIED") return "Salaried";
  if (cls === "NON_SALARIED") return "Non-Salaried";
  if (!cls) return "Unknown";
  return cls
    .toLowerCase()
    .replace(/_/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export function formatDocType(docType: string | null | undefined): string {
  if (!docType) return "Document";
  return (
    DOC_TYPE_LABELS[docType] ??
    docType
      .toLowerCase()
      .replace(/_/g, " ")
      .replace(/\b\w/g, (ch) => ch.toUpperCase())
  );
}

export function formatOcrStatus(status: string | null | undefined): string {
  if (!status) return "Pending";
  return (
    OCR_STATUS_LABELS[status] ??
    status
      .toLowerCase()
      .replace(/_/g, " ")
      .replace(/\b\w/g, (ch) => ch.toUpperCase())
  );
}

export function formatTaxSection(sec: string | null | undefined): string {
  if (!sec || sec === "NONE") return "—";
  if (sec === "WEALTH_7089") return "Personal (7089)";
  if (sec === "DEDUCTIBLE_18") return "Sec 18 Expense";
  return sec.startsWith("Sec ") ? sec : `Sec ${sec}`;
}

export function severityClasses(severity: string): string {
  switch (severity) {
    case "CRITICAL":
    case "HIGH":
      return "bg-red-50 text-red-800 border-red-200";
    case "MEDIUM":
      return "bg-amber-50 text-amber-800 border-amber-200";
    default:
      return "bg-emerald-50 text-emerald-800 border-emerald-200";
  }
}
