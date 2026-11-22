"use client";

import { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiFetch, type StoredSession } from "@/lib/api";
import type {
  EvalMetricsResponse,
  LatestRiskAssessmentOut,
  RiskScoreInput,
  RiskScoreResult,
  TaxProfileOut,
  TaxSummaryResponse,
  TaxYear,
} from "@/lib/types";

interface Props {
  session: StoredSession;
  taxYear: TaxYear;
  onSessionUpdate: (s: StoredSession | null) => void;
}

export function RiskAndMlLabView({ session, taxYear, onSessionUpdate }: Props) {
  const [risk, setRisk] = useState<LatestRiskAssessmentOut | RiskScoreResult | null>(null);
  const [evals, setEvals] = useState<EvalMetricsResponse | null>(null);
  const [riskIn, setRiskIn] = useState<RiskScoreInput | null>(null);
  const [cmSplit, setCmSplit] = useState<"ood_test" | "id_test">("ood_test");
  const [hoveredCell, setHoveredCell] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [scoring, setScoring] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    let cancelled = false;

    async function load() {
      setLoading(true);
      setError(null);
      try {
        const [latestRisk, evalRes, profRes, taxRes] = await Promise.all([
          apiFetch<LatestRiskAssessmentOut | null>(
            `/analytics/risk-score/latest?tax_year=${taxYear}`,
            { session, onSessionUpdate, signal: controller.signal },
          ),
          apiFetch<EvalMetricsResponse>("/analytics/eval-metrics", {
            session,
            onSessionUpdate,
            signal: controller.signal,
          }),
          apiFetch<TaxProfileOut>(`/profile/${taxYear}`, {
            session,
            onSessionUpdate,
            signal: controller.signal,
          }),
          apiFetch<TaxSummaryResponse>(`/tax/summary?tax_year=${taxYear}`, {
            session,
            onSessionUpdate,
            signal: controller.signal,
          }),
        ]);
        if (cancelled) return;
        setEvals(evalRes);

        const defaultInput: RiskScoreInput = {
          tax_year: taxYear,
          segment: profRes.taxpayer_segment,
          expense_to_revenue_ratio: 0.12,
          cash_withdrawal_to_income_ratio: 0.06,
          sec116_declared_gap_ratio: 0.0,
          bank_floor_plug_ratio: 0.0,
          wht_to_total_tax_ratio:
            Number(taxRes.tax_result.total_tax_chargeable_pkr) > 0
              ? Math.min(
                  1.5,
                  Number(taxRes.tax_result.total_wht_and_advance_paid_pkr) /
                    Number(taxRes.tax_result.total_tax_chargeable_pkr),
                )
              : 1.0,
          monthly_inflow_cv: 0.14,
          fx_to_total_income_ratio:
            Number(taxRes.tax_result.ftr_154a_income_pkr) > 0 ? 0.5 : 0.0,
          unmatched_prc_ratio: 0.0,
          round_number_tx_ratio: 0.15,
          half_year_turnover_to_100m_ratio: 0.04,
          has_sbp_9471_code: false,
          expired_pseb_claimed_025: false,
          sec154b_misrouted_ftr: false,
          missing_wht_evidence_flag: false,
        };
        setRiskIn(defaultInput);

        if (latestRisk) {
          setRisk(latestRisk);
        } else {
          const computed = await apiFetch<RiskScoreResult>("/analytics/risk-score?persist=false", {
            method: "POST",
            session,
            onSessionUpdate,
            signal: controller.signal,
            body: defaultInput,
          });
          if (!cancelled) setRisk(computed);
        }
      } catch (err) {
        if (cancelled || (err instanceof DOMException && err.name === "AbortError")) return;
        setError(err instanceof Error ? err.message : "Failed to load ML analytics.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [session, taxYear, onSessionUpdate]);

  const handleRunRiskCheck = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!riskIn) return;
    setScoring(true);
    setError(null);
    try {
      const res = await apiFetch<RiskScoreResult>("/analytics/risk-score?persist=true", {
        method: "POST",
        session,
        onSessionUpdate,
        body: { ...riskIn, tax_year: taxYear },
      });
      setRisk(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Risk scoring failed.");
    } finally {
      setScoring(false);
    }
  };

  if (loading) {
    return (
      <div className="space-y-4" aria-busy="true">
        <div className="h-64 animate-pulse rounded-xl border border-[#E6E4DD] bg-white" />
        <div className="h-80 animate-pulse rounded-xl border border-[#E6E4DD] bg-white" />
      </div>
    );
  }

  const attributions = risk
    ? "attributions" in risk
      ? risk.attributions
      : risk.ml_attributions
    : [];
  const flags = risk ? risk.statutory_red_flags : [];

  const clf = evals?.classifier;
  const shortClassCode = (cls: string): string => {
    const map: Record<string, string> = {
      SALARY: "SAL",
      IT_EXPORT_FX_154A: "154A",
      CREATOR_INCOME_154B: "154B",
      LOCAL_SERVICE_153: "153",
      PROFIT_ON_DEBT_151: "151",
      BUSINESS_EXPENSE: "BIZ",
      PERSONAL_LIVING_EXPENSE: "PER",
      UTILITY_BILL_235: "U235",
      TELECOM_BILL_236: "T236",
      CASH_WITHDRAWAL_231AB: "231A",
      CHARITABLE_DONATION_61: "DON",
      VPS_PENSION_63: "VPS",
    };
    return map[cls] ?? cls.slice(0, 4);
  };
  const classifierBarData = clf
    ? Object.entries(clf.models).map(([key, m]) => {
        const shortNameMap: Record<string, string> = {
          keyword_baseline: "Regex Baseline",
          tfidf_logreg: "TF-IDF LogReg",
          tfidf_tabular_lightgbm: "LightGBM Hybrid",
          tfidf_tabular_logreg: "LogReg Winner",
          tfidf_tabular_hybrid_ensemble: "LR+LGB Ens",
        };
        return {
          model: shortNameMap[key] ?? m.display_name.slice(0, 16),
          idF1: Number((m.id_test.macro_f1 * 100).toFixed(2)),
          oodF1: Number((m.ood_test.macro_f1 * 100).toFixed(2)),
        };
      })
    : [];

  const winnerModel = clf ? clf.models[clf.winner] : null;
  const cmSplitEval = winnerModel ? winnerModel[cmSplit] : null;
  const maxCmVal = cmSplitEval
    ? Math.max(1, ...cmSplitEval.confusion_matrix.flat())
    : 1;

  return (
    <div className="min-w-0 space-y-6">
      {error ? (
        <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs font-medium text-red-800">
          {error}
        </div>
      ) : null}

      {/* Audit-Risk & Anomaly Scorer Panel */}
      {risk && riskIn ? (
        <section className="min-w-0 rounded-xl border border-[#E6E4DD] bg-white p-4 sm:p-5">
          <div className="flex flex-col gap-3 border-b border-[#E6E4DD] pb-4 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="text-base font-semibold text-[#111827]">
                Compliance &amp; Anomaly Risk Explainability (TY{taxYear})
              </h2>
              <p className="text-xs text-[#6B7280]">
                Hybrid IsolationForest (40%) + FBR Statutory Red-Flag Rules (60%) — calibrated on injected anomalies (not FBR internal labels)
              </p>
            </div>
            <span
              className={`rounded-lg border px-3 py-1 font-mono text-xs font-semibold ${
                risk.risk_band === "HIGH"
                  ? "border-red-200 bg-red-50 text-red-800"
                  : risk.risk_band === "MEDIUM"
                    ? "border-amber-200 bg-amber-50 text-amber-800"
                    : "border-emerald-200 bg-emerald-50 text-emerald-800"
              }`}
            >
              {risk.risk_band} RISK · {risk.overall_score}/100
            </span>
          </div>

          <div className="mt-4 grid gap-4 sm:grid-cols-3">
            <div className="rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-3">
              <p className="text-xs text-[#6B7280]">Overall Hybrid Score</p>
              <p className="mt-1 font-mono text-2xl font-semibold text-[#111827] tabular-nums">
                {risk.overall_score.toFixed(1)}
                <span className="text-sm font-normal text-[#6B7280]"> / 100</span>
              </p>
            </div>
            <div className="rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-3">
              <p className="text-xs text-[#6B7280]">ML IsolationForest Component (40%)</p>
              <p className="mt-1 font-mono text-2xl font-semibold text-[#111827] tabular-nums">
                {risk.ml_anomaly_score.toFixed(1)}
              </p>
            </div>
            <div className="rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-3">
              <p className="text-xs text-[#6B7280]">Statutory Red-Flag Component (60%)</p>
              <p className="mt-1 font-mono text-2xl font-semibold text-[#111827] tabular-nums">
                {risk.rule_risk_score.toFixed(1)}
              </p>
            </div>
          </div>

          <div className="mt-5 grid min-w-0 gap-6 lg:grid-cols-12">
            <div className="min-w-0 space-y-3 lg:col-span-6">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-[#4B5563]">
                Peer-Segment Feature Attributions (Robust Z-Score)
              </h3>
              <div className="space-y-2">
                {attributions.map((att) => (
                  <div
                    key={att.feature}
                    className="flex items-center justify-between gap-3 rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] px-3 py-2 text-xs"
                  >
                    <div className="min-w-0">
                      <p className="truncate font-mono font-medium text-[#111827]">{att.feature}</p>
                      <p className="text-[0.8125rem] text-[#6B7280]">
                        Value: <span className="font-mono">{att.value}</span> · Peer Median:{" "}
                        <span className="font-mono">{att.peer_median}</span>
                      </p>
                    </div>
                    <span
                      className={`shrink-0 rounded border px-2 py-0.5 font-mono text-[0.8125rem] font-semibold ${
                        att.direction === "ELEVATED"
                          ? "border-red-200 bg-red-50 text-red-800"
                          : att.direction === "LOW"
                            ? "border-amber-200 bg-amber-50 text-amber-800"
                            : "border-[#D1CFC7] bg-white text-[#374151]"
                      }`}
                    >
                      z={att.robust_z_score >= 0 ? "+" : ""}
                      {att.robust_z_score}
                    </span>
                  </div>
                ))}
              </div>
            </div>

            <div className="min-w-0 space-y-4 lg:col-span-6">
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-[#4B5563]">
                  Triggered Statutory Red Flags ({flags.length})
                </h3>
                {flags.length === 0 ? (
                  <p className="mt-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900">
                    Zero statutory audit triggers detected under current inputs.
                  </p>
                ) : (
                  <div className="mt-2 space-y-2">
                    {flags.map((f) => (
                      <div
                        key={f.flag_code}
                        className="rounded-lg border border-red-200 bg-red-50/70 p-3 text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-mono font-semibold text-red-900">{f.flag_code}</span>
                          <span className="font-mono text-[0.8125rem] text-red-700">
                            {f.statutory_ref} (+{f.points} pts)
                          </span>
                        </div>
                        <p className="mt-1 text-[#374151]">{f.remediation}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <form onSubmit={handleRunRiskCheck} className="rounded-xl border border-[#E6E4DD] bg-[#F8F7F4] p-3.5">
                <p className="text-xs font-semibold text-[#111827]">Stress-Test Statutory Traps</p>
                <div className="mt-2 grid gap-2 sm:grid-cols-2 text-xs">
                  <label className="inline-flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={riskIn.has_sbp_9471_code}
                      onChange={(e) => setRiskIn({ ...riskIn, has_sbp_9471_code: e.target.checked })}
                    />
                    SBP 9471 Home Remittance Code
                  </label>
                  <label className="inline-flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={riskIn.expired_pseb_claimed_025}
                      onChange={(e) => setRiskIn({ ...riskIn, expired_pseb_claimed_025: e.target.checked })}
                    />
                    Expired PSEB @ 0.25%
                  </label>
                  <label className="inline-flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={riskIn.sec154b_misrouted_ftr}
                      onChange={(e) => setRiskIn({ ...riskIn, sec154b_misrouted_ftr: e.target.checked })}
                    />
                    Sec 154B Misrouted as FTR
                  </label>
                  <label className="inline-flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={riskIn.missing_wht_evidence_flag}
                      onChange={(e) => setRiskIn({ ...riskIn, missing_wht_evidence_flag: e.target.checked })}
                    />
                    Missing WHT Certificate
                  </label>
                </div>
                <button
                  type="submit"
                  disabled={scoring}
                  className="mt-3 rounded-lg bg-[#0B5D45] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#094A37] disabled:opacity-60"
                >
                  {scoring ? "Scoring..." : "Run Risk Stress Test"}
                </button>
              </form>
            </div>
          </div>
        </section>
      ) : null}

      {/* ML & RAG Evaluation Lab */}
      {evals ? (
        <section className="min-w-0 space-y-6 rounded-xl border border-[#E6E4DD] bg-white p-4 sm:p-5">
          <div className="border-b border-[#E6E4DD] pb-4">
            <h2 className="text-base font-semibold text-[#111827]">
              ML &amp; RAG Evaluation Lab (Offline Scientific Benchmarks)
            </h2>
            <p className="text-xs text-[#6B7280]">
              Live JSON metrics loaded from <span className="font-mono">/api/v1/analytics/eval-metrics</span> — strictly separated ID vs OOD generalization benchmarks.
            </p>
          </div>

          {clf ? (
            <div className="grid min-w-0 gap-6 lg:grid-cols-12">
              <div className="min-w-0 lg:col-span-6">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-[#4B5563]">
                  Transaction Classifier: In-Distribution vs Strict OOD Macro-F1 (%)
                </h3>
                <p className="mt-1 text-xs text-[#6B7280]">
                  Winner: <strong className="font-mono text-[#0B5D45]">{clf.winner}</strong> · Lift over keyword baseline:{" "}
                  <strong className="font-mono text-[#111827]">+{clf.ood_macro_f1_lift_over_baseline}</strong> · Train/Val/ID/OOD ={" "}
                  <span className="font-mono">{clf.dataset_counts.train}/{clf.dataset_counts.val}/{clf.dataset_counts.id_test}/{clf.dataset_counts.ood_test}</span>
                </p>
                <div className="mt-3 h-[280px] w-full min-w-0">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={classifierBarData} margin={{ top: 12, right: 12, left: 0, bottom: 20 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E6E4DD" />
                      <XAxis dataKey="model" interval={0} angle={-12} textAnchor="end" height={48} tick={{ fontSize: 12, fill: "#4B5563" }} />
                      <YAxis domain={[0, 100]} tickFormatter={(v) => `${v}%`} tick={{ fontSize: 12, fill: "#4B5563" }} width={52} />
                      <Tooltip formatter={(val) => [`${val}%`, "Macro-F1"]} />
                      <Legend wrapperStyle={{ fontSize: "12px" }} />
                      <Bar dataKey="idF1" name="In-Distribution F1" fill="#9CA3AF" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                      <Bar dataKey="oodF1" name="Strict OOD F1" fill="#0B5D45" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              {/* 12x12 Confusion Matrix Heatmap */}
              {cmSplitEval ? (
                <div className="min-w-0 lg:col-span-6">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-xs font-semibold uppercase tracking-wide text-[#4B5563]">
                      12×12 Confusion Matrix ({clf.winner})
                    </h3>
                    <div className="inline-flex rounded-md border border-[#D1CFC7] bg-[#F8F7F4] p-0.5 text-[0.8125rem]">
                      {(["ood_test", "id_test"] as const).map((sp) => (
                        <button
                          key={sp}
                          type="button"
                          onClick={() => setCmSplit(sp)}
                          className={`rounded px-2 py-0.5 font-medium ${
                            cmSplit === sp ? "bg-[#0B5D45] text-white" : "text-[#4B5563]"
                          }`}
                        >
                          {sp === "ood_test" ? "Strict OOD (5k)" : "ID Test (11.3k)"}
                        </button>
                      ))}
                    </div>
                  </div>
                  <p className="mt-1 min-h-[18px] font-mono text-[0.8125rem] text-[#0B5D45]">
                    {hoveredCell ?? "Hover a matrix cell to inspect exact class counts."}
                  </p>
                  <div className="mt-2 overflow-x-auto">
                    <div
                      className="inline-grid gap-1 rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-2"
                      style={{ gridTemplateColumns: "40px repeat(12, minmax(26px, 1fr))" }}
                    >
                      <div />
                      {clf.classes.map((cls) => (
                        <div
                          key={`col-${cls}`}
                          className="text-center font-mono text-[0.6875rem] font-semibold text-[#4B5563]"
                          title={cls}
                        >
                          {shortClassCode(cls)}
                        </div>
                      ))}
                      {cmSplitEval.confusion_matrix.flatMap((row, rIdx) => [
                        <div
                          key={`row-${clf.classes[rIdx]}`}
                          className="flex items-center justify-end pr-1 font-mono text-[0.6875rem] font-semibold text-[#4B5563]"
                          title={clf.classes[rIdx]}
                        >
                          {shortClassCode(clf.classes[rIdx])}
                        </div>,
                        ...row.map((val, cIdx) => {
                          const intensity = Math.sqrt(val / maxCmVal);
                          const isDiag = rIdx === cIdx;
                          const bg = isDiag
                            ? `rgba(11, 93, 69, ${Math.max(0.08, intensity)})`
                            : val > 0
                              ? `rgba(185, 28, 28, ${Math.max(0.18, Math.min(0.85, intensity * 1.4))})`
                              : "#FFFFFF";
                          return (
                            <div
                              key={`${rIdx}-${cIdx}`}
                              onMouseEnter={() =>
                                setHoveredCell(
                                  `True ${clf.classes[rIdx]} -> Pred ${clf.classes[cIdx]}: ${val} tx`,
                                )
                              }
                              onMouseLeave={() => setHoveredCell(null)}
                              style={{ backgroundColor: bg }}
                              className={`flex h-7 w-7 items-center justify-center rounded text-[0.6875rem] font-mono tabular-nums ${
                                intensity > 0.45 ? "text-white font-semibold" : "text-[#111827]"
                              }`}
                            >
                              {val > 0 ? val : ""}
                            </div>
                          );
                        }),
                      ])}
                    </div>
                  </div>
                </div>
              ) : null}
            </div>
          ) : null}

          {/* Forecaster, Anomaly & RAG Summary Cards */}
          <div className="grid min-w-0 gap-4 md:grid-cols-2 xl:grid-cols-3">
            {evals.forecaster ? (
              <div className="rounded-xl border border-[#E6E4DD] bg-[#F8F7F4] p-4 text-xs">
                <p className="font-semibold text-[#111827]">Conformal Forecaster Backtest</p>
                <dl className="mt-2.5 space-y-1.5 tabular-nums">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-2">
                    <dt className="text-[#4B5563]">Month 5 MAPE vs Naive</dt>
                    <dd className="font-mono font-semibold text-[#0B5D45]">
                      {evals.forecaster.backtest_ty2026.month_5_cutoff.model_income_mape_pct}% vs {evals.forecaster.backtest_ty2026.month_5_cutoff.naive_income_mape_pct}%
                    </dd>
                  </div>
                  <div className="flex flex-wrap items-baseline justify-between gap-x-2">
                    <dt className="text-[#4B5563]">Month 8 MAPE vs Naive</dt>
                    <dd className="font-mono font-semibold text-[#0B5D45]">
                      {evals.forecaster.backtest_ty2026.month_8_cutoff.model_income_mape_pct}% vs {evals.forecaster.backtest_ty2026.month_8_cutoff.naive_income_mape_pct}%
                    </dd>
                  </div>
                  <div className="flex flex-wrap items-baseline justify-between gap-x-2">
                    <dt className="text-[#4B5563]">M5 80% / 95% Coverage</dt>
                    <dd className="font-mono text-[#111827]">
                      {(evals.forecaster.backtest_ty2026.month_5_cutoff.coverage_80_empirical * 100).toFixed(1)}% /{" "}
                      {(evals.forecaster.backtest_ty2026.month_5_cutoff.coverage_95_empirical * 100).toFixed(1)}%
                    </dd>
                  </div>
                </dl>
              </div>
            ) : null}

            {evals.anomaly_scorer ? (
              <div className="rounded-xl border border-[#E6E4DD] bg-[#F8F7F4] p-4 text-xs">
                <p className="font-semibold text-[#111827]">Anomaly &amp; Audit-Risk Scorer</p>
                <dl className="mt-2.5 space-y-1.5 tabular-nums">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-2">
                    <dt className="text-[#4B5563]">OOS Hybrid ROC-AUC</dt>
                    <dd className="font-mono font-semibold text-[#0B5D45]">
                      {evals.anomaly_scorer.oos_eval_metrics.hybrid_roc_auc}
                    </dd>
                  </div>
                  <div className="flex flex-wrap items-baseline justify-between gap-x-2">
                    <dt className="text-[#4B5563]">OOS ML-Only ROC-AUC</dt>
                    <dd className="font-mono font-semibold text-[#111827]">
                      {evals.anomaly_scorer.oos_eval_metrics.ml_only_roc_auc}
                    </dd>
                  </div>
                  <div className="flex flex-wrap items-baseline justify-between gap-x-2">
                    <dt className="text-[#4B5563]">Statutory Rule Recall</dt>
                    <dd className="font-mono font-semibold text-[#0B5D45]">
                      {(evals.anomaly_scorer.oos_eval_metrics.statutory_rule_recall_on_injected * 100).toFixed(0)}%
                    </dd>
                  </div>
                </dl>
              </div>
            ) : null}

            {evals.rag ? (
              <div className="rounded-xl border border-[#E6E4DD] bg-[#F8F7F4] p-4 text-xs">
                <p className="font-semibold text-[#111827]">FBR Statutory Hybrid RAG</p>
                <dl className="mt-2.5 space-y-1.5 tabular-nums">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-2">
                    <dt className="text-[#4B5563]">Hybrid RRF Recall@5</dt>
                    <dd className="font-mono font-semibold text-[#0B5D45]">
                      {(evals.rag.retrieval_comparison.hybrid_rrf.recall_at_5 * 100).toFixed(0)}% (Plain-EN:{" "}
                      {(evals.rag.retrieval_comparison.hybrid_rrf.plain_english_recall_at_5 * 100).toFixed(0)}%)
                    </dd>
                  </div>
                  <div className="flex flex-wrap items-baseline justify-between gap-x-2">
                    <dt className="text-[#4B5563]">Citation Precision / Out-of-Scope Refusal</dt>
                    <dd className="font-mono font-semibold text-[#0B5D45]">
                      {(evals.rag.retrieval_comparison.hybrid_rrf.citation_precision * 100).toFixed(0)}% /{" "}
                      {(evals.rag.out_of_scope_refusal_rate * 100).toFixed(0)}%
                    </dd>
                  </div>
                  <div className="flex flex-wrap items-baseline justify-between gap-x-2">
                    <dt className="text-[#4B5563]">PII Leak Count</dt>
                    <dd className="font-mono font-semibold text-[#0B5D45]">
                      {evals.rag.retrieval_comparison.hybrid_rrf.pii_leak_count}
                    </dd>
                  </div>
                </dl>
              </div>
            ) : null}
          </div>
        </section>
      ) : null}
    </div>
  );
}
