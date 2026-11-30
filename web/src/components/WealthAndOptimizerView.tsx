"use client";

import { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiFetch, type StoredSession } from "@/lib/api";
import { formatCompactPkr, formatPkr, toNum } from "@/lib/format";
import type {
  SimulationBatchResult,
  TaxSummaryResponse,
  TaxYear,
  WealthReconciliationInput,
  WealthReconciliationResult,
  WealthSummaryResponse,
} from "@/lib/types";

interface Props {
  session: StoredSession;
  taxYear: TaxYear;
  onSessionUpdate: (s: StoredSession | null) => void;
}

export function WealthAndOptimizerView({ session, taxYear, onSessionUpdate }: Props) {
  const [wealthIn, setWealthIn] = useState<WealthReconciliationInput | null>(null);
  const [wealthRes, setWealthRes] = useState<WealthReconciliationResult | null>(null);
  const [taxSum, setTaxSum] = useState<TaxSummaryResponse | null>(null);
  const [simRes, setSimRes] = useState<SimulationBatchResult | null>(null);
  const [simParams, setSimParams] = useState({
    pseb_annual_fee_pkr: 1000,
    unclaimed_sec236_telecom_pkr: 18000,
    unclaimed_sec236y_card_pkr: 6000,
    proposed_vps_contribution_pkr: 400000,
    proposed_donation_61_pkr: 200000,
  });
  const [loading, setLoading] = useState(true);
  const [reconciling, setReconciling] = useState(false);
  const [simulating, setSimulating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);
  const [bannerTone, setBannerTone] = useState<"success" | "warning">("success");

  useEffect(() => {
    const controller = new AbortController();
    let cancelled = false;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const [wRes, tRes] = await Promise.all([
          apiFetch<WealthSummaryResponse>(`/wealth/summary?tax_year=${taxYear}`, {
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
        setWealthIn(wRes.wealth_input);
        setWealthRes(wRes.wealth_result);
        setTaxSum(tRes);

        const sRes = await apiFetch<SimulationBatchResult>("/tax/simulate", {
          method: "POST",
          session,
          onSessionUpdate,
          signal: controller.signal,
          body: {
            baseline_input: tRes.tax_input,
            params: simParams,
          },
        });
        if (!cancelled) setSimRes(sRes);
      } catch (err) {
        if (cancelled || (err instanceof DOMException && err.name === "AbortError")) return;
        setError(err instanceof Error ? err.message : "Failed to load Sec 116 wealth & optimizer.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => {
      cancelled = true;
      controller.abort();
    };
    // simParams intentionally triggered via dedicated button
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session, taxYear, onSessionUpdate]);

  const handleReconcile = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!wealthIn) return;
    setReconciling(true);
    setError(null);
    setBanner(null);
    try {
      const updated = await apiFetch<WealthReconciliationResult>("/wealth/reconcile?persist=true", {
        method: "POST",
        session,
        onSessionUpdate,
        body: { ...wealthIn, tax_year: taxYear },
      });
      setWealthRes(updated);
      const ok = updated.reconciliation_status === "RECONCILED" && !updated.expense_underdeclaration_flag;
      setBannerTone(ok ? "success" : "warning");
      setBanner(
        ok
          ? "Section 116 wealth statement reconciled."
          : `Unreconciled wealth gap: ${formatPkr(updated.unreconciled_amount_pkr, 2)}`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Wealth reconciliation failed.");
    } finally {
      setReconciling(false);
    }
  };

  const handleRunSimulations = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!taxSum) return;
    setSimulating(true);
    setError(null);
    try {
      const sRes = await apiFetch<SimulationBatchResult>("/tax/simulate", {
        method: "POST",
        session,
        onSessionUpdate,
        body: {
          baseline_input: taxSum.tax_input,
          params: simParams,
        },
      });
      setSimRes(sRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Simulation failed.");
    } finally {
      setSimulating(false);
    }
  };

  if (loading) {
    return (
      <div className="space-y-4" aria-busy="true">
        <div className="h-64 animate-pulse rounded-xl border border-[#E6E4DD] bg-white" />
        <div className="h-64 animate-pulse rounded-xl border border-[#E6E4DD] bg-white" />
      </div>
    );
  }

  if (!wealthIn || !wealthRes) {
    return (
      <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
        {error ?? "Unable to load Sec 116 wealth data."}
      </div>
    );
  }

  const isReconciled = wealthRes.reconciliation_status === "RECONCILED" && !wealthRes.expense_underdeclaration_flag;
  const floorChartData = [
    {
      name: "Declared 7089",
      fullLabel: "Declared Expenses (7089)",
      amount: toNum(wealthRes.declared_personal_expenses_7089_pkr),
      fill: wealthRes.expense_underdeclaration_flag ? "#B91C1C" : "#0B5D45",
    },
    {
      name: "85% Floor",
      fullLabel: "85% Statutory Floor",
      amount: toNum(wealthRes.bank_inferred_expense_floor_pkr) * 0.85,
      fill: "#D97706",
    },
    {
      name: "Bank Floor",
      fullLabel: "Bank-Inferred Floor",
      amount: toNum(wealthRes.bank_inferred_expense_floor_pkr),
      fill: "#4B5563",
    },
  ];

  const shortScenarioLabels: Record<string, string> = {
    pseb_registration: "PSEB 0.25%",
    sec154a_opt_out: "§154A Opt-Out",
    unclaimed_wht_recovery: "WHT Credit",
    sec63_vps_contribution: "§63 VPS",
    sec61_charitable_donation: "§61 Charity",
    atl_filer_status: "ATL Shield",
  };
  const simChartData =
    simRes?.scenarios.map((s) => {
      const raw = s.applicable ? toNum(s.net_cash_benefit_pkr) : 0;
      const scaled = raw === 0 ? 0 : Math.sign(raw) * Math.sqrt(Math.abs(raw));
      return {
        name: shortScenarioLabels[s.scenario_id] ?? s.title.slice(0, 14),
        fullLabel: s.title,
        savings: raw,
        scaled,
        applicable: s.applicable,
      };
    }) ?? [];

  return (
    <div className="min-w-0 space-y-6">
      {error ? (
        <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs font-medium text-red-800">
          {error}
        </div>
      ) : null}
      {banner ? (
        <div
          role={bannerTone === "warning" ? "alert" : "status"}
          className={`rounded-xl border px-4 py-3 text-xs font-medium ${
            bannerTone === "warning"
              ? "border-amber-300 bg-amber-50 text-amber-950"
              : "border-emerald-200 bg-emerald-50 text-emerald-900"
          }`}
        >
          {banner}
        </div>
      ) : null}

      {/* Section 116 Wealth Reconciliation Solver */}
      <section className="min-w-0 rounded-xl border border-[#E6E4DD] bg-white p-4 sm:p-5">
        <div className="flex flex-col gap-3 border-b border-[#E6E4DD] pb-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-base font-semibold text-[#111827]">
              Section 116 Wealth Statement (TY{taxYear})
            </h2>
            <p className="text-xs text-[#6B7280]">
              Opening Net Wealth + Inflows (7049) − Outflows − Tax Paid = Closing Net Wealth (7090)
            </p>
          </div>
          <span
            className={`w-fit rounded-lg border px-3 py-1 text-xs font-semibold ${
              isReconciled
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : "border-red-200 bg-red-50 text-red-800"
            }`}
          >
            {isReconciled ? "Reconciled" : "Unreconciled"} · Gap {formatPkr(wealthRes.unreconciled_amount_pkr, 2)}
          </span>
        </div>

        {/* Equation Strip */}
        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
          {[
            { label: "Opening Net Wealth", val: wealthRes.opening_net_wealth_pkr },
            { label: "(+) Total Inflows (7049)", val: wealthRes.total_inflows_7049_pkr },
            { label: "(-) Total Outflows & Tax", val: wealthRes.total_outflows_pkr },
            { label: "(=) Closing Net Wealth", val: wealthRes.closing_net_wealth_pkr },
            { label: "Unreconciled Gap", val: wealthRes.unreconciled_amount_pkr },
          ].map((k) => (
            <div key={k.label} className="rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-3">
              <p className="text-[0.8125rem] text-[#6B7280]">{k.label}</p>
              <p className="mt-1 font-mono text-sm font-semibold text-[#111827] tabular-nums">
                {formatPkr(k.val, 2)}
              </p>
            </div>
          ))}
        </div>

        <p className="mt-3 rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] px-3.5 py-2.5 text-xs text-[#374151]">
          {wealthRes.explanation}
        </p>

        {wealthRes.warnings.map((w, idx) => (
          <div
            key={idx}
            className="mt-2.5 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-800"
          >
            {w}
          </div>
        ))}

        <div className="mt-5 grid min-w-0 gap-6 lg:grid-cols-12">
          <form onSubmit={handleReconcile} className="min-w-0 space-y-3 lg:col-span-7">
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="w-open" className="block text-xs font-medium text-[#374151]">
                  Opening Assets (PKR)
                </label>
                <input
                  id="w-open"
                  type="number"
                  min={0}
                  value={wealthIn.opening_assets_pkr}
                  onChange={(e) => setWealthIn({ ...wealthIn, opening_assets_pkr: Number(e.target.value) || 0 })}
                  className="tp-input mt-1 font-mono tabular-nums"
                />
              </div>
              <div>
                <label htmlFor="w-close" className="block text-xs font-medium text-[#374151]">
                  Closing Assets (PKR)
                </label>
                <input
                  id="w-close"
                  type="number"
                  min={0}
                  value={wealthIn.closing_assets_pkr}
                  onChange={(e) => setWealthIn({ ...wealthIn, closing_assets_pkr: Number(e.target.value) || 0 })}
                  className="tp-input mt-1 font-mono tabular-nums"
                />
              </div>
              <div>
                <label htmlFor="w-inflow-norm" className="block text-xs font-medium text-[#374151]">
                  Inflows Normal Regime 7031 (PKR)
                </label>
                <input
                  id="w-inflow-norm"
                  type="number"
                  min={0}
                  value={wealthIn.inflow_normal_income_7031_pkr}
                  onChange={(e) =>
                    setWealthIn({ ...wealthIn, inflow_normal_income_7031_pkr: Number(e.target.value) || 0 })
                  }
                  className="tp-input mt-1 font-mono tabular-nums"
                />
              </div>
              <div>
                <label htmlFor="w-inflow-ftr" className="block text-xs font-medium text-[#374151]">
                  Inflows FTR / Sec 154A 7033 (PKR)
                </label>
                <input
                  id="w-inflow-ftr"
                  type="number"
                  min={0}
                  value={wealthIn.inflow_ftr_income_7033_pkr}
                  onChange={(e) =>
                    setWealthIn({ ...wealthIn, inflow_ftr_income_7033_pkr: Number(e.target.value) || 0 })
                  }
                  className="tp-input mt-1 font-mono tabular-nums"
                />
              </div>
              <div>
                <label htmlFor="w-exp" className="block text-xs font-medium text-[#374151]">
                  Personal Expenses Annex-F 7089 (PKR)
                </label>
                <input
                  id="w-exp"
                  type="number"
                  min={0}
                  value={wealthIn.declared_personal_expenses_7089_pkr}
                  onChange={(e) =>
                    setWealthIn({ ...wealthIn, declared_personal_expenses_7089_pkr: Number(e.target.value) || 0 })
                  }
                  className="tp-input mt-1 font-mono tabular-nums"
                />
              </div>
              <div>
                <label htmlFor="w-taxpaid" className="block text-xs font-medium text-[#374151]">
                  Income Tax Paid Outflow (PKR)
                </label>
                <input
                  id="w-taxpaid"
                  type="number"
                  min={0}
                  value={wealthIn.tax_paid_outflow_pkr}
                  onChange={(e) => setWealthIn({ ...wealthIn, tax_paid_outflow_pkr: Number(e.target.value) || 0 })}
                  className="tp-input mt-1 font-mono tabular-nums"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={reconciling}
              className="rounded-lg bg-[#0B5D45] px-4 py-2 text-xs font-semibold text-white hover:bg-[#094A37] disabled:opacity-60"
            >
              {reconciling ? "Reconciling..." : "Save & Reconcile"}
            </button>
          </form>

          {/* Bank-Inferred Expense Floor Chart */}
          <div className="min-w-0 rounded-xl border border-[#E6E4DD] bg-[#F8F7F4] p-4 lg:col-span-5">
            <h3 className="text-xs font-semibold text-[#111827]">
              Declared Expenses vs Bank Outflows
            </h3>
            <p className="mt-0.5 text-[0.8125rem] text-[#6B7280]">
              Checks if declared personal expenses match at least 85% of bank living debits.
            </p>
            <div className="mt-3 h-[215px] w-full min-w-0">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={floorChartData} margin={{ top: 18, right: 16, left: 8, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E6E4DD" />
                  <XAxis dataKey="name" interval={0} tick={{ fontSize: 12, fill: "#4B5563" }} />
                  <YAxis tickFormatter={(v) => formatCompactPkr(v)} tick={{ fontSize: 12, fill: "#4B5563" }} width={88} />
                  <Tooltip
                    labelFormatter={(label, payload) => {
                      const entry = payload?.[0]?.payload as { fullLabel?: string } | undefined;
                      return entry?.fullLabel ?? String(label);
                    }}
                    formatter={(val) => [formatPkr(Number(val)), "PKR Amount"]}
                  />
                  <Bar dataKey="amount" radius={[6, 6, 0, 0]} isAnimationActive={false}>
                    {floorChartData.map((d) => (
                      <Cell key={d.name} fill={d.fill} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      </section>

      {/* 6-Scenario What-If Tax Optimizer */}
      <section className="min-w-0 rounded-xl border border-[#E6E4DD] bg-white p-4 sm:p-5">
        <div className="flex flex-col gap-3 border-b border-[#E6E4DD] pb-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-base font-semibold text-[#111827]">
              Tax Savings Scenarios (TY{taxYear})
            </h2>
            <p className="text-xs text-[#6B7280]">
              Models PSEB registration, §154A(3) opt-out, unclaimed WHT recovery, §63 VPS, §61 donations &amp; ATL restoration.
            </p>
          </div>
          {simRes ? (
            <span className="w-fit rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-semibold text-[#0B5D45] tabular-nums">
              Total Identified Savings: {formatPkr(simRes.total_identified_savings_pkr)}
            </span>
          ) : null}
        </div>

        <form onSubmit={handleRunSimulations} className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
          <div>
            <label htmlFor="sim-vps" className="block text-[0.8125rem] font-medium text-[#374151]">
              Proposed VPS §63 (PKR)
            </label>
            <input
              id="sim-vps"
              type="number"
              min={0}
              value={simParams.proposed_vps_contribution_pkr}
              onChange={(e) =>
                setSimParams({ ...simParams, proposed_vps_contribution_pkr: Number(e.target.value) || 0 })
              }
              className="tp-input mt-1 font-mono text-xs"
            />
          </div>
          <div>
            <label htmlFor="sim-don" className="block text-[0.8125rem] font-medium text-[#374151]">
              Proposed Donation §61
            </label>
            <input
              id="sim-don"
              type="number"
              min={0}
              value={simParams.proposed_donation_61_pkr}
              onChange={(e) =>
                setSimParams({ ...simParams, proposed_donation_61_pkr: Number(e.target.value) || 0 })
              }
              className="tp-input mt-1 font-mono text-xs"
            />
          </div>
          <div>
            <label htmlFor="sim-236" className="block text-[0.8125rem] font-medium text-[#374151]">
              Unclaimed §236 Telecom
            </label>
            <input
              id="sim-236"
              type="number"
              min={0}
              value={simParams.unclaimed_sec236_telecom_pkr}
              onChange={(e) =>
                setSimParams({ ...simParams, unclaimed_sec236_telecom_pkr: Number(e.target.value) || 0 })
              }
              className="tp-input mt-1 font-mono text-xs"
            />
          </div>
          <div>
            <label htmlFor="sim-236y" className="block text-[0.8125rem] font-medium text-[#374151]">
              Unclaimed §236Y Card
            </label>
            <input
              id="sim-236y"
              type="number"
              min={0}
              value={simParams.unclaimed_sec236y_card_pkr}
              onChange={(e) =>
                setSimParams({ ...simParams, unclaimed_sec236y_card_pkr: Number(e.target.value) || 0 })
              }
              className="tp-input mt-1 font-mono text-xs"
            />
          </div>
          <div className="flex items-end sm:col-span-2 xl:col-span-1">
            <button
              type="submit"
              disabled={simulating}
              className="w-full rounded-lg bg-[#0B5D45] px-3 py-2 text-xs font-semibold text-white hover:bg-[#094A37] disabled:opacity-60"
            >
              {simulating ? "Calculating..." : "Calculate Savings"}
            </button>
          </div>
        </form>

        {simRes ? (
          <div className="mt-5 space-y-4">
            {simChartData.length > 0 ? (
              <div className="rounded-xl border border-[#E6E4DD] bg-[#F8F7F4] p-3">
                <div className="mb-1 flex flex-wrap items-center justify-between gap-2 px-1">
                  <p className="text-[0.8125rem] font-medium text-[#4B5563]">
                    Estimated Net Impact by Scenario
                  </p>
                  <div className="flex items-center gap-3 text-[0.75rem] text-[#6B7280]">
                    <span className="inline-flex items-center gap-1">
                      <span className="inline-block h-2.5 w-2.5 rounded-xs bg-[#0B5D45]" /> Savings
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <span className="inline-block h-2.5 w-2.5 rounded-xs bg-[#B91C1C]" /> Extra Tax
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <span className="inline-block h-2.5 w-2.5 rounded-xs bg-[#9CA3AF]" /> N/A
                    </span>
                  </div>
                </div>
                <div className="h-[245px] w-full min-w-0">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={simChartData} margin={{ top: 16, right: 16, left: 8, bottom: 16 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E6E4DD" />
                      <XAxis
                        dataKey="name"
                        interval={0}
                        angle={-15}
                        textAnchor="end"
                        height={54}
                        tick={{ fontSize: 12, fill: "#4B5563" }}
                      />
                      <YAxis
                        tickFormatter={(v) => {
                          const n = Number(v);
                          const unscaled = Math.sign(n) * n * n;
                          return formatCompactPkr(unscaled);
                        }}
                        tick={{ fontSize: 12, fill: "#4B5563" }}
                        width={88}
                      />
                      <Tooltip
                        labelFormatter={(label, payload) => {
                          const entry = payload?.[0]?.payload as { fullLabel?: string } | undefined;
                          return entry?.fullLabel ?? String(label);
                        }}
                        formatter={(_val, _name, item) => {
                          const entry = item?.payload as { savings?: number; applicable?: boolean } | undefined;
                          if (entry && !entry.applicable) {
                            return ["Not applicable to profile", "Net Cash Benefit"];
                          }
                          return [formatPkr(entry?.savings ?? 0), "Net Cash Benefit"];
                        }}
                      />
                      <Bar dataKey="scaled" radius={[6, 6, 6, 6]} isAnimationActive={false}>
                        {simChartData.map((d) => (
                          <Cell
                            key={d.name}
                            fill={!d.applicable || d.savings === 0 ? "#9CA3AF" : d.savings > 0 ? "#0B5D45" : "#B91C1C"}
                          />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            ) : null}

            <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
              {simRes.scenarios.map((sc) => {
                const isBest = sc.scenario_id === simRes.best_scenario_id && sc.applicable;
                return (
                  <article
                    key={sc.scenario_id}
                    className={`flex flex-col justify-between rounded-xl border p-4 ${
                      isBest
                        ? "border-[#0B5D45] bg-[#ECFDF5]/60"
                        : sc.applicable
                          ? "border-[#E6E4DD] bg-white"
                          : "border-[#E6E4DD] bg-[#F8F7F4] opacity-75"
                    }`}
                  >
                    <div>
                      <div className="flex items-start justify-between gap-2">
                        <h3 className="text-sm font-semibold text-[#111827]">{sc.title}</h3>
                        {isBest ? (
                          <span className="shrink-0 rounded bg-[#0B5D45] px-1.5 py-0.5 text-[0.75rem] font-semibold text-white">
                            Best
                          </span>
                        ) : null}
                      </div>
                      <p className="mt-0.5 font-mono text-[0.8125rem] text-[#1D4ED8]">{sc.statutory_ref}</p>
                      <p className="mt-2 text-xs leading-relaxed text-[#4B5563]">{sc.action_summary}</p>
                    </div>

                    <div className="mt-3 flex items-center justify-between border-t border-[#E6E4DD] pt-2.5 text-xs tabular-nums">
                      <span className="text-[#6B7280]">Net Cash Benefit</span>
                      <span className={`font-mono font-semibold ${toNum(sc.net_cash_benefit_pkr) > 0 ? "text-[#0B5D45]" : "text-[#4B5563]"}`}>
                        {formatPkr(sc.net_cash_benefit_pkr)}
                      </span>
                    </div>
                  </article>
                );
              })}
            </div>
          </div>
        ) : null}
      </section>
    </div>
  );
}
