import type {
  LatestRiskAssessmentOut,
  SlabHeadroom,
  TaxComputationInput,
  TaxComputationResult,
  TaxForecastResponse,
  TaxpayerSegment,
  TraceStep,
  WealthReconciliationResult,
} from './types';

export interface TaxSlabRule {
  lowerBound: number;
  upperBound: number | null;
  fixedTax: number;
  rate: number;
  label: string;
}

export interface TaxYearRules {
  taxYear: number;
  ruleVersion: string;
  financeAct: string;
  returnDueDate: string;
  salariedThresholdRatio: number;
  salariedSlabs: TaxSlabRule[];
  nonSalariedSlabs: TaxSlabRule[];
  salariedSurchargeThreshold: number;
  salariedSurchargeRate: number;
  nonSalariedSurchargeThreshold: number;
  nonSalariedSurchargeRate: number;
  sec154aPsebRate: number;
  sec154aNonPsebRate: number;
  sec154bEnabled: boolean;
  sec154bAtlRate: number;
  sec154bNonAtlRate: number;
  sec7bFtrLimit: number;
  sec151BankAtlRate: number;
  sec151BankNonAtlRate: number;
  sec151OtherAtlRate: number;
  sec151OtherNonAtlRate: number;
  sec153IndProfAtlRate: number;
  sec153IndProfNonAtlRate: number;
  sec153OtherServicesAtlRate: number;
  sec153OtherServicesNonAtlRate: number;
  sec153SpecifiedServicesAtlRate: number;
  sec153SpecifiedServicesNonAtlRate: number;
  sec231abAtlRate: number;
  sec231abNonAtlRate: number;
  sec236yAtlRate: number;
  sec236yNonAtlRate: number;
  sec61MaxRatio: number;
  sec61AssociateMaxRatio: number;
  sec63MaxRatio: number;
  sec182aIndividualSurcharge: number;
}

export type FullTaxComputationInput = TaxComputationInput & {
  local_services_153_category?: string;
  donation_to_associate?: boolean;
  wht_154a_paid_pkr?: string | number | null;
  wht_154b_paid_pkr?: string | number | null;
  wht_153_paid_pkr?: string | number | null;
  wht_151_paid_pkr?: string | number | null;
  wht_231ab_cash_paid_pkr?: string | number | null;
  cash_withdrawn_excess_50k_days_pkr?: string | number;
  wht_236y_foreign_card_paid_pkr?: string | number | null;
  foreign_card_spend_pkr?: string | number;
  prior_year_non_salary_taxable_income_pkr?: string | number;
  prior_year_assessed_tax_pkr?: string | number;
};

export interface ForecasterHorizonModel {
  cutoff_month: number;
  scaler_mean: number[];
  scaler_scale: number[];
  ridge_coef: number[];
  ridge_intercept: number;
  conformal_q80_rel: number;
  conformal_q95_rel: number;
}

export interface ForecasterModelBundle {
  version: string;
  segments: TaxpayerSegment[];
  cumulative_shares: Record<string, Record<string, number>>;
  horizon_models: Record<string, ForecasterHorizonModel>;
}

