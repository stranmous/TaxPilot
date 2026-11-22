export type TaxYear = 2026 | 2027;
export type TaxpayerSegment =
  | "FREELANCER_IT"
  | "SALARIED"
  | "SOLO_BUSINESS_MIXED"
  | "CREATOR";

export type TaxCategory =
  | "SALARY"
  | "IT_EXPORT_FX_154A"
  | "CREATOR_INCOME_154B"
  | "LOCAL_SERVICE_153"
  | "PROFIT_ON_DEBT_151"
  | "BUSINESS_EXPENSE"
  | "PERSONAL_LIVING_EXPENSE"
  | "UTILITY_BILL_235"
  | "TELECOM_BILL_236"
  | "CASH_WITHDRAWAL_231AB"
  | "CHARITABLE_DONATION_61"
  | "VPS_PENSION_63";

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

export interface AdvanceTaxInstallment {
  quarter: string;
  due_date: string;
  estimated_amount_pkr: string;
}

export interface AdvanceTaxSchedule {
  applicable: boolean;
  reason: string;
  annual_estimate_pkr: string;
  installments: AdvanceTaxInstallment[];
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
  local_services_153_category: "IND_PROF" | "OTHER_SERVICES" | "SPECIFIED_SERVICES";
  local_business_other_gross_pkr: string | number;
  local_business_expenses_pkr: string | number;
  profit_on_debt_bank_pkr: string | number;
  profit_on_debt_other_pkr: string | number;
  other_taxable_income_pkr: string | number;
  exempt_income_pkr: string | number;
  zakat_deductible_pkr: string | number;
  charitable_donations_61_pkr: string | number;
  donation_to_associate: boolean;
  vps_contribution_63_pkr: string | number;
  wht_149_salary_paid_pkr: string | number;
  wht_154a_paid_pkr: string | number | null;
  wht_154b_paid_pkr: string | number | null;
  wht_153_paid_pkr: string | number | null;
  wht_151_paid_pkr: string | number | null;
  wht_231ab_cash_paid_pkr: string | number | null;
  cash_withdrawn_excess_50k_days_pkr: string | number;
  wht_235_electricity_min_pkr: string | number;
  wht_235_electricity_adj_pkr: string | number;
  wht_236_telecom_paid_pkr: string | number;
  wht_236y_foreign_card_paid_pkr: string | number | null;
  foreign_card_spend_pkr: string | number;
  advance_tax_147_paid_pkr: string | number;
  prior_year_non_salary_taxable_income_pkr: string | number;
  prior_year_assessed_tax_pkr: string | number;
}

export interface TaxComputationResult {
  tax_year: number;
  rule_version: string;
  finance_act: string;
  taxpayer_classification: "SALARIED" | "NON_SALARIED";
  salary_ratio_of_normal_taxable: string;
  normal_total_income_pkr: string;
  deductible_allowances_pkr: string;
  normal_taxable_income_pkr: string;
  ftr_income_total_pkr: string;
  ftr_154a_income_pkr: string;
  ftr_154b_nonresident_income_pkr: string;
  ftr_7b_profit_on_debt_pkr: string;
  exempt_income_pkr: string;
  normal_slab_tax_pkr: string;
  surcharge_4ab_pkr: string;
  normal_tax_before_credits_pkr: string;
  sec61_donation_credit_pkr: string;
  sec63_vps_credit_pkr: string;
  total_tax_credits_pkr: string;
  normal_tax_after_credits_pkr: string;
  min_tax_excess_154b_pkr: string;
  min_tax_excess_153_pkr: string;
  min_tax_excess_151_pkr: string;
  min_tax_excess_235_pkr: string;
  total_min_tax_excess_pkr: string;
  ftr_154a_tax_pkr: string;
  ftr_154b_nonresident_tax_pkr: string;
  ftr_7b_tax_pkr: string;
  total_ftr_tax_pkr: string;
  total_tax_chargeable_pkr: string;
  total_wht_and_advance_paid_pkr: string;
  adjustable_wht_breakdown_pkr: Record<string, string>;
  wht_breakdown_pkr: Record<string, string>;
  admitted_tax_payable_pkr: string;
  refundable_tax_pkr: string;
  effective_tax_rate_percent: string;
  sec182a_late_atl_surcharge_risk_pkr: string;
  slab_headroom: SlabHeadroom;
  advance_tax_schedule: AdvanceTaxSchedule;
  warnings: string[];
  trace: TraceStep[];
}

export interface IrisLineItem {
  iris_code: string;
  section_group: string;
  description: string;
  amount_pkr: string;
  statutory_ref: string;
  verification_status: string;
}

