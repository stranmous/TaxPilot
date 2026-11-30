"use client";

import { useEffect, useState } from "react";
import { apiFetch, type StoredSession } from "@/lib/api";
import type {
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

const FEATURE_LABELS: Record<string, string> = {
  expense_to_revenue_ratio: "Business Expense Ratio",
  cash_withdrawal_to_income_ratio: "Cash Withdrawal Share",
  sec116_declared_gap_ratio: "Wealth Statement Gap",
  bank_floor_plug_ratio: "Living Expense Gap",
  wht_to_total_tax_ratio: "Withholding Tax Coverage",
  monthly_inflow_cv: "Income Consistency",
  fx_to_total_income_ratio: "Export Remittance Share",
  unmatched_prc_ratio: "Unmatched e-PRC Share",
  round_number_tx_ratio: "Round-Amount Transactions",
  half_year_turnover_to_100m_ratio: "Bank Turnover vs Rs 100M",
};

function formatFeatureName(key: string): string {
  return (
    FEATURE_LABELS[key] ??
    key
      .replace(/_/g, " ")
      .replace(/\b\w/g, (ch) => ch.toUpperCase())
  );
}

export function RiskAndMlLabView({ session, taxYear, onSessionUpdate }: Props) {
  const [risk, setRisk] = useState<LatestRiskAssessmentOut | RiskScoreResult | null>(null);
  const [riskIn, setRiskIn] = useState<RiskScoreInput | null>(null);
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
        const [latestRisk, profRes, taxRes] = await Promise.all([
          apiFetch<LatestRiskAssessmentOut | null>(
            `/analytics/risk-score/latest?tax_year=${taxYear}`,
            { session, onSessionUpdate, signal: controller.signal },
          ),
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
        setError(err instanceof Error ? err.message : "Failed to load audit risk assessment.");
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
      </div>
    );
  }

  const attributions = risk
    ? "attributions" in risk
      ? risk.attributions
      : risk.ml_attributions
    : [];
  const flags = risk ? risk.statutory_red_flags : [];

  return (
    <div className="min-w-0 space-y-6">
      {error ? (
        <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs font-medium text-red-800">
          {error}
        </div>
      ) : null}

      {risk && riskIn ? (
        <section className="min-w-0 rounded-xl border border-[#E6E4DD] bg-white p-4 sm:p-5">
          <div className="flex flex-col gap-3 border-b border-[#E6E4DD] pb-4 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="text-base font-semibold text-[#111827]">
                Audit Risk Overview (TY{taxYear})
              </h2>
              <p className="text-xs text-[#6B7280]">
                Review compliance warnings and profile factors that may draw FBR scrutiny.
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
              <p className="text-xs text-[#6B7280]">Overall Risk Score</p>
              <p className="mt-1 font-mono text-2xl font-semibold text-[#111827] tabular-nums">
                {risk.overall_score.toFixed(1)}
                <span className="text-sm font-normal text-[#6B7280]"> / 100</span>
              </p>
            </div>
            <div className="rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-3">
              <p className="text-xs text-[#6B7280]">Activity Pattern Score</p>
              <p className="mt-1 font-mono text-2xl font-semibold text-[#111827] tabular-nums">
                {risk.ml_anomaly_score.toFixed(1)}
              </p>
            </div>
            <div className="rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-3">
              <p className="text-xs text-[#6B7280]">Rule Checks Score</p>
              <p className="mt-1 font-mono text-2xl font-semibold text-[#111827] tabular-nums">
                {risk.rule_risk_score.toFixed(1)}
              </p>
            </div>
          </div>

          <div className="mt-5 grid min-w-0 gap-6 lg:grid-cols-12">
            <div className="min-w-0 space-y-3 lg:col-span-6">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-[#4B5563]">
                Risk Factor Breakdown
              </h3>
              <div className="space-y-2">
                {attributions.map((att) => (
                  <div
                    key={att.feature}
                    className="flex items-center justify-between gap-3 rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] px-3 py-2 text-xs"
                  >
                    <div className="min-w-0">
                      <p className="truncate font-medium text-[#111827]">
                        {formatFeatureName(att.feature)}
                      </p>
                      <p className="text-[0.8125rem] text-[#6B7280]">
                        Current: <span className="font-mono">{att.value}</span> · Typical:{" "}
                        <span className="font-mono">{att.peer_median}</span>
                      </p>
                    </div>
                    <span
                      className={`shrink-0 rounded border px-2 py-0.5 text-[0.75rem] font-semibold ${
                        att.direction === "ELEVATED"
                          ? "border-red-200 bg-red-50 text-red-800"
                          : att.direction === "LOW"
                            ? "border-amber-200 bg-amber-50 text-amber-800"
                            : "border-[#D1CFC7] bg-white text-[#374151]"
                      }`}
                    >
                      {att.direction === "ELEVATED"
                        ? "Elevated"
                        : att.direction === "LOW"
                          ? "Low"
                          : "Normal"}
                    </span>
                  </div>
                ))}
              </div>
            </div>

            <div className="min-w-0 space-y-4 lg:col-span-6">
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-[#4B5563]">
                  Compliance Warnings ({flags.length})
                </h3>
                {flags.length === 0 ? (
                  <p className="mt-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900">
                    No compliance warnings detected under current profile inputs.
                  </p>
                ) : (
                  <div className="mt-2 space-y-2">
                    {flags.map((f) => (
                      <div
                        key={f.flag_code}
                        className="rounded-lg border border-red-200 bg-red-50/70 p-3 text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-semibold text-red-900">{f.statutory_ref}</span>
                          <span className="font-mono text-[0.8125rem] text-red-700">
                            +{f.points} pts
                          </span>
                        </div>
                        <p className="mt-1 text-[#374151]">{f.remediation}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <form onSubmit={handleRunRiskCheck} className="rounded-xl border border-[#E6E4DD] bg-[#F8F7F4] p-3.5">
                <p className="text-xs font-semibold text-[#111827]">Check Risk Scenarios</p>
                <div className="mt-2 grid gap-2 text-xs sm:grid-cols-2">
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
                    Sec 154B Reported as Final Tax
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
                  {scoring ? "Checking..." : "Recalculate Risk"}
                </button>
              </form>
            </div>
          </div>
        </section>
      ) : null}
    </div>
  );
}
