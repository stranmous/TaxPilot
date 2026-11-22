export type TaxYear = 2026 | 2027;
export type TaxpayerSegment =
  | 'FREELANCER_IT'
  | 'SALARIED'
  | 'SOLO_BUSINESS_MIXED'
  | 'CREATOR';

export type TaxCategory =
  | 'SALARY'
  | 'IT_EXPORT_FX_154A'
  | 'CREATOR_INCOME_154B'
  | 'LOCAL_SERVICE_153'
  | 'PROFIT_ON_DEBT_151'
  | 'BUSINESS_EXPENSE'
  | 'PERSONAL_LIVING_EXPENSE'
  | 'UTILITY_BILL_235'
  | 'TELECOM_BILL_236'
  | 'CASH_WITHDRAWAL_231AB'
  | 'CHARITABLE_DONATION_61'
  | 'VPS_PENSION_63';

export type AppTab = 'status' | 'queue' | 'scan' | 'alerts' | 'copilot';

export interface UserOut {
  id: string;
  email: string;
  full_name: string;
  cnic: string | null;
  ntn: string | null;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  user: UserOut;
}

export interface TaxProfileOut {
  tax_year: number;
  taxpayer_segment: TaxpayerSegment;
  is_atl_filer: boolean;
  is_pseb_registered: boolean;
  pseb_number: string | null;
  pseb_expiry_date: string | null;
  sales_tax_compliant_flag: boolean;
  opt_out_154a_ftr: boolean;
  is_resident: boolean;
  prior_year_assessed_tax: string;
  prior_year_non_salary_income: string;
  opening_wealth_pkr: string;
  cnic: string | null;
  ntn: string | null;
}

export interface TraceStep {
  step_id: string;
  label: string;
  statutory_ref: string;
  formula: string;
  amount_pkr: string;
  notes: string;
}

export interface SlabHeadroom {
  current_slab_label: string;
  current_marginal_rate: string;
  next_slab_threshold_pkr: string | null;
  distance_to_next_slab_pkr: string | null;
  next_marginal_rate: string | null;
}

export interface TaxComputationInput {
  tax_year: number;
  is_atl_filer: boolean;
  is_resident: boolean;
  is_pseb_registered: boolean;
  sales_tax_compliant_flag: boolean;
  sec154a_return_and_wht_filed: boolean;
  opt_out_154a_ftr: boolean;
  salary_income_pkr: string | number;
  exports_it_fx_pkr: string | number;
  exports_other_fx_pkr: string | number;
  exports_expenses_pkr: string | number;
  creator_income_154b_gross_pkr: string | number;
  creator_expenses_pkr: string | number;
  local_services_153_gross_pkr: string | number;
  local_business_other_gross_pkr: string | number;
  local_business_expenses_pkr: string | number;
  profit_on_debt_bank_pkr: string | number;
  profit_on_debt_other_pkr: string | number;
  other_taxable_income_pkr: string | number;
  exempt_income_pkr: string | number;
  zakat_deductible_pkr: string | number;
  charitable_donations_61_pkr: string | number;
  vps_contribution_63_pkr: string | number;
  wht_149_salary_paid_pkr: string | number;
  wht_235_electricity_min_pkr: string | number;
  wht_235_electricity_adj_pkr: string | number;
  wht_236_telecom_paid_pkr: string | number;
  advance_tax_147_paid_pkr: string | number;
}

export interface TaxComputationResult {
  tax_year: number;
  rule_version: string;
  finance_act: string;
  taxpayer_classification: 'SALARIED' | 'NON_SALARIED';
  normal_total_income_pkr: string;
  normal_taxable_income_pkr: string;
  ftr_income_total_pkr: string;
  exempt_income_pkr: string;
  normal_slab_tax_pkr: string;
  surcharge_4ab_pkr: string;
  total_tax_credits_pkr: string;
  total_min_tax_excess_pkr: string;
  total_ftr_tax_pkr: string;
  total_tax_chargeable_pkr: string;
  total_wht_and_advance_paid_pkr: string;
  admitted_tax_payable_pkr: string;
  refundable_tax_pkr: string;
  effective_tax_rate_percent: string;
  sec182a_late_atl_surcharge_risk_pkr: string;
  slab_headroom: SlabHeadroom;
  warnings: string[];
  trace: TraceStep[];
}

export interface TaxSummaryResponse {
  tax_year: number;
  has_saved_computation: boolean;
  computed_at: string | null;
  tax_input: TaxComputationInput;
  tax_result: TaxComputationResult;
}

export interface WealthReconciliationResult {
  tax_year: number;
  opening_net_wealth_pkr: string;
  closing_net_wealth_pkr: string;
  net_wealth_change_pkr: string;
  total_inflows_7049_pkr: string;
  total_outflows_pkr: string;
  declared_personal_expenses_7089_pkr: string;
  unreconciled_amount_pkr: string;
  reconciliation_status:
    | 'RECONCILED'
    | 'UNEXPLAINED_WEALTH_GAIN_SEC111_RISK'
    | 'UNACCOUNTED_OUTFLOW_OR_MISSING_ASSET';
  bank_inferred_expense_floor_pkr: string | null;
  expense_underdeclaration_flag: boolean;
  expense_floor_shortfall_pkr: string;
  explanation: string;
  warnings: string[];
}