export interface IrisReturnMapping {
  tax_year: number;
  alignment_note: string;
  income_and_computation_lines: IrisLineItem[];
  ftr_and_wht_lines: IrisLineItem[];
  wealth_statement_lines: IrisLineItem[];
}

export interface TaxSummaryResponse {
  tax_year: number;
  has_saved_computation: boolean;
  computed_at: string | null;
  tax_input: TaxComputationInput;
  tax_result: TaxComputationResult;
  iris_mapping: IrisReturnMapping;
}

export interface WealthReconciliationInput {
  tax_year: number;
  opening_assets_pkr: string | number;
  opening_liabilities_pkr: string | number;
  closing_assets_pkr: string | number;
  closing_liabilities_pkr: string | number;
  closing_property_7002_pkr: string | number;
  closing_business_capital_7003_pkr: string | number;
  closing_equipment_7004_pkr: string | number;
  closing_investments_bank_7006_pkr: string | number;
  closing_receivables_7007_pkr: string | number;
  closing_personal_items_7008_pkr: string | number;
  closing_cash_7012_pkr: string | number;
  inflow_normal_income_7031_pkr: string | number;
  inflow_exempt_income_7032_pkr: string | number;
  inflow_ftr_income_7033_pkr: string | number;
  inflow_adjustments_7034_pkr: string | number;
  inflow_foreign_remittance_7035_pkr: string | number;
  inflow_inheritance_7036_pkr: string | number;
  inflow_gift_7037_pkr: string | number;
  inflow_asset_gain_7038_pkr: string | number;
  inflow_other_7048_pkr: string | number;
  declared_personal_expenses_7089_pkr: string | number;
  tax_paid_outflow_pkr: string | number;
  outflow_gift_7091_pkr: string | number;
  outflow_asset_loss_7092_pkr: string | number;
  outflow_other_7098_pkr: string | number;
  bank_inferred_expense_floor_pkr: string | number | null;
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
    | "RECONCILED"
    | "UNEXPLAINED_WEALTH_GAIN_SEC111_RISK"
    | "UNACCOUNTED_OUTFLOW_OR_MISSING_ASSET";
  bank_inferred_expense_floor_pkr: string | null;
  expense_underdeclaration_flag: boolean;
  expense_floor_shortfall_pkr: string;
  stress_tested_unreconciled_pkr: string;
  stress_tested_status:
    | "RECONCILED"
    | "UNEXPLAINED_WEALTH_GAIN_SEC111_RISK"
    | "UNACCOUNTED_OUTFLOW_OR_MISSING_ASSET";
  explanation: string;
  warnings: string[];
}

export interface WealthSummaryResponse {
  tax_year: number;
  wealth_input: WealthReconciliationInput;
  wealth_result: WealthReconciliationResult;
  items: Array<{
    id: string;
    iris_code: string;
    item_type: string;
    label: string;
    amount_pkr: string;
    source: string;
  }>;
}

export interface ScenarioOutcome {
  scenario_id: string;
  title: string;
  statutory_ref: string;
  applicable: boolean;
  baseline_tax_chargeable_pkr: string;
  scenario_tax_chargeable_pkr: string;
  baseline_net_payable_pkr: string;
  scenario_net_payable_pkr: string;
  tax_savings_pkr: string;
  net_cash_benefit_pkr: string;
  action_summary: string;
}

export interface SimulationBatchResult {
  tax_year: number;
  baseline: TaxComputationResult;
  scenarios: ScenarioOutcome[];
  best_scenario_id: string | null;
  total_identified_savings_pkr: string;
}

export interface TaxForecastResponse {
  tax_year: number;
  segment: string;
  months_observed: number;
  months_remaining: number;
  ytd_inflow_pkr: string;
  projected_income_p025_pkr: string;
  projected_income_p10_pkr: string;
  projected_income_p50_pkr: string;
  projected_income_p90_pkr: string;
  projected_income_p975_pkr: string;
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
  p50_tax_breakdown: TaxComputationResult;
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
    fields?: Record<
      string,
      {
        value: string | null;
        confidence: number;
        raw_line?: string | null;
      }
    >;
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
  direction: "CREDIT" | "DEBIT";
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
  category_totals_pkr: Record<string, string>;
}

export interface FeatureAttribution {
  feature: string;
  value: number;
  peer_median: number;
  robust_z_score: number;
  direction: "ELEVATED" | "NORMAL" | "LOW";
}

export interface StatutoryRedFlag {
  flag_code: string;
  severity: "HIGH" | "MEDIUM" | "LOW";
  statutory_ref: string;
  remediation: string;
  points: number;
}