const RULES_BY_YEAR: Record<number, TaxYearRules> = {
  2026: {
    taxYear: 2026,
    ruleVersion: 'FBR-TY2026-FA2025-v1',
    financeAct: 'Finance Act, 2025',
    returnDueDate: '2026-09-30',
    salariedThresholdRatio: 0.75,
    salariedSlabs: [
      { lowerBound: 0, upperBound: 600000, fixedTax: 0, rate: 0, label: 'Up to Rs 600,000 (0%)' },
      { lowerBound: 600000, upperBound: 1200000, fixedTax: 0, rate: 0.01, label: 'Rs 600,001 - 1,200,000 (1%)' },
      { lowerBound: 1200000, upperBound: 2200000, fixedTax: 6000, rate: 0.11, label: 'Rs 1,200,001 - 2,200,000 (11%)' },
      { lowerBound: 2200000, upperBound: 3200000, fixedTax: 116000, rate: 0.23, label: 'Rs 2,200,001 - 3,200,000 (23%)' },
      { lowerBound: 3200000, upperBound: 4100000, fixedTax: 346000, rate: 0.30, label: 'Rs 3,200,001 - 4,100,000 (30%)' },
      { lowerBound: 4100000, upperBound: null, fixedTax: 616000, rate: 0.35, label: 'Above Rs 4,100,000 (35%)' },
    ],
    nonSalariedSlabs: [
      { lowerBound: 0, upperBound: 600000, fixedTax: 0, rate: 0, label: 'Up to Rs 600,000 (0%)' },
      { lowerBound: 600000, upperBound: 1200000, fixedTax: 0, rate: 0.15, label: 'Rs 600,001 - 1,200,000 (15%)' },
      { lowerBound: 1200000, upperBound: 1600000, fixedTax: 90000, rate: 0.20, label: 'Rs 1,200,001 - 1,600,000 (20%)' },
      { lowerBound: 1600000, upperBound: 3200000, fixedTax: 170000, rate: 0.30, label: 'Rs 1,600,001 - 3,200,000 (30%)' },
      { lowerBound: 3200000, upperBound: 5600000, fixedTax: 650000, rate: 0.40, label: 'Rs 3,200,001 - 5,600,000 (40%)' },
      { lowerBound: 5600000, upperBound: null, fixedTax: 1610000, rate: 0.45, label: 'Above Rs 5,600,000 (45%)' },
    ],
    salariedSurchargeThreshold: 10000000,
    salariedSurchargeRate: 0.09,
    nonSalariedSurchargeThreshold: 10000000,
    nonSalariedSurchargeRate: 0.10,
    sec154aPsebRate: 0.0025,
    sec154aNonPsebRate: 0.01,
    sec154bEnabled: false,
    sec154bAtlRate: 0,
    sec154bNonAtlRate: 0,
    sec7bFtrLimit: 5000000,
    sec151BankAtlRate: 0.20,
    sec151BankNonAtlRate: 0.40,
    sec151OtherAtlRate: 0.15,
    sec151OtherNonAtlRate: 0.30,
    sec153IndProfAtlRate: 0.15,
    sec153IndProfNonAtlRate: 0.30,
    sec153OtherServicesAtlRate: 0.11,
    sec153OtherServicesNonAtlRate: 0.22,
    sec153SpecifiedServicesAtlRate: 0.06,
    sec153SpecifiedServicesNonAtlRate: 0.12,
    sec231abAtlRate: 0,
    sec231abNonAtlRate: 0.008,
    sec236yAtlRate: 0.05,
    sec236yNonAtlRate: 0.10,
    sec61MaxRatio: 0.30,
    sec61AssociateMaxRatio: 0.15,
    sec63MaxRatio: 0.20,
    sec182aIndividualSurcharge: 1000,
  },
  2027: {
    taxYear: 2027,
    ruleVersion: 'FBR-TY2027-FA2026-v1',
    financeAct: 'Finance Act, 2026',
    returnDueDate: '2027-09-30',
    salariedThresholdRatio: 0.75,
    salariedSlabs: [
      { lowerBound: 0, upperBound: 600000, fixedTax: 0, rate: 0, label: 'Up to Rs 600,000 (0%)' },
      { lowerBound: 600000, upperBound: 1200000, fixedTax: 0, rate: 0.01, label: 'Rs 600,001 - 1,200,000 (1%)' },
      { lowerBound: 1200000, upperBound: 2200000, fixedTax: 6000, rate: 0.11, label: 'Rs 1,200,001 - 2,200,000 (11%)' },
      { lowerBound: 2200000, upperBound: 3200000, fixedTax: 116000, rate: 0.20, label: 'Rs 2,200,001 - 3,200,000 (20%)' },
      { lowerBound: 3200000, upperBound: 4100000, fixedTax: 316000, rate: 0.25, label: 'Rs 3,200,001 - 4,100,000 (25%)' },
      { lowerBound: 4100000, upperBound: 5600000, fixedTax: 541000, rate: 0.29, label: 'Rs 4,100,001 - 5,600,000 (29%)' },
      { lowerBound: 5600000, upperBound: 7000000, fixedTax: 976000, rate: 0.32, label: 'Rs 5,600,001 - 7,000,000 (32%)' },
      { lowerBound: 7000000, upperBound: null, fixedTax: 1424000, rate: 0.35, label: 'Above Rs 7,000,000 (35%)' },
    ],
    nonSalariedSlabs: [
      { lowerBound: 0, upperBound: 600000, fixedTax: 0, rate: 0, label: 'Up to Rs 600,000 (0%)' },
      { lowerBound: 600000, upperBound: 1200000, fixedTax: 0, rate: 0.15, label: 'Rs 600,001 - 1,200,000 (15%)' },
      { lowerBound: 1200000, upperBound: 1600000, fixedTax: 90000, rate: 0.20, label: 'Rs 1,200,001 - 1,600,000 (20%)' },
      { lowerBound: 1600000, upperBound: 3200000, fixedTax: 170000, rate: 0.30, label: 'Rs 1,600,001 - 3,200,000 (30%)' },
      { lowerBound: 3200000, upperBound: 5600000, fixedTax: 650000, rate: 0.40, label: 'Rs 3,200,001 - 5,600,000 (40%)' },
      { lowerBound: 5600000, upperBound: null, fixedTax: 1610000, rate: 0.45, label: 'Above Rs 5,600,000 (45%)' },
    ],
    salariedSurchargeThreshold: 10000000,
    salariedSurchargeRate: 0,
    nonSalariedSurchargeThreshold: 10000000,
    nonSalariedSurchargeRate: 0.10,
    sec154aPsebRate: 0.0025,
    sec154aNonPsebRate: 0.01,
    sec154bEnabled: true,
    sec154bAtlRate: 0.05,
    sec154bNonAtlRate: 0.10,
    sec7bFtrLimit: 5000000,
    sec151BankAtlRate: 0.20,
    sec151BankNonAtlRate: 0.40,
    sec151OtherAtlRate: 0.15,
    sec151OtherNonAtlRate: 0.30,
    sec153IndProfAtlRate: 0.15,
    sec153IndProfNonAtlRate: 0.30,
    sec153OtherServicesAtlRate: 0.14,
    sec153OtherServicesNonAtlRate: 0.28,
    sec153SpecifiedServicesAtlRate: 0.07,
    sec153SpecifiedServicesNonAtlRate: 0.14,
    sec231abAtlRate: 0,
    sec231abNonAtlRate: 0.008,
    sec236yAtlRate: 0.005,
    sec236yNonAtlRate: 0.01,
    sec61MaxRatio: 0.30,
    sec61AssociateMaxRatio: 0.15,
    sec63MaxRatio: 0.20,
    sec182aIndividualSurcharge: 25000,
  },
};

export function dNum(v: unknown, fallback = 0): number {
  if (v === null || v === undefined || v === '') return fallback;
  const n = typeof v === 'number' ? v : Number(v);
  return Number.isFinite(n) ? n : fallback;
}

export function q2(val: number): number {
  if (!Number.isFinite(val)) return 0;
  const sign = val < 0 ? -1 : 1;
  const absScaled = Math.abs(val) * 100;
  const res = (Math.floor(absScaled + 0.5 + 1e-8) / 100) * sign;
  return Object.is(res, -0) ? 0 : res;
}

export function fmt2(val: number): string {
  const r = q2(val);
  return (r === 0 ? 0 : r).toFixed(2);
}