export interface WealthSummaryResponse {
  tax_year: number;
  wealth_result: WealthReconciliationResult;
}

export interface TaxForecastResponse {
  tax_year: number;
  segment: string;
  months_observed: number;
  months_remaining: number;
  ytd_inflow_pkr: string;
  projected_income_p10_pkr: string;
  projected_income_p50_pkr: string;
  projected_income_p90_pkr: string;
  projected_tax_p10_pkr: string;
  projected_tax_p50_pkr: string;
  projected_tax_p90_pkr: string;
  ytd_marginal_rate: string;
  projected_p50_marginal_rate: string;
  projected_p90_marginal_rate: string;
  slab_jump_warning: boolean;
  slab_jump_message: string;
  distance_to_next_slab_pkr: string | null;
  recommended_monthly_reserve_pkr: string;
  model_version: string;
}

export interface LatestRiskAssessmentOut {
  id: string;
  tax_year: number;
  overall_score: number;
  ml_anomaly_score: number;
  rule_risk_score: number;
  risk_band: 'LOW' | 'MEDIUM' | 'HIGH';
  statutory_red_flags: Array<{
    flag_code: string;
    severity: 'HIGH' | 'MEDIUM' | 'LOW';
    statutory_ref: string;
    remediation: string;
    points: number;
  }>;
  computed_at: string;
}

export interface DocumentExtractedField {
  value: string | null;
  confidence: number;
  raw_line?: string | null;
}

export interface DocumentOut {
  id: string;
  tax_year: number;
  doc_type: string;
  original_filename: string;
  mime_type: string;
  sha256_hash: string;
  ocr_status: string;
  overall_confidence: number | null;
  extracted_json: {
    ocr_method?: string;
    detected_bank?: string;
    parsed_row_count?: number;
    skipped_rows?: number;
    statutory_warnings?: string[];
    fields?: Record<string, DocumentExtractedField>;
    duplicate_check?: {
      is_duplicate: boolean;
      match_type: string | null;
      duplicate_of_doc_id: string | null;
      reason: string | null;
    };
  } | null;
  arithmetic_valid: boolean;
  arithmetic_issues: string[];
  is_duplicate_of: string | null;
  transactions_created: number;
  created_at: string;
}

export interface TransactionOut {
  id: string;
  tax_year: number;
  source_doc_id: string | null;
  tx_date: string;
  bank_or_wallet: string;
  raw_narration: string;
  amount_pkr: string;
  direction: 'CREDIT' | 'DEBIT';
  predicted_category: string | null;
  prediction_confidence: number | null;
  user_confirmed_category: string | null;
  effective_category: string | null;
  needs_review: boolean;
  tax_section: string;
  wht_amount_pkr: string;
  sbp_purpose_code: string | null;
  linked_prc_doc_id: string | null;
  created_at: string;
}

export interface TransactionSummaryOut {
  tax_year: number;
  total_transactions: number;
  needs_review_count: number;
  total_credits_pkr: string;
  total_debits_pkr: string;
  total_wht_recorded_pkr: string;
  bank_inferred_personal_expense_floor_pkr: string;
  unmatched_fx_export_count: number;
  sbp_9471_warning_count: number;
}

export interface ComplianceEventOut {
  id: string;
  tax_year: number;
  event_type: string;
  event_key: string;
  title: string;
  due_date: string;
  severity: 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'INFO';
  status: 'OPEN' | 'COMPLETED' | 'DISMISSED' | 'RESOLVED';
  statutory_ref: string;
  days_until_due: number;
  metadata_json: Record<string, unknown>;
}

export interface ComplianceCalendarResponse {
  tax_year: number;
  as_of: string;
  summary: {
    total_events: number;
    open_count: number;
    critical_count: number;
    high_count: number;
    medium_count: number;
    info_count: number;
    completed_count: number;
    dismissed_count: number;
    resolved_count: number;
  };
  events: ComplianceEventOut[];
}

export interface CitationOut {
  chunk_id: string;
  citation_tag: string;
  section_number: string;
  title: string;
  source_doc: string;
  excerpt: string;
  score: number;
}

export interface CopilotAskResponse {
  session_id: string;
  tax_year: number;
  refused: boolean;
  refusal_category: string | null;
  redacted_question: string;
  answer: string;
  citations: CitationOut[];
  stripped_citations: string[];
  pii_redactions_count: number;
  pii_redacted_types: string[];
  generation_mode: string;
  model_name: string;
  disclaimer: string;
}

export interface CopilotSessionOut {
  id: string;
  tax_year: number;
  title: string;
  created_at: string;
}

export interface CopilotMessageOut {
  id: string;
  role: 'USER' | 'ASSISTANT';
  content: string;
  citations: CitationOut[];
  pii_redactions_count: number;
  created_at: string;
}