export interface RiskScoreResult {
  tax_year: number;
  overall_score: number;
  risk_band: "LOW" | "MEDIUM" | "HIGH";
  ml_anomaly_score: number;
  rule_risk_score: number;
  methodology_note: string;
  ml_attributions: FeatureAttribution[];
  statutory_red_flags: StatutoryRedFlag[];
}

export interface LatestRiskAssessmentOut {
  id: string;
  tax_year: number;
  overall_score: number;
  ml_anomaly_score: number;
  rule_risk_score: number;
  risk_band: "LOW" | "MEDIUM" | "HIGH";
  attributions: FeatureAttribution[];
  statutory_red_flags: StatutoryRedFlag[];
  computed_at: string;
}

export interface RiskScoreInput {
  tax_year: 2026 | 2027;
  segment: TaxpayerSegment;
  expense_to_revenue_ratio: number;
  cash_withdrawal_to_income_ratio: number;
  sec116_declared_gap_ratio: number;
  bank_floor_plug_ratio: number;
  wht_to_total_tax_ratio: number;
  monthly_inflow_cv: number;
  fx_to_total_income_ratio: number;
  unmatched_prc_ratio: number;
  round_number_tx_ratio: number;
  half_year_turnover_to_100m_ratio: number;
  has_sbp_9471_code: boolean;
  expired_pseb_claimed_025: boolean;
  sec154b_misrouted_ftr: boolean;
  missing_wht_evidence_flag: boolean;
}

export interface ClassifierSplitEval {
  macro_f1: number;
  weighted_f1: number;
  accuracy: number;
  ece: number | null;
  latency_ms_per_tx: number;
  per_class: Record<
    string,
    { precision: number; recall: number; f1: number; support: number }
  >;
  confusion_matrix: number[][];
}

export interface EvalMetricsResponse {
  classifier: {
    classes: string[];
    dataset_counts: Record<string, number>;
    winner: string;
    ood_macro_f1_lift_over_baseline: number;
    gates: Record<string, boolean>;
    models: Record<
      string,
      {
        display_name: string;
        id_test: ClassifierSplitEval;
        ood_test: ClassifierSplitEval;
      }
    >;
  } | null;
  forecaster: {
    methodology: string;
    backtest_ty2026: Record<
      string,
      {
        num_test_profiles: number;
        naive_income_mape_pct: number;
        model_income_mape_pct: number;
        model_tax_mape_pct: number;
        naive_tax_mape_pct: number;
        coverage_80_nominal: number;
        coverage_80_empirical: number;
        coverage_95_nominal: number;
        coverage_95_empirical: number;
        slab_jump_precision: number;
        slab_jump_recall: number;
      }
    >;
    gates: Record<string, boolean>;
  } | null;
  anomaly_scorer: {
    disclaimer: string;
    dataset_counts: Record<string, number>;
    oos_eval_metrics: Record<string, number>;
    full_benchmark_metrics: Record<string, number>;
    gates: Record<string, boolean>;
  } | null;
  rag: {
    benchmark_counts: Record<string, number>;
    retrieval_comparison: Record<string, Record<string, number>>;
    out_of_scope_refusal_rate: number;
    gates: Record<string, boolean>;
  } | null;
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
  role: "USER" | "ASSISTANT";
  content: string;
  citations: CitationOut[];
  pii_redactions_count: number;
  created_at: string;
}

export interface ComplianceEventOut {
  id: string;
  tax_year: number;
  event_type: string;
  event_key: string;
  title: string;
  due_date: string;
  severity: "CRITICAL" | "HIGH" | "MEDIUM" | "INFO";
  status: "OPEN" | "COMPLETED" | "DISMISSED" | "RESOLVED";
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

export interface ExportBundleOut {
  id: string;
  tax_year: number;
  manifest_sha256: string;
  iris_version_tag: string;
  entry_count: number | null;
  total_tax_chargeable_pkr: string | null;
  wealth_status: string | null;
  created_at: string;
}

export interface ManifestVerificationResult {
  bundle_id: string;
  valid: boolean;
  manifest_sha256_expected: string | null;
  manifest_sha256_actual: string | null;
  manifest_sha256_valid: boolean;
  verified_files: string[];
  missing_files: string[];
  mismatched_files: string[];
  unexpected_files: string[];
  unsafe_paths: string[];
  reason: string | null;
}

export interface AuditLogEntryOut {
  seq_no: number;
  timestamp: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  payload_sha256: string;
  prev_hash: string;
  entry_hash: string;
}

export interface AuditVerifyOut {
  valid: boolean;
  total_entries: number;
  broken_at_seq: number | null;
  reason: string | null;
}