export function fmtComma2(val: number): string {
  return q2(val).toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function applySlabs(
  taxableIncome: number,
  slabs: TaxSlabRule[],
): { slabTax: number; headroom: SlabHeadroom } {
  if (taxableIncome <= 0) {
    const first = slabs[0];
    const next = slabs.length > 1 ? slabs[1] : null;
    return {
      slabTax: 0,
      headroom: {
        current_slab_label: first.label,
        current_marginal_rate: first.rate.toFixed(2),
        next_slab_threshold_pkr: first.upperBound !== null ? fmt2(first.upperBound) : null,
        distance_to_next_slab_pkr: first.upperBound !== null ? fmt2(first.upperBound) : null,
        next_marginal_rate: next ? next.rate.toFixed(2) : null,
      },
    };
  }

  for (let i = 0; i < slabs.length; i++) {
    const s = slabs[i];
    if (s.upperBound === null || taxableIncome <= s.upperBound) {
      const tax = q2(s.fixedTax + (taxableIncome - s.lowerBound) * s.rate);
      const next = i + 1 < slabs.length ? slabs[i + 1] : null;
      const dist = s.upperBound !== null ? q2(s.upperBound - taxableIncome) : null;
      return {
        slabTax: tax,
        headroom: {
          current_slab_label: s.label,
          current_marginal_rate: s.rate.toFixed(2),
          next_slab_threshold_pkr: s.upperBound !== null ? fmt2(s.upperBound) : null,
          distance_to_next_slab_pkr: dist !== null ? fmt2(dist) : null,
          next_marginal_rate: next ? next.rate.toFixed(2) : null,
        },
      };
    }
  }

  const last = slabs[slabs.length - 1];
  return {
    slabTax: q2(last.fixedTax + (taxableIncome - last.lowerBound) * last.rate),
    headroom: {
      current_slab_label: last.label,
      current_marginal_rate: last.rate.toFixed(2),
      next_slab_threshold_pkr: null,
      distance_to_next_slab_pkr: null,
      next_marginal_rate: null,
    },
  };
}

function getSec153Rate(rules: TaxYearRules, cat: string, isAtl: boolean): number {
  if (cat === 'IND_PROF') return isAtl ? rules.sec153IndProfAtlRate : rules.sec153IndProfNonAtlRate;
  if (cat === 'SPECIFIED_SERVICES') {
    return isAtl ? rules.sec153SpecifiedServicesAtlRate : rules.sec153SpecifiedServicesNonAtlRate;
  }
  return isAtl ? rules.sec153OtherServicesAtlRate : rules.sec153OtherServicesNonAtlRate;
}

export function calculateTaxOffline(inp: FullTaxComputationInput): TaxComputationResult {
  const rules = RULES_BY_YEAR[inp.tax_year] ?? RULES_BY_YEAR[2027];
  const trace: TraceStep[] = [];
  const warnings: string[] = [];

  if (!inp.is_atl_filer) {
    warnings.push(
      `Non-ATL filer: Tenth Schedule +100% penalty WHT applies to non-exempt sections, and late filing carries Rs ${rules.sec182aIndividualSurcharge.toLocaleString('en-US')} ATL restoration surcharge (Sec 182A).`,
    );
  }

  const exportsIt = q2(dNum(inp.exports_it_fx_pkr));
  const exportsOther = q2(dNum(inp.exports_other_fx_pkr));
  const exportsExp = q2(dNum(inp.exports_expenses_pkr));
  const it154aRate = inp.is_pseb_registered ? rules.sec154aPsebRate : rules.sec154aNonPsebRate;
  const other154aRate = rules.sec154aNonPsebRate;

  const it154aFtrEligible =
    !inp.opt_out_154a_ftr &&
    inp.sec154a_return_and_wht_filed &&
    (inp.is_pseb_registered || inp.sales_tax_compliant_flag);
  const other154aFtrEligible =
    !inp.opt_out_154a_ftr &&
    inp.sec154a_return_and_wht_filed &&
    inp.sales_tax_compliant_flag;

  const statutory154aWht = q2(exportsIt * it154aRate + exportsOther * other154aRate);
  const actual154aWht =
    inp.wht_154a_paid_pkr !== null && inp.wht_154a_paid_pkr !== undefined
      ? q2(dNum(inp.wht_154a_paid_pkr))
      : statutory154aWht;

  let ftr154aIncome = 0;
  let ftr154aTax = 0;
  let normal154aGross = 0;
  let adj154aWht = 0;
  const totalExports = q2(exportsIt + exportsOther);

  if (totalExports > 0) {
    if (exportsIt > 0 && it154aFtrEligible) {
      ftr154aIncome = q2(ftr154aIncome + exportsIt);
      ftr154aTax = q2(ftr154aTax + q2(exportsIt * it154aRate));
    } else if (exportsIt > 0) {
      normal154aGross = q2(normal154aGross + exportsIt);
    }

    if (exportsOther > 0 && other154aFtrEligible) {
      ftr154aIncome = q2(ftr154aIncome + exportsOther);
      ftr154aTax = q2(ftr154aTax + q2(exportsOther * other154aRate));
    } else if (exportsOther > 0) {
      normal154aGross = q2(normal154aGross + exportsOther);
    }

    if (normal154aGross > 0) {
      adj154aWht = q2(actual154aWht * (normal154aGross / totalExports));
      if (!inp.opt_out_154a_ftr) {
        warnings.push(
          'Part/all of Sec 154A exports failed Sec 154A(2) conditions (e.g., sales tax or WHT statement) and routed into Normal Tax Regime.',
        );
      }
    }
  }

  let normal154aNet = 0;
  if (normal154aGross > 0) {
    const shareExp = q2(exportsExp * (normal154aGross / totalExports));
    normal154aNet = Math.max(0, q2(normal154aGross - shareExp));
  }

  trace.push({
    step_id: 'S1_154A',
    label: 'Section 154A Export of Services Routing',
    statutory_ref: 'Sec 154A & First Sched. Pt III Div IVA',
    formula: `IT exports Rs ${fmtComma2(exportsIt)} × ${(it154aRate * 100).toFixed(2)}% + Other exports Rs ${fmtComma2(exportsOther)} × ${(other154aRate * 100).toFixed(2)}%`,
    amount_pkr: fmt2(ftr154aTax),
    notes: `Final tax income: Rs ${fmtComma2(ftr154aIncome)} · Normal regime net: Rs ${fmtComma2(normal154aNet)} · WHT deducted: Rs ${fmtComma2(actual154aWht)}`,
  });

  // Step 2: Section 154B
  const creatorGross = q2(dNum(inp.creator_income_154b_gross_pkr));
  const creatorExp = q2(dNum(inp.creator_expenses_pkr));
  if (creatorGross > 0 && !rules.sec154bEnabled) {
    warnings.push(
      `Sec 154B was introduced in Finance Act 2026 (TY2027); in TY${rules.taxYear} creator income is taxed under Normal Business Regime with 0% Sec 154B WHT.`,
    );
  }
  const rate154b = rules.sec154bEnabled
    ? inp.is_atl_filer
      ? rules.sec154bAtlRate
      : rules.sec154bNonAtlRate
    : 0;
  const statutory154bWht = q2(creatorGross * rate154b);
  const actual154bWht =
    inp.wht_154b_paid_pkr !== null && inp.wht_154b_paid_pkr !== undefined
      ? q2(dNum(inp.wht_154b_paid_pkr))
      : statutory154bWht;

  let ftr154bIncome = 0;
  let ftr154bTax = 0;
  let normal154bNet = 0;
  if (creatorGross > 0) {
    if (!inp.is_resident && rules.sec154bEnabled) {
      ftr154bIncome = creatorGross;
      ftr154bTax = q2(creatorGross * rate154b);
    } else {
      normal154bNet = Math.max(0, q2(creatorGross - creatorExp));
    }
  }
  const regime154b = !inp.is_resident && rules.sec154bEnabled
    ? 'Non-Resident FTR'
    : rules.sec154bEnabled
      ? 'Resident Minimum Tax'
      : 'Normal Business Regime (Pre-154B)';

  trace.push({
    step_id: 'S2_154B',
    label: 'Section 154B Creator Income Routing',
    statutory_ref: 'Sec 154B(3) & First Sched. Pt III Div IIIAB',
    formula: `Gross Rs ${fmtComma2(creatorGross)} × ${(rate154b * 100).toFixed(2)}% (${regime154b})`,
    amount_pkr: fmt2(actual154bWht),
    notes: `Normal regime net: Rs ${fmtComma2(normal154bNet)}`,
  });

  // Step 3: Profit on Debt (Sec 7B / 151)
  const podBank = q2(dNum(inp.profit_on_debt_bank_pkr));
  const podOther = q2(dNum(inp.profit_on_debt_other_pkr));
  const totalPod = q2(podBank + podOther);
  const bankPodRate = inp.is_atl_filer ? rules.sec151BankAtlRate : rules.sec151BankNonAtlRate;
  const otherPodRate = inp.is_atl_filer ? rules.sec151OtherAtlRate : rules.sec151OtherNonAtlRate;
  const statutoryPodTax = q2(podBank * bankPodRate + podOther * otherPodRate);
  const actual151Wht =
    inp.wht_151_paid_pkr !== null && inp.wht_151_paid_pkr !== undefined
      ? q2(dNum(inp.wht_151_paid_pkr))
      : statutoryPodTax;

  let ftr7bIncome = 0;
  let ftr7bTax = 0;
  let normalPodIncome = 0;
  let minTax151Floor = 0;
  if (totalPod > 0) {
    if (totalPod <= rules.sec7bFtrLimit) {
      ftr7bIncome = totalPod;
      ftr7bTax = statutoryPodTax;
    } else {
      normalPodIncome = totalPod;
      minTax151Floor = actual151Wht;
    }
  }

  trace.push({
    step_id: 'S3_7B_151',
    label: 'Section 7B / 151 Profit on Debt',
    statutory_ref: 'Sec 7B(3)(b) & Sec 151(3)',
    formula: `Bank Rs ${fmtComma2(podBank)} × ${(bankPodRate * 100).toFixed(2)}% + Other Rs ${fmtComma2(podOther)} × ${(otherPodRate * 100).toFixed(2)}%`,
    amount_pkr: fmt2(ftr7bIncome > 0 ? ftr7bTax : minTax151Floor),
    notes: totalPod <= rules.sec7bFtrLimit ? 'FTR separate block (<= Rs 5M)' : 'Normal income + Minimum Tax (> Rs 5M)',
  });

  // Step 4: Local services Sec 153(1)(b) & other local business
  const gross153 = q2(dNum(inp.local_services_153_gross_pkr));
  const rate153 = getSec153Rate(rules, inp.local_services_153_category || 'IND_PROF', inp.is_atl_filer);
  const statutory153Wht = q2(gross153 * rate153);
  const actual153Wht =
    inp.wht_153_paid_pkr !== null && inp.wht_153_paid_pkr !== undefined
      ? q2(dNum(inp.wht_153_paid_pkr))
      : statutory153Wht;
  const grossOtherBiz = q2(dNum(inp.local_business_other_gross_pkr));
  const localExp = q2(dNum(inp.local_business_expenses_pkr));
  const grossLocalBiz = q2(gross153 + grossOtherBiz);
  const netLocalBiz = Math.max(0, q2(grossLocalBiz - localExp));
  const net153Income =
    grossLocalBiz > 0 && gross153 > 0 ? q2(netLocalBiz * (gross153 / grossLocalBiz)) : 0;

  // Step 5: Aggregate normal taxable income & 75% salary test
  const salaryIncome = q2(dNum(inp.salary_income_pkr));
  const otherTaxable = q2(dNum(inp.other_taxable_income_pkr));
  const normalTotalIncome = q2(
    salaryIncome + normal154aNet + normal154bNet + netLocalBiz + normalPodIncome + otherTaxable,
  );
  const zakatDed = Math.min(normalTotalIncome, q2(dNum(inp.zakat_deductible_pkr)));
  const normalTaxableIncome = Math.max(0, q2(normalTotalIncome - zakatDed));

  const salaryRatio = normalTaxableIncome > 0 ? salaryIncome / normalTaxableIncome : 0;
  const isSalaried = normalTaxableIncome > 0 && salaryRatio > rules.salariedThresholdRatio;
  const classification: 'SALARIED' | 'NON_SALARIED' = isSalaried ? 'SALARIED' : 'NON_SALARIED';
  const classLabel = isSalaried ? 'Salaried' : 'Non-Salaried';

  trace.push({
    step_id: 'S4_CLASSIFY',
    label: 'Normal Taxable Income & 75% Salaried Classification',
    statutory_ref: 'First Sched. Pt I Div I Clause (2)',
    formula: `Salary Rs ${fmtComma2(salaryIncome)} ÷ Taxable Rs ${fmtComma2(normalTaxableIncome)} = ${(salaryRatio * 100).toFixed(2)}%`,
    amount_pkr: fmt2(normalTaxableIncome),
    notes: `Classification: ${classLabel} (salaried threshold > 75%)`,
  });

  // Step 6: Progressive Slab Tax + Sec 4AB Surcharge
  const slabs = isSalaried ? rules.salariedSlabs : rules.nonSalariedSlabs;
  const { slabTax, headroom } = applySlabs(normalTaxableIncome, slabs);
  const surRate = isSalaried ? rules.salariedSurchargeRate : rules.nonSalariedSurchargeRate;
  const surThresh = isSalaried ? rules.salariedSurchargeThreshold : rules.nonSalariedSurchargeThreshold;
  const surcharge4ab = normalTaxableIncome > surThresh ? q2(slabTax * surRate) : 0;
  const normalTaxBeforeCredits = q2(slabTax + surcharge4ab);

  trace.push({
    step_id: 'S5_SLABS_4AB',
    label: 'Progressive Slab Tax & Sec 4AB Surcharge',
    statutory_ref: 'First Sched. Pt I Div I & Sec 4AB',
    formula: `Slab (${headroom.current_slab_label}): Rs ${fmtComma2(slabTax)} + Surcharge (${(surRate * 100).toFixed(0)}%): Rs ${fmtComma2(surcharge4ab)}`,
    amount_pkr: fmt2(normalTaxBeforeCredits),
    notes: '',
  });

  // Step 7: Tax credits Sec 61 & Sec 63
  let sec61Credit = 0;
  let sec63Credit = 0;
  const donations61 = q2(dNum(inp.charitable_donations_61_pkr));
  const vps63 = q2(dNum(inp.vps_contribution_63_pkr));
  if (normalTaxableIncome > 0 && normalTaxBeforeCredits > 0) {
    const avgRate = normalTaxBeforeCredits / normalTaxableIncome;
    if (donations61 > 0) {
      const capRatio = inp.donation_to_associate ? rules.sec61AssociateMaxRatio : rules.sec61MaxRatio;
      const eligible = Math.min(donations61, normalTaxableIncome * capRatio);
      sec61Credit = q2(avgRate * eligible);
    }
    const hasSalOrBiz = salaryIncome > 0 || netLocalBiz > 0 || normal154bNet > 0 || normal154aNet > 0;
    if (vps63 > 0 && hasSalOrBiz) {
      const eligibleVps = Math.min(vps63, normalTaxableIncome * rules.sec63MaxRatio);
      sec63Credit = q2(avgRate * eligibleVps);
    }
  }
  const totalCredits = Math.min(normalTaxBeforeCredits, q2(sec61Credit + sec63Credit));
  if (sec61Credit + sec63Credit > normalTaxBeforeCredits && sec61Credit + sec63Credit > 0) {
    const scale = normalTaxBeforeCredits / (sec61Credit + sec63Credit);
    sec61Credit = q2(sec61Credit * scale);
    sec63Credit = q2(normalTaxBeforeCredits - sec61Credit);
  }
  const normalTaxAfterCredits = Math.max(0, q2(normalTaxBeforeCredits - totalCredits));

  trace.push({
    step_id: 'S6_CREDITS',
    label: 'Tax Credits (Sec 61 Donations & Sec 63 VPS)',
    statutory_ref: 'Sec 61 & Sec 63 (A/B x C)',
    formula: `Sec 61 Rs ${fmtComma2(sec61Credit)} + Sec 63 Rs ${fmtComma2(sec63Credit)} → Normal tax after credits: Rs ${fmtComma2(normalTaxAfterCredits)}`,
    amount_pkr: fmt2(totalCredits),
    notes: '',
  });

  // Step 8: Minimum tax floor comparisons
  const attrNormalTax = (streamNet: number): number => {
    if (normalTaxableIncome <= 0 || streamNet <= 0) return 0;
    const share = Math.min(1, streamNet / normalTaxableIncome);
    return q2(normalTaxAfterCredits * share);
  };
  const attr154b = attrNormalTax(normal154bNet);
  const attr153 = attrNormalTax(net153Income);
  const attr151 = attrNormalTax(normalPodIncome);

  let minExcess154b = inp.is_resident && normal154bNet > 0 ? Math.max(0, q2(actual154bWht - attr154b)) : 0;
  if (inp.is_resident && creatorGross > 0 && normal154bNet === 0) {
    minExcess154b = actual154bWht;
  }
  const minExcess153 = gross153 > 0 ? Math.max(0, q2(actual153Wht - attr153)) : 0;
  const minExcess151 = normalPodIncome > 0 ? Math.max(0, q2(minTax151Floor - attr151)) : 0;
  const wht235Min = q2(dNum(inp.wht_235_electricity_min_pkr));
  const remNormal235 = Math.max(0, q2(normalTaxAfterCredits - attr154b - attr153 - attr151));
  const minExcess235 = Math.max(0, q2(wht235Min - remNormal235));
  const totalMinExcess = q2(minExcess154b + minExcess153 + minExcess151 + minExcess235);

  trace.push({
    step_id: 'S7_MIN_TAX',
    label: 'Minimum Tax Floor Adjustments',
    statutory_ref: 'Sec 154B(3), Sec 153(3), Sec 151(3), Sec 235(4)',
    formula: `Sec 154B Rs ${fmtComma2(minExcess154b)} + Sec 153 Rs ${fmtComma2(minExcess153)} + Sec 151 Rs ${fmtComma2(minExcess151)} + Sec 235 Rs ${fmtComma2(minExcess235)}`,
    amount_pkr: fmt2(totalMinExcess),
    notes: '',
  });

  // Step 9: Adjustable WHT & Total tax reconciliation
  const wht231ab =
    inp.wht_231ab_cash_paid_pkr !== null && inp.wht_231ab_cash_paid_pkr !== undefined
      ? q2(dNum(inp.wht_231ab_cash_paid_pkr))
      : q2(
          q2(dNum(inp.cash_withdrawn_excess_50k_days_pkr)) *
            (inp.is_atl_filer ? rules.sec231abAtlRate : rules.sec231abNonAtlRate),
        );
  const wht236y =
    inp.wht_236y_foreign_card_paid_pkr !== null && inp.wht_236y_foreign_card_paid_pkr !== undefined
      ? q2(dNum(inp.wht_236y_foreign_card_paid_pkr))
      : q2(
          q2(dNum(inp.foreign_card_spend_pkr)) *
            (inp.is_atl_filer ? rules.sec236yAtlRate : rules.sec236yNonAtlRate),
        );

  const wht149 = q2(dNum(inp.wht_149_salary_paid_pkr));
  const wht235Adj = q2(dNum(inp.wht_235_electricity_adj_pkr));
  const wht236Tel = q2(dNum(inp.wht_236_telecom_paid_pkr));
  const adv147 = q2(dNum(inp.advance_tax_147_paid_pkr));
  const ftr154aDeducted = q2(actual154aWht - adj154aWht);

  const totalFtrTax = q2(ftr154aTax + ftr154bTax + ftr7bTax);
  const totalTaxChargeable = q2(normalTaxAfterCredits + totalMinExcess + totalFtrTax);
  const totalWhtPaid = q2(
    wht149 +
      adj154aWht +
      wht231ab +
      wht235Adj +
      wht236Tel +
      wht236y +
      adv147 +
      ftr154aDeducted +
      actual154bWht +
      actual153Wht +
      actual151Wht +
      wht235Min,
  );

  const netBalance = q2(totalTaxChargeable - totalWhtPaid);
  const admittedPayable = Math.max(0, netBalance);
  const refundableTax = Math.max(0, -netBalance);
  const totalEconIncome = q2(normalTotalIncome + ftr154aIncome + ftr154bIncome + ftr7bIncome);
  const effRatePct = totalEconIncome > 0 ? q2((totalTaxChargeable / totalEconIncome) * 100) : 0;

  trace.push({
    step_id: 'S8_NET_POSITION',
    label: 'Total Tax Chargeable vs Credits & Net Balance',
    statutory_ref: 'Sec 4, Sec 168, Sec 169',
    formula: `Normal Rs ${fmtComma2(normalTaxAfterCredits)} + Min Tax Rs ${fmtComma2(totalMinExcess)} + Final Tax Rs ${fmtComma2(totalFtrTax)} − WHT Rs ${fmtComma2(totalWhtPaid)}`,
    amount_pkr: fmt2(netBalance),
    notes: `Payable: Rs ${fmtComma2(admittedPayable)} · Refundable: Rs ${fmtComma2(refundableTax)}`,
  });

  return {
    tax_year: rules.taxYear,
    rule_version: rules.ruleVersion,
    finance_act: rules.financeAct,
    taxpayer_classification: classification,
    normal_total_income_pkr: fmt2(normalTotalIncome),
    normal_taxable_income_pkr: fmt2(normalTaxableIncome),
    ftr_income_total_pkr: fmt2(ftr154aIncome + ftr154bIncome + ftr7bIncome),
    exempt_income_pkr: fmt2(dNum(inp.exempt_income_pkr)),
    normal_slab_tax_pkr: fmt2(slabTax),
    surcharge_4ab_pkr: fmt2(surcharge4ab),
    total_tax_credits_pkr: fmt2(totalCredits),
    total_min_tax_excess_pkr: fmt2(totalMinExcess),
    total_ftr_tax_pkr: fmt2(totalFtrTax),
    total_tax_chargeable_pkr: fmt2(totalTaxChargeable),
    total_wht_and_advance_paid_pkr: fmt2(totalWhtPaid),
    admitted_tax_payable_pkr: fmt2(admittedPayable),
    refundable_tax_pkr: fmt2(refundableTax),
    effective_tax_rate_percent: fmt2(effRatePct),
    sec182a_late_atl_surcharge_risk_pkr: inp.is_atl_filer ? '0.00' : fmt2(rules.sec182aIndividualSurcharge),
    slab_headroom: headroom,
    warnings,
    trace,
  };
}

function classifyWealthGap(
  gap: number,
): WealthReconciliationResult['reconciliation_status'] {
  if (Math.abs(gap) <= 1.0) return 'RECONCILED';
  if (gap < 0) return 'UNEXPLAINED_WEALTH_GAIN_SEC111_RISK';
  return 'UNACCOUNTED_OUTFLOW_OR_MISSING_ASSET';
}

export function reconcileWealthOffline(inp: Record<string, any>): WealthReconciliationResult {
  const taxYear = Number(inp.tax_year || 2027);
  const openingNet = q2(dNum(inp.opening_assets_pkr) - dNum(inp.opening_liabilities_pkr));
  const closingNet = q2(dNum(inp.closing_assets_pkr) - dNum(inp.closing_liabilities_pkr));
  const wealthChange = q2(closingNet - openingNet);

  const totalInflows = q2(
    dNum(inp.inflow_normal_income_7031_pkr) +
      dNum(inp.inflow_exempt_income_7032_pkr) +
      dNum(inp.inflow_ftr_income_7033_pkr) +
      dNum(inp.inflow_adjustments_7034_pkr) +
      dNum(inp.inflow_foreign_remittance_7035_pkr) +
      dNum(inp.inflow_inheritance_7036_pkr) +
      dNum(inp.inflow_gift_7037_pkr) +
      dNum(inp.inflow_asset_gain_7038_pkr) +
      dNum(inp.inflow_other_7048_pkr),
  );
  const declared7089 = q2(dNum(inp.declared_personal_expenses_7089_pkr));
  const totalOutflows = q2(
    declared7089 +
      dNum(inp.tax_paid_outflow_pkr) +
      dNum(inp.outflow_gift_7091_pkr) +
      dNum(inp.outflow_asset_loss_7092_pkr) +
      dNum(inp.outflow_other_7098_pkr),
  );

  const unreconciled = q2(totalInflows - totalOutflows - wealthChange);
  const status = classifyWealthGap(unreconciled);
  const floorRaw = inp.bank_inferred_expense_floor_pkr;
  const floor = floorRaw !== null && floorRaw !== undefined ? q2(dNum(floorRaw)) : null;

  const warnings: string[] = [];
  let underdeclared = false;
  let shortfall = 0;

  if (floor !== null && floor > 0 && declared7089 < q2(floor * 0.85)) {
    underdeclared = true;
    shortfall = q2(floor - declared7089);
    const stressOutflows = q2(totalOutflows + shortfall);
    const stressUnrec = q2(totalInflows - stressOutflows - wealthChange);
    warnings.push(
      `Declared personal expenses (Rs ${fmtComma2(declared7089)}) are below 85% of bank-inferred living/utility outflows (Rs ${fmtComma2(floor)}). Using verified bank outflows shifts Sec 116 reconciliation to Rs ${fmtComma2(stressUnrec)}.`,
    );
  }

  let explanation = '';
  if (status === 'RECONCILED' && !underdeclared) {
    explanation = `Section 116 Wealth Statement reconciles cleanly: Opening Net Wealth (Rs ${fmtComma2(openingNet)}) + Inflows (Rs ${fmtComma2(totalInflows)}) - Outflows (Rs ${fmtComma2(totalOutflows)}) = Closing Net Wealth (Rs ${fmtComma2(closingNet)}).`;
  } else if (status === 'UNEXPLAINED_WEALTH_GAIN_SEC111_RISK') {
    explanation = `Closing Net Wealth exceeded explained funds by Rs ${fmtComma2(Math.abs(unreconciled))}. Review asset costs or omitted income (Sec 111 risk).`;
  } else {
    explanation = `Inflows minus outflows exceeded Closing Net Wealth by Rs ${fmtComma2(Math.abs(unreconciled))}. Check personal expense coverage or missing assets.`;
  }

  return {
    tax_year: taxYear,
    opening_net_wealth_pkr: fmt2(openingNet),
    closing_net_wealth_pkr: fmt2(closingNet),
    net_wealth_change_pkr: fmt2(wealthChange),
    total_inflows_7049_pkr: fmt2(totalInflows),
    total_outflows_pkr: fmt2(totalOutflows),
    declared_personal_expenses_7089_pkr: fmt2(declared7089),
    unreconciled_amount_pkr: fmt2(unreconciled),
    reconciliation_status: status,
    bank_inferred_expense_floor_pkr: floor !== null ? fmt2(floor) : null,
    expense_underdeclaration_flag: underdeclared,
    expense_floor_shortfall_pkr: fmt2(shortfall),
    explanation,
    warnings,
  };
}

function buildForecastSegmentTaxInput(
  req: {
    tax_year: number;
    segment: TaxpayerSegment;
    is_atl_filer: boolean;
    is_pseb_registered: boolean;
    is_resident: boolean;
    annualized_expense_ratio: number;
  },
  projectedIncome: number,
): FullTaxComputationInput {
  const amt = q2(Math.max(0, projectedIncome));
  const exp = q2(amt * req.annualized_expense_ratio);
  const base: FullTaxComputationInput = {
    tax_year: req.tax_year,
    is_atl_filer: req.is_atl_filer,
    is_resident: req.is_resident,
    is_pseb_registered: req.is_pseb_registered,
    sales_tax_compliant_flag: true,
    sec154a_return_and_wht_filed: true,
    opt_out_154a_ftr: false,
    salary_income_pkr: 0,
    exports_it_fx_pkr: 0,
    exports_other_fx_pkr: 0,
    exports_expenses_pkr: 0,
    creator_income_154b_gross_pkr: 0,
    creator_expenses_pkr: 0,
    local_services_153_gross_pkr: 0,
    local_business_other_gross_pkr: 0,
    local_business_expenses_pkr: 0,
    profit_on_debt_bank_pkr: 0,
    profit_on_debt_other_pkr: 0,
    other_taxable_income_pkr: 0,
    exempt_income_pkr: 0,
    zakat_deductible_pkr: 0,
    charitable_donations_61_pkr: 0,
    vps_contribution_63_pkr: 0,
    wht_149_salary_paid_pkr: 0,
    wht_235_electricity_min_pkr: 0,
    wht_235_electricity_adj_pkr: 0,
    wht_236_telecom_paid_pkr: 0,
    advance_tax_147_paid_pkr: 0,
  };
  if (req.segment === 'SALARIED') {
    base.salary_income_pkr = amt;
  } else if (req.segment === 'FREELANCER_IT') {
    base.exports_it_fx_pkr = amt;
    base.exports_expenses_pkr = exp;
  } else if (req.segment === 'SOLO_BUSINESS_MIXED') {
    base.local_services_153_gross_pkr = amt;
    base.local_business_expenses_pkr = exp;
  } else {
    base.creator_income_154b_gross_pkr = amt;
    base.creator_expenses_pkr = exp;
  }
  return base;
}

export function forecastYearEndTaxOffline(
  req: {
    tax_year: number;
    segment: TaxpayerSegment;
    ytd_monthly_inflows_pkr: number[];
    is_atl_filer: boolean;
    is_pseb_registered: boolean;
    is_resident: boolean;
    annualized_expense_ratio: number;
    tax_already_paid_or_withheld_pkr: number;
  },
  model: ForecasterModelBundle,
): TaxForecastResponse {
  const arr = req.ytd_monthly_inflows_pkr.length > 0 ? req.ytd_monthly_inflows_pkr : [0];
  const k = arr.length;
  const ytdSum = arr.reduce((a, b) => a + b, 0);

  let p50 = ytdSum;
  let p10 = ytdSum;
  let p90 = ytdSum;

  if (k < 12 && ytdSum > 0) {
    const cumShare = model.cumulative_shares[req.segment]?.[String(k)] ?? k / 12;
    const seasEst = Math.max(1, ytdSum / Math.max(0.05, cumShare));
    const hKey = Math.abs(k - 5) <= Math.abs(k - 8) ? '5' : '8';
    const hm = model.horizon_models[hKey];

    const meanM = ytdSum / k;
    const variance = arr.reduce((s, x) => s + (x - meanM) ** 2, 0) / k;
    const cvYtd = Math.sqrt(variance) / Math.max(1, meanM);
    let trend = 0;
    if (k >= 4) {
      const last2 = (arr[k - 1] + arr[k - 2]) / 2;
      const first2 = (arr[0] + arr[1]) / 2;
      trend = (last2 - first2) / Math.max(1, meanM);
    } else if (k >= 2) {
      trend = (arr[k - 1] - arr[0]) / Math.max(1, meanM);
    }
    const lastRatio = arr[k - 1] / Math.max(1, meanM);
    const segs: TaxpayerSegment[] = ['FREELANCER_IT', 'SALARIED', 'SOLO_BUSINESS_MIXED', 'CREATOR'];
    const feats = [
      Math.log1p(Math.max(0, seasEst)),
      cvYtd,
      trend,
      lastRatio,
      req.is_atl_filer ? 1 : 0,
      req.is_pseb_registered ? 1 : 0,
      ...segs.map((s) => (req.segment === s ? 1 : 0)),
    ];
    let dot = 0;
    for (let i = 0; i < feats.length; i++) {
      const sc = Math.max(1e-8, hm.scaler_scale[i] ?? 1);
      const xs = (feats[i] - (hm.scaler_mean[i] ?? 0)) / sc;
      dot += xs * (hm.ridge_coef[i] ?? 0);
    }
    const logAdj = Math.max(-0.6, Math.min(0.6, dot + hm.ridge_intercept));
    p50 = seasEst * Math.exp(logAdj);

    const scaleFactor = Math.sqrt((12 - k) / Math.max(1, 12 - Number(hKey)));
    const q80 = Math.min(0.65, hm.conformal_q80_rel * scaleFactor);
    p10 = Math.max(ytdSum, p50 * (1 - q80));
    p90 = Math.max(p50, p50 * (1 + q80));
  }

  const ytdTax = calculateTaxOffline(buildForecastSegmentTaxInput(req, ytdSum));
  const p10Tax = calculateTaxOffline(buildForecastSegmentTaxInput(req, p10));
  const p50Tax = calculateTaxOffline(buildForecastSegmentTaxInput(req, p50));
  const p90Tax = calculateTaxOffline(buildForecastSegmentTaxInput(req, p90));

  const ytdRate = Number(ytdTax.slab_headroom.current_marginal_rate);
  const p50Rate = Number(p50Tax.slab_headroom.current_marginal_rate);
  const p90Rate = Number(p90Tax.slab_headroom.current_marginal_rate);

  let slabJump = false;
  let jumpMsg = '';
  if (req.segment === 'FREELANCER_IT') {
    const ftrPct = req.is_pseb_registered ? '0.25% (PSEB)' : '1.0% (Non-PSEB)';
    jumpMsg = `IT/ITeS exports under Sec 154A FTR stay at a flat ${ftrPct} rate (no progressive slab jump).`;
  } else if (p50Rate > ytdRate || p90Rate > ytdRate) {
    slabJump = true;
    const targetPct = Math.round(Math.max(p50Rate, p90Rate) * 100);
    jumpMsg = `Projected June 30 inflows move your bracket from ${Math.round(ytdRate * 100)}% to ${targetPct}%. Consider Sec 63 VPS or Sec 61 credits.`;
  } else {
    jumpMsg = `Projected inflows stay within your current ${Math.round(p50Rate * 100)}% bracket.`;
  }

  const monthsRem = Math.max(0, 12 - k);
  const remTax = Math.max(
    0,
    q2(Number(p50Tax.total_tax_chargeable_pkr) - req.tax_already_paid_or_withheld_pkr),
  );
  const monthlyReserve = monthsRem > 0 ? q2(remTax / monthsRem) : remTax;

  return {
    tax_year: req.tax_year,
    segment: req.segment,
    months_observed: k,
    months_remaining: monthsRem,
    ytd_inflow_pkr: fmt2(ytdSum),
    projected_income_p10_pkr: fmt2(p10),
    projected_income_p50_pkr: fmt2(p50),
    projected_income_p90_pkr: fmt2(p90),
    projected_tax_p10_pkr: p10Tax.total_tax_chargeable_pkr,
    projected_tax_p50_pkr: p50Tax.total_tax_chargeable_pkr,
    projected_tax_p90_pkr: p90Tax.total_tax_chargeable_pkr,
    ytd_marginal_rate: ytdTax.slab_headroom.current_marginal_rate,
    projected_p50_marginal_rate: p50Tax.slab_headroom.current_marginal_rate,
    projected_p90_marginal_rate: p90Tax.slab_headroom.current_marginal_rate,
    slab_jump_warning: slabJump,
    slab_jump_message: jumpMsg,
    distance_to_next_slab_pkr: p50Tax.slab_headroom.distance_to_next_slab_pkr,
    recommended_monthly_reserve_pkr: fmt2(monthlyReserve),
    model_version: model.version,
  };
}

export function recomputeRiskAssessmentOffline(
  baseRisk: LatestRiskAssessmentOut | null,
  opts: {
    unmatchedFxCount: number;
    hasSbp9471: boolean;
    hasWealthGap: boolean;
    hasMissingWhtDoc: boolean;
  },
): LatestRiskAssessmentOut | null {
  if (!baseRisk) return null;
  const retained = baseRisk.statutory_red_flags.filter((f) => {
    if (f.flag_code === 'SEC154A_MISSING_OR_UNMATCHED_PRC' && opts.unmatchedFxCount === 0) return false;
    if (f.flag_code === 'SBP_9471_HOME_REMITTANCE_MISCLASSIFICATION' && !opts.hasSbp9471) return false;
    if (f.flag_code === 'MISSING_WHT_EVIDENCE_CERTIFICATE' && !opts.hasMissingWhtDoc) return false;
    return true;
  });

  if (
    opts.unmatchedFxCount > 0 &&
    !retained.some((f) => f.flag_code === 'SEC154A_MISSING_OR_UNMATCHED_PRC')
  ) {
    retained.push({
      flag_code: 'SEC154A_MISSING_OR_UNMATCHED_PRC',
      severity: 'HIGH',
      statutory_ref: 'Sec 154A & SBP e-PRC',
      remediation: 'Link bank e-PRC confirming export realization for all Sec 154A receipts.',
      points: 32,
    });
  }
  if (
    opts.hasSbp9471 &&
    !retained.some((f) => f.flag_code === 'SBP_9471_HOME_REMITTANCE_MISCLASSIFICATION')
  ) {
    retained.push({
      flag_code: 'SBP_9471_HOME_REMITTANCE_MISCLASSIFICATION',
      severity: 'HIGH',
      statutory_ref: 'Sec 154A / SBP Purpose Code 9186 vs 9471',
      remediation:
        'Bank tagged freelance IT exports under Home Remittance (9471); request bank correction to 9186.',
      points: 35,
    });
  }
  if (opts.hasWealthGap && !retained.some((f) => f.flag_code === 'SEC116_UNEXPLAINED_WEALTH_GAP')) {
    retained.push({
      flag_code: 'SEC116_UNEXPLAINED_WEALTH_GAP',
      severity: 'HIGH',
      statutory_ref: 'Sec 116 / Sec 111',
      remediation: 'Reconcile closing wealth against inflows or declare omitted receipts.',
      points: 38,
    });
  }

  const ruleScore = Math.min(
    100,
    retained.reduce((sum, f) => sum + f.points, 0),
  );
  const overall = Math.round(Math.min(100, Math.max(0, 0.4 * baseRisk.ml_anomaly_score + 0.6 * ruleScore)) * 100) / 100;
  const band: 'LOW' | 'MEDIUM' | 'HIGH' = overall >= 50 ? 'HIGH' : overall >= 25 ? 'MEDIUM' : 'LOW';
  return {
    ...baseRisk,
    rule_risk_score: ruleScore,
    overall_score: overall,
    risk_band: band,
    statutory_red_flags: retained,
  };
}
