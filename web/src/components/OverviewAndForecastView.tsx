"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiFetch, type StoredSession } from "@/lib/api";
import { formatClassification, formatCompactPkr, formatPkr, toNum } from "@/lib/format";
import type {
  TaxComputationInput,
  TaxComputationResult,
  TaxForecastResponse,
  TaxProfileOut,
  TaxSummaryResponse,
  TaxYear,
  TransactionOut,
} from "@/lib/types";

const FISCAL_MONTHS = ["Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Jan", "Feb", "Mar", "Apr", "May", "Jun"];

interface OverviewProps {
  session: StoredSession;
  taxYear: TaxYear;
  onSessionUpdate: (s: StoredSession | null) => void;
  onTaxComputed?: (res: TaxComputationResult) => void;
  onProfileUpdated?: (prof: TaxProfileOut) => void;
}

export function OverviewAndForecastView({
  session,
  taxYear,
  onSessionUpdate,
  onTaxComputed,
  onProfileUpdated,
}: OverviewProps) {
  const [summary, setSummary] = useState<TaxSummaryResponse | null>(null);
  const [profile, setProfile] = useState<TaxProfileOut | null>(null);
  const [txs, setTxs] = useState<TransactionOut[]>([]);
  const [forecast, setForecast] = useState<TaxForecastResponse | null>(null);
  const [monthlyInflowsInput, setMonthlyInflowsInput] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [computing, setComputing] = useState(false);
  const [forecasting, setForecasting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saveBanner, setSaveBanner] = useState<string | null>(null);

  // Editable workbench fields
  const [editInput, setEditInput] = useState<TaxComputationInput | null>(null);

  const runForecastFromSeries = useCallback(
    async (
      series: number[],
      prof: TaxProfileOut,
      taxIn: TaxComputationInput,
      signal?: AbortSignal,
    ) => {
      setForecasting(true);
      try {
        const res = await apiFetch<TaxForecastResponse>("/analytics/forecast", {
          method: "POST",
          session,
          onSessionUpdate,
          signal,
          body: {
            tax_year: taxYear,
            segment: prof.taxpayer_segment,
            ytd_monthly_inflows_pkr: series,
            is_atl_filer: taxIn.is_atl_filer,
            is_pseb_registered: taxIn.is_pseb_registered,
            is_resident: taxIn.is_resident,
            annualized_expense_ratio: 0.12,
            tax_already_paid_or_withheld_pkr: 0,
          },
        });
        setForecast(res);
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setError(err instanceof Error ? err.message : "Forecast failed.");
      } finally {
        setForecasting(false);
      }
    },
    [session, taxYear, onSessionUpdate],
  );

  useEffect(() => {
    const controller = new AbortController();
    let cancelled = false;

    async function load() {
      setLoading(true);
      setError(null);
      try {
        const [sumRes, profRes, txRes] = await Promise.all([
          apiFetch<TaxSummaryResponse>(`/tax/summary?tax_year=${taxYear}`, {
            session,
            onSessionUpdate,
            signal: controller.signal,
          }),
          apiFetch<TaxProfileOut>(`/profile/${taxYear}`, {
            session,
            onSessionUpdate,
            signal: controller.signal,
          }),
          apiFetch<TransactionOut[]>(`/transactions?tax_year=${taxYear}&limit=300`, {
            session,
            onSessionUpdate,
            signal: controller.signal,
          }),
        ]);
        if (cancelled) return;
        setSummary(sumRes);
        setEditInput(sumRes.tax_input);
        setProfile(profRes);
        setTxs(txRes);

        // Derive monthly YTD inflows from CREDIT transactions across fiscal months (Jul=0..Nov=4)
        const monthTotals = [0, 0, 0, 0, 0];
        const fyStartYear = taxYear - 1;
        for (const tx of txRes) {
          if (tx.direction !== "CREDIT") continue;
          const [yStr, mStr] = tx.tx_date.split("-");
          const y = Number(yStr);
          const m = Number(mStr);
          if (y === fyStartYear && m >= 7 && m <= 11) {
            monthTotals[m - 7] += toNum(tx.amount_pkr);
          }
        }
        const hasTxSeries = monthTotals.some((v) => v > 0);
        const totalDeclared =
          toNum(sumRes.tax_result.normal_total_income_pkr) +
          toNum(sumRes.tax_result.ftr_income_total_pkr);
        const initialSeries = hasTxSeries
          ? monthTotals.map((v) => Math.round(v))
          : totalDeclared > 0
            ? Array.from({ length: 5 }, () => Math.round((totalDeclared / 12) * 1.0))
            : [500000, 520000, 510000, 540000, 560000];

        setMonthlyInflowsInput(initialSeries.join(", "));
        await runForecastFromSeries(initialSeries, profRes, sumRes.tax_input, controller.signal);
      } catch (err) {
        if (cancelled || (err instanceof DOMException && err.name === "AbortError")) return;
        setError(err instanceof Error ? err.message : "Failed to load tax overview.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();

    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [session, taxYear, onSessionUpdate, runForecastFromSeries]);

  const handleComputeSave = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!editInput || !summary) return;
    setComputing(true);
    setError(null);
    setSaveBanner(null);
    try {
      const nextInput: TaxComputationInput = { ...editInput, tax_year: taxYear };
      const calcRes = await apiFetch<TaxComputationResult>("/tax/calculate?persist=true", {
        method: "POST",
        session,
        onSessionUpdate,
        body: nextInput,
      });
      setSummary({
        ...summary,
        has_saved_computation: true,
        tax_input: nextInput,
        tax_result: calcRes,
      });
      onTaxComputed?.(calcRes);

      if (profile) {
        const nextProfile: TaxProfileOut = {
          ...profile,
          is_atl_filer: nextInput.is_atl_filer,
          is_pseb_registered: nextInput.is_pseb_registered,
          opt_out_154a_ftr: nextInput.opt_out_154a_ftr,
          is_resident: nextInput.is_resident,
          sales_tax_compliant_flag: nextInput.sales_tax_compliant_flag,
        };
        setProfile(nextProfile);
        onProfileUpdated?.(nextProfile);

        const nums = monthlyInflowsInput
          .split(",")
          .map((s) => Number(s.trim()))
          .filter((n) => Number.isFinite(n) && n >= 0);
        if (nums.length >= 1 && nums.length <= 12) {
          await runForecastFromSeries(nums, nextProfile, nextInput);
        }
      }
      setSaveBanner(`Saved TY${taxYear} tax calculation.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Tax computation failed.");
    } finally {
      setComputing(false);
    }
  };

  const handleRerunForecast = async () => {
    if (!profile || !editInput) return;
    const nums = monthlyInflowsInput
      .split(",")
      .map((s) => Number(s.trim()))
      .filter((n) => Number.isFinite(n) && n >= 0);
    if (nums.length === 0 || nums.length > 12) {
      setError("Enter 1 to 12 comma-separated non-negative monthly PKR inflows.");
      return;
    }
    setError(null);
    await runForecastFromSeries(nums, profile, editInput);
  };

  const fanChartData = useMemo(() => {
    if (!forecast) return [];
    const k = forecast.months_observed;
    const rawParts = monthlyInflowsInput
      .split(",")
      .map((s) => Number(s.trim()))
      .filter((n) => Number.isFinite(n) && n >= 0);
    const ytdVals = rawParts.length === k ? rawParts : Array.from({ length: k }, () => toNum(forecast.ytd_inflow_pkr) / Math.max(1, k));
    const ytdTotal = toNum(forecast.ytd_inflow_pkr);
    const p10Total = toNum(forecast.projected_income_p10_pkr);
    const p50Total = toNum(forecast.projected_income_p50_pkr);
    const p90Total = toNum(forecast.projected_income_p90_pkr);
    const rem = Math.max(1, 12 - k);

    let running = 0;
    return FISCAL_MONTHS.map((label, idx) => {
      if (idx < k) {
        running += ytdVals[idx] ?? 0;
        const val = Math.round(running);
        return {
          month: label,
          ytdActual: val,
          p50: idx === k - 1 ? val : null,
          bandBase: idx === k - 1 ? val : null,
          bandSpread: idx === k - 1 ? 0 : null,
          p10: val,
          p90: val,
        };
      }
      const frac = (idx - (k - 1)) / rem;
      const projP10 = Math.round(ytdTotal + (p10Total - ytdTotal) * frac);
      const projP50 = Math.round(ytdTotal + (p50Total - ytdTotal) * frac);
      const projP90 = Math.round(ytdTotal + (p90Total - ytdTotal) * frac);
      return {
        month: label,
        ytdActual: null,
        p50: projP50,
        bandBase: projP10,
        bandSpread: Math.max(0, projP90 - projP10),
        p10: projP10,
        p90: projP90,
      };
    });
  }, [forecast, monthlyInflowsInput]);

  if (loading) {
    return (
      <div className="space-y-4" aria-busy="true">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-24 animate-pulse rounded-xl border border-[#E6E4DD] bg-white" />
          ))}
        </div>
        <div className="h-80 animate-pulse rounded-xl border border-[#E6E4DD] bg-white" />
      </div>
    );
  }

  if (!summary || !editInput) {
    return (
      <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
        {error ?? "Unable to load tax summary."}
      </div>
    );
  }

  const res = summary.tax_result;
  const payable = toNum(res.admitted_tax_payable_pkr);
  const refundable = toNum(res.refundable_tax_pkr);

  return (
    <div className="min-w-0 space-y-6">
      {error ? (
        <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs font-medium text-red-800">
          {error}
        </div>
      ) : null}
      {saveBanner ? (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-900">
          {saveBanner}
        </div>
      ) : null}

      {/* Headline KPI Row */}
      <section aria-label="Tax KPI Summary" className="grid min-w-0 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-xl border border-[#E6E4DD] bg-white p-4">
          <p className="text-xs font-medium text-[#6B7280]">Total Tax Chargeable · IRIS 9200</p>
          <p className="mt-1.5 text-2xl font-semibold tracking-tight text-[#111827] tabular-nums">
            {formatPkr(res.total_tax_chargeable_pkr)}
          </p>
          <p className="mt-1 text-[0.8125rem] text-[#4B5563]">
            {formatClassification(res.taxpayer_classification)} · {res.finance_act}
          </p>
        </div>

        <div className="rounded-xl border border-[#E6E4DD] bg-white p-4">
          <p className="text-xs font-medium text-[#6B7280]">WHT &amp; Advance Paid · IRIS 9202</p>
          <p className="mt-1.5 text-2xl font-semibold tracking-tight text-[#0B5D45] tabular-nums">
            {formatPkr(res.total_wht_and_advance_paid_pkr)}
          </p>
          <p className="mt-1 text-[0.8125rem] text-[#4B5563]">
            Deducted / Paid credits across Ch XII &amp; Sec 147
          </p>
        </div>

        <div className="rounded-xl border border-[#E6E4DD] bg-white p-4">
          <p className="text-xs font-medium text-[#6B7280]">
            {refundable > 0 ? "Net Refundable · IRIS 9210" : "Net Payable · IRIS 9204"}
          </p>
          <p
            className={`mt-1.5 text-2xl font-semibold tracking-tight tabular-nums ${
              refundable > 0 ? "text-[#0B5D45]" : payable > 0 ? "text-[#B45309]" : "text-[#111827]"
            }`}
          >
            {formatPkr(refundable > 0 ? refundable : payable)}
          </p>
          <p className="mt-1 text-[0.8125rem] text-[#4B5563]">
            Effective rate: <span className="font-mono">{res.effective_tax_rate_percent}%</span>
          </p>
        </div>

        <div className="rounded-xl border border-[#E6E4DD] bg-white p-4">
          <p className="text-xs font-medium text-[#6B7280]">Current Slab Headroom</p>
          <p className="mt-1.5 text-lg font-semibold text-[#111827] tabular-nums">
            {res.slab_headroom.distance_to_next_slab_pkr !== null
              ? formatPkr(res.slab_headroom.distance_to_next_slab_pkr)
              : "Top Bracket"}
          </p>
          <p className="mt-1 truncate text-[0.8125rem] text-[#4B5563]" title={res.slab_headroom.current_slab_label}>
            {res.slab_headroom.current_slab_label}
          </p>
        </div>
      </section>

      <section className="min-w-0 rounded-xl border border-[#E6E4DD] bg-white p-4 sm:p-5">
        <div className="flex flex-col gap-3 border-b border-[#E6E4DD] pb-4 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <h2 className="text-base font-semibold text-[#111827]">
              Year-End Tax Forecast (TY{taxYear})
            </h2>
            <p className="mt-0.5 text-xs text-[#6B7280]">
              Projected year-end income and tax ranges based on{" "}
              <span className="font-mono">{txs.length}</span> transactions
            </p>
          </div>
          {forecast ? (
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-lg border border-[#D1CFC7] bg-[#F8F7F4] px-2.5 py-1 text-xs font-medium text-[#111827] tabular-nums">
                Monthly Reserve Target: <strong className="text-[#0B5D45]">{formatPkr(forecast.recommended_monthly_reserve_pkr)}</strong>
              </span>
            </div>
          ) : null}
        </div>

        {forecast ? (
          <div className="mt-4 space-y-4">
            {forecast.slab_jump_warning ? (
              <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs font-medium text-amber-900">
                {forecast.slab_jump_message.toLowerCase().startsWith("slab-jump")
                  ? forecast.slab_jump_message
                  : `Slab-Jump Warning: ${forecast.slab_jump_message}`}
              </div>
            ) : (
              <div className="rounded-lg border border-emerald-200 bg-emerald-50/70 px-4 py-2.5 text-xs text-emerald-900">
                {forecast.slab_jump_message}
              </div>
            )}

            <div className="grid min-w-0 gap-4 lg:grid-cols-12">
              <div className="h-[290px] w-full min-w-0 lg:col-span-8">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={fanChartData} margin={{ top: 16, right: 16, left: 8, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E6E4DD" />
                    <XAxis dataKey="month" tick={{ fontSize: 12, fill: "#4B5563" }} />
                    <YAxis
                      tickFormatter={(v) => formatCompactPkr(v)}
                      tick={{ fontSize: 12, fill: "#4B5563" }}
                      width={92}
                    />
                    <Tooltip
                      formatter={(value, name) => {
                        if (name === "bandBase") return [null, null];
                        if (name === "bandSpread") return [null, null];
                        const label =
                          name === "ytdActual"
                            ? "YTD Cumulative Inflow"
                            : name === "p50"
                              ? "Projected P50 Trajectory"
                              : String(name);
                        return [formatPkr(Number(value)), label];
                      }}
                      contentStyle={{
                        backgroundColor: "#FFFFFF",
                        borderColor: "#E6E4DD",
                        borderRadius: "8px",
                        fontSize: "12px",
                      }}
                    />
                    <Area
                      type="monotone"
                      dataKey="bandBase"
                      stackId="ci"
                      stroke="none"
                      fill="transparent"
                      isAnimationActive={false}
                    />
                    <Area
                      type="monotone"
                      dataKey="bandSpread"
                      stackId="ci"
                      stroke="#0B5D45"
                      strokeOpacity={0.25}
                      strokeDasharray="4 4"
                      fill="#0B5D45"
                      fillOpacity={0.12}
                      isAnimationActive={false}
                      name="bandSpread"
                    />
                    <Line
                      type="monotone"
                      dataKey="p50"
                      stroke="#0B5D45"
                      strokeWidth={2.5}
                      strokeDasharray="5 4"
                      dot={{ r: 3, fill: "#0B5D45" }}
                      connectNulls={false}
                    />
                    <Line
                      type="monotone"
                      dataKey="ytdActual"
                      stroke="#111827"
                      strokeWidth={2.5}
                      dot={{ r: 3.5, fill: "#111827" }}
                      connectNulls={false}
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>

              <div className="min-w-0 space-y-3 lg:col-span-4">
                <div className="rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-3.5 text-xs">
                  <p className="font-semibold text-[#111827]">June 30 Projections</p>
                  <dl className="mt-2.5 space-y-2 tabular-nums">
                    <div className="flex justify-between">
                      <dt className="text-[#4B5563]">Conservative Income / Tax</dt>
                      <dd className="font-mono font-medium text-[#111827]">
                        {formatCompactPkr(forecast.projected_income_p10_pkr)} / {formatCompactPkr(forecast.projected_tax_p10_pkr)}
                      </dd>
                    </div>
                    <div className="flex justify-between">
                      <dt className="text-[#0B5D45] font-medium">Expected Income / Tax</dt>
                      <dd className="font-mono font-semibold text-[#0B5D45]">
                        {formatCompactPkr(forecast.projected_income_p50_pkr)} / {formatCompactPkr(forecast.projected_tax_p50_pkr)}
                      </dd>
                    </div>
                    <div className="flex justify-between">
                      <dt className="text-[#4B5563]">High Est. Income / Tax</dt>
                      <dd className="font-mono font-medium text-[#111827]">
                        {formatCompactPkr(forecast.projected_income_p90_pkr)} / {formatCompactPkr(forecast.projected_tax_p90_pkr)}
                      </dd>
                    </div>
                  </dl>
                </div>

                <div>
                  <label htmlFor="ytd-series" className="block text-xs font-semibold text-[#111827]">
                    Monthly Income Amounts (Jul onward, comma-separated PKR)
                  </label>
                  <textarea
                    id="ytd-series"
                    rows={2}
                    value={monthlyInflowsInput}
                    onChange={(e) => setMonthlyInflowsInput(e.target.value)}
                    className="tp-input mt-1 font-mono text-xs"
                  />
                  <button
                    type="button"
                    disabled={forecasting}
                    onClick={handleRerunForecast}
                    className="mt-2 w-full rounded-lg border border-[#D1CFC7] bg-white px-3 py-1.5 text-xs font-semibold text-[#111827] hover:bg-[#F2F0EA] disabled:opacity-60"
                  >
                    {forecasting ? "Forecasting..." : "Update Forecast"}
                  </button>
                </div>
              </div>
            </div>
          </div>
        ) : null}
      </section>

      <div className="space-y-6">
        <section className="min-w-0 rounded-xl border border-[#E6E4DD] bg-white p-4 sm:p-5">
          <h2 className="text-base font-semibold text-[#111827]">
            Tax Calculator (TY{taxYear})
          </h2>
          <p className="mt-0.5 text-xs text-[#6B7280]">
            Adjust your figures to recalculate tax slabs, minimum tax, and tax credits.
          </p>

          <form onSubmit={handleComputeSave} className="mt-4 space-y-4">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <div>
                <label htmlFor="wb-salary" className="block text-xs font-medium text-[#374151]">
                  Salary Income (PKR)
                </label>
                <input
                  id="wb-salary"
                  type="number"
                  min={0}
                  step="1000"
                  value={editInput.salary_income_pkr}
                  onChange={(e) => setEditInput({ ...editInput, salary_income_pkr: Number(e.target.value) || 0 })}
                  className="tp-input mt-1 font-mono tabular-nums"
                />
              </div>
              <div>
                <label htmlFor="wb-itfx" className="block text-xs font-medium text-[#374151]">
                  IT Export FX §154A (PKR)
                </label>
                <input
                  id="wb-itfx"
                  type="number"
                  min={0}
                  step="1000"
                  value={editInput.exports_it_fx_pkr}
                  onChange={(e) => setEditInput({ ...editInput, exports_it_fx_pkr: Number(e.target.value) || 0 })}
                  className="tp-input mt-1 font-mono tabular-nums"
                />
              </div>
              <div>
                <label htmlFor="wb-154b" className="block text-xs font-medium text-[#374151]">
                  Creator Income §154B (PKR)
                </label>
                <input
                  id="wb-154b"
                  type="number"
                  min={0}
                  step="1000"
                  value={editInput.creator_income_154b_gross_pkr}
                  onChange={(e) =>
                    setEditInput({ ...editInput, creator_income_154b_gross_pkr: Number(e.target.value) || 0 })
                  }
                  className="tp-input mt-1 font-mono tabular-nums"
                />
              </div>
              <div>
                <label htmlFor="wb-153" className="block text-xs font-medium text-[#374151]">
                  Local Services §153 (PKR)
                </label>
                <input
                  id="wb-153"
                  type="number"
                  min={0}
                  step="1000"
                  value={editInput.local_services_153_gross_pkr}
                  onChange={(e) =>
                    setEditInput({ ...editInput, local_services_153_gross_pkr: Number(e.target.value) || 0 })
                  }
                  className="tp-input mt-1 font-mono tabular-nums"
                />
              </div>
              <div>
                <label htmlFor="wb-61" className="block text-xs font-medium text-[#374151]">
                  Donations §61 (PKR)
                </label>
                <input
                  id="wb-61"
                  type="number"
                  min={0}
                  step="1000"
                  value={editInput.charitable_donations_61_pkr}
                  onChange={(e) =>
                    setEditInput({ ...editInput, charitable_donations_61_pkr: Number(e.target.value) || 0 })
                  }
                  className="tp-input mt-1 font-mono tabular-nums"
                />
              </div>
              <div>
                <label htmlFor="wb-63" className="block text-xs font-medium text-[#374151]">
                  VPS Pension §63 (PKR)
                </label>
                <input
                  id="wb-63"
                  type="number"
                  min={0}
                  step="1000"
                  value={editInput.vps_contribution_63_pkr}
                  onChange={(e) =>
                    setEditInput({ ...editInput, vps_contribution_63_pkr: Number(e.target.value) || 0 })
                  }
                  className="tp-input mt-1 font-mono tabular-nums"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-4 border-t border-[#E6E4DD] pt-3">
              <div className="flex flex-wrap gap-4 text-xs text-[#374151]">
                <label className="inline-flex items-center gap-2 font-medium">
                  <input
                    type="checkbox"
                    checked={editInput.is_atl_filer}
                    onChange={(e) => setEditInput({ ...editInput, is_atl_filer: e.target.checked })}
                    className="h-4 w-4 rounded border-[#D1CFC7] text-[#0B5D45]"
                  />
                  ATL Filer
                </label>
                <label className="inline-flex items-center gap-2 font-medium">
                  <input
                    type="checkbox"
                    checked={editInput.is_pseb_registered}
                    onChange={(e) => setEditInput({ ...editInput, is_pseb_registered: e.target.checked })}
                    className="h-4 w-4 rounded border-[#D1CFC7] text-[#0B5D45]"
                  />
                  PSEB Registered (0.25%)
                </label>
                <label className="inline-flex items-center gap-2 font-medium">
                  <input
                    type="checkbox"
                    checked={editInput.opt_out_154a_ftr}
                    onChange={(e) => setEditInput({ ...editInput, opt_out_154a_ftr: e.target.checked })}
                    className="h-4 w-4 rounded border-[#D1CFC7] text-[#0B5D45]"
                  />
                  Opt-Out §154A FTR
                </label>
              </div>

              <button
                type="submit"
                disabled={computing}
                className="rounded-lg bg-[#0B5D45] px-4 py-2 text-xs font-semibold text-white transition hover:bg-[#094A37] disabled:opacity-60"
              >
                {computing ? "Calculating..." : "Recalculate & Save Tax"}
              </button>
            </div>
          </form>
        </section>

        <section className="min-w-0 rounded-xl border border-[#E6E4DD] bg-white p-4 sm:p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
            <div>
              <h2 id="trace-table-caption" className="text-base font-semibold text-[#111827]">
                Calculation Breakdown
              </h2>
              <p className="text-xs text-[#6B7280]">
                Step-by-step tax computation and statutory references.
              </p>
            </div>
          </div>

          <div tabIndex={0} role="region" aria-labelledby="trace-table-caption" className="tp-table-wrapper">
            <table className="tp-table tp-stack-mobile">
              <caption className="visually-hidden">Tax calculation breakdown steps</caption>
              <thead>
                <tr>
                  <th>Step</th>
                  <th>Statute</th>
                  <th>Formula</th>
                  <th className="text-right">Amount</th>
                </tr>
              </thead>
              <tbody>
                {res.trace.map((st) => (
                  <tr key={st.step_id}>
                    <th scope="row" className="tp-row-head">
                      <span className="block">{st.label}</span>
                      {st.notes ? <span className="block text-[0.8125rem] font-normal text-[#6B7280]">{st.notes}</span> : null}
                    </th>
                    <td data-label="Statute" className="break-words font-mono text-xs text-[#1D4ED8]">
                      {st.statutory_ref}
                    </td>
                    <td data-label="Formula" className="break-words font-mono text-xs text-[#4B5563]">
                      {st.formula}
                    </td>
                    <td data-label="Amount" className="whitespace-nowrap text-right font-mono font-semibold tabular-nums">
                      {formatPkr(st.amount_pkr)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
}
