"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch, type StoredSession } from "@/lib/api";
import { severityClasses } from "@/lib/format";
import type { ComplianceCalendarResponse, ComplianceEventOut, TaxYear } from "@/lib/types";

const DEFAULT_AS_OF = "2026-11-22";
const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

interface Props {
  session: StoredSession;
  taxYear: TaxYear;
  onSessionUpdate: (s: StoredSession | null) => void;
  onAlertsCountChange?: (openCount: number) => void;
}

export function ComplianceView({
  session,
  taxYear,
  onSessionUpdate,
  onAlertsCountChange,
}: Props) {
  const [asOf, setAsOf] = useState(DEFAULT_AS_OF);
  const lastValidAsOf = useRef(DEFAULT_AS_OF);
  const [calendar, setCalendar] = useState<ComplianceCalendarResponse | null>(null);
  const [statusFilter, setStatusFilter] = useState<"ALL" | "OPEN" | "COMPLETED" | "RESOLVED">("ALL");
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isDateValid = ISO_DATE_RE.test(asOf);

  const loadCalendar = useCallback(
    async (evalDate: string, signal?: AbortSignal) => {
      const res = await apiFetch<ComplianceCalendarResponse>(
        `/compliance/calendar?tax_year=${taxYear}&as_of=${evalDate}&refresh=true`,
        { session, onSessionUpdate, signal },
      );
      setCalendar(res);
      onAlertsCountChange?.(
        res.events.filter((e) => e.status === "OPEN" && e.severity !== "INFO").length,
      );
    },
    [session, taxYear, onSessionUpdate, onAlertsCountChange],
  );

  useEffect(() => {
    if (!ISO_DATE_RE.test(asOf)) {
      setLoading(false);
      return;
    }
    lastValidAsOf.current = asOf;
    const controller = new AbortController();
    let cancelled = false;
    setLoading(true);
    setError(null);
    loadCalendar(asOf, controller.signal)
      .catch((err) => {
        if (cancelled || (err instanceof DOMException && err.name === "AbortError")) return;
        setError(err instanceof Error ? err.message : "Failed to load compliance calendar.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [loadCalendar, asOf]);

  const handleManualSync = async () => {
    if (!ISO_DATE_RE.test(asOf)) return;
    lastValidAsOf.current = asOf;
    setSyncing(true);
    setError(null);
    try {
      const res = await apiFetch<ComplianceCalendarResponse>(
        `/compliance/sync?tax_year=${taxYear}&as_of=${asOf}`,
        { method: "POST", session, onSessionUpdate },
      );
      setCalendar(res);
      onAlertsCountChange?.(
        res.events.filter((e) => e.status === "OPEN" && e.severity !== "INFO").length,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to sync compliance rules.");
    } finally {
      setSyncing(false);
    }
  };

  const handleStatusChange = async (evId: string, newStatus: "OPEN" | "COMPLETED" | "DISMISSED") => {
    const evalDate = ISO_DATE_RE.test(asOf) ? asOf : lastValidAsOf.current;
    setError(null);
    try {
      await apiFetch<ComplianceEventOut>(`/compliance/events/${evId}`, {
        method: "PATCH",
        session,
        onSessionUpdate,
        body: { status: newStatus },
      });
      await loadCalendar(evalDate);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update compliance event.");
    }
  };

  if (loading) {
    return <div className="h-72 animate-pulse rounded-xl border border-[#E6E4DD] bg-white" aria-busy="true" />;
  }

  const events = calendar?.events ?? [];
  const filtered =
    statusFilter === "ALL" ? events : events.filter((e) => e.status === statusFilter);

  return (
    <div className="min-w-0 space-y-6">
      {error ? (
        <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs font-medium text-red-800">
          {error}
        </div>
      ) : null}

      <section className="min-w-0 rounded-xl border border-[#E6E4DD] bg-white p-4 sm:p-5">
        <div className="flex flex-col gap-3 border-b border-[#E6E4DD] pb-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-base font-semibold text-[#111827]">
              Compliance Deadlines (TY{taxYear})
            </h2>
            <p className="text-xs text-[#6B7280]">
              Track filing dates, quarterly advance tax installments, and required documents.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <label htmlFor="comp-asof" className="text-xs font-medium text-[#4B5563]">
              As of Date:
            </label>
            <input
              id="comp-asof"
              type="date"
              value={asOf}
              aria-invalid={!isDateValid}
              aria-describedby={!isDateValid ? "comp-asof-error" : undefined}
              onChange={(e) => setAsOf(e.target.value)}
              className={`rounded-lg border px-2.5 py-1 font-mono text-xs text-[#111827] ${
                !isDateValid ? "border-amber-500 bg-amber-50" : "border-[#D1CFC7] bg-white"
              }`}
            />
            {!isDateValid ? (
              <button
                type="button"
                onClick={() => setAsOf(DEFAULT_AS_OF)}
                className="rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-900 hover:bg-amber-100"
              >
                Reset Date
              </button>
            ) : null}
            <button
              type="button"
              disabled={syncing || !isDateValid}
              onClick={handleManualSync}
              className="rounded-lg bg-[#0B5D45] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#094A37] disabled:opacity-60"
            >
              {syncing ? "Refreshing..." : "Refresh"}
            </button>
          </div>
        </div>

        {!isDateValid ? (
          <p id="comp-asof-error" role="status" className="mt-2 text-xs font-medium text-amber-800">
            Enter a valid YYYY-MM-DD date or click Reset Date ({DEFAULT_AS_OF}).
          </p>
        ) : null}

        {calendar ? (
          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {[
              { label: "Critical Open", val: calendar.summary.critical_count, cls: "text-red-700" },
              { label: "High Priority Open", val: calendar.summary.high_count, cls: "text-amber-700" },
              { label: "Completed by User", val: calendar.summary.completed_count, cls: "text-[#0B5D45]" },
              { label: "Auto-Resolved", val: calendar.summary.resolved_count, cls: "text-[#4B5563]" },
            ].map((k) => (
              <div key={k.label} className="rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-3">
                <p className="text-[0.8125rem] text-[#6B7280]">{k.label}</p>
                <p className={`mt-1 font-mono text-xl font-semibold tabular-nums ${k.cls}`}>{k.val}</p>
              </div>
            ))}
          </div>
        ) : null}

        <div className="mt-4 flex flex-wrap gap-1.5">
          {(["ALL", "OPEN", "COMPLETED", "RESOLVED"] as const).map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setStatusFilter(tab)}
              className={`rounded-md border px-2.5 py-1 text-xs font-medium ${
                statusFilter === tab
                  ? "border-[#0B5D45] bg-[#ECFDF5] text-[#0B5D45]"
                  : "border-[#E6E4DD] bg-[#F8F7F4] text-[#4B5563]"
              }`}
            >
              {tab}
            </button>
          ))}
        </div>

        <div className="mt-4 space-y-3">
          {filtered.length === 0 ? (
            <p className="rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-6 text-center text-xs text-[#6B7280]">
              No compliance items in {statusFilter} status.
            </p>
          ) : (
            filtered.map((ev) => {
              const isCovered = ev.metadata_json?.covered_by_recorded_payments === true;
              const isSettled = ev.status === "RESOLVED" || ev.status === "COMPLETED" || isCovered;
              return (
              <article
                key={ev.id}
                className="flex flex-col justify-between gap-3 rounded-xl border border-[#E6E4DD] bg-white p-4 sm:flex-row sm:items-center"
              >
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`rounded border px-2 py-0.5 text-[0.75rem] font-semibold ${severityClasses(ev.severity)}`}>
                      {ev.severity}
                    </span>
                    <span className="rounded border border-[#D1CFC7] bg-[#F8F7F4] px-2 py-0.5 font-mono text-[0.75rem] font-semibold text-[#374151]">
                      {ev.status}
                    </span>
                    {isCovered ? (
                      <span className="rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[0.75rem] font-semibold text-emerald-800">
                        Covered / Paid
                      </span>
                    ) : null}
                    <span className="font-mono text-[0.8125rem] text-[#1D4ED8]">{ev.statutory_ref}</span>
                    <span className="font-mono text-[0.8125rem] text-[#6B7280]">
                      {isSettled
                        ? `Due: ${ev.due_date}`
                        : `Due: ${ev.due_date} (${ev.days_until_due >= 0 ? `in ${ev.days_until_due}d` : `${Math.abs(ev.days_until_due)}d overdue`})`}
                    </span>
                  </div>
                  <p className="text-sm font-medium text-[#111827]">{ev.title}</p>
                </div>

                <div className="flex shrink-0 flex-wrap gap-2">
                  {ev.status === "OPEN" ? (
                    <>
                      <button
                        type="button"
                        onClick={() => handleStatusChange(ev.id, "COMPLETED")}
                        className="rounded-md bg-[#0B5D45] px-2.5 py-1 text-xs font-semibold text-white hover:bg-[#094A37]"
                      >
                        Mark Complete
                      </button>
                      <button
                        type="button"
                        onClick={() => handleStatusChange(ev.id, "DISMISSED")}
                        className="rounded-md border border-[#D1CFC7] bg-white px-2.5 py-1 text-xs font-medium text-[#4B5563] hover:bg-[#F2F0EA]"
                      >
                        Dismiss
                      </button>
                    </>
                  ) : ev.status === "COMPLETED" || ev.status === "DISMISSED" ? (
                    <button
                      type="button"
                      onClick={() => handleStatusChange(ev.id, "OPEN")}
                      className="rounded-md border border-[#D1CFC7] bg-white px-2.5 py-1 text-xs font-medium text-[#111827] hover:bg-[#F2F0EA]"
                    >
                      Reopen
                    </button>
                  ) : null}
                </div>
              </article>
              );
            })
          )}
        </div>
      </section>
    </div>
  );
}
