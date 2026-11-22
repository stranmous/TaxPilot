"use client";

import { useCallback, useEffect, useState } from "react";
import { apiDownloadBlob, apiFetch, type StoredSession } from "@/lib/api";
import { formatPkr } from "@/lib/format";
import type {
  AuditLogEntryOut,
  AuditVerifyOut,
  ExportBundleOut,
  ManifestVerificationResult,
  TaxSummaryResponse,
  TaxYear,
} from "@/lib/types";

interface Props {
  session: StoredSession;
  taxYear: TaxYear;
  onSessionUpdate: (s: StoredSession | null) => void;
}

export function ExportsAndAuditView({ session, taxYear, onSessionUpdate }: Props) {
  const [taxSum, setTaxSum] = useState<TaxSummaryResponse | null>(null);
  const [bundles, setBundles] = useState<ExportBundleOut[]>([]);
  const [verifyMap, setVerifyMap] = useState<Record<string, ManifestVerificationResult>>({});
  const [auditLogs, setAuditLogs] = useState<AuditLogEntryOut[]>([]);
  const [auditVerify, setAuditVerify] = useState<AuditVerifyOut | null>(null);
  const [irisTab, setIrisTab] = useState<"income" | "wht">("income");
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(
    async (signal?: AbortSignal) => {
      const [tRes, bRes, aLogs, aVer] = await Promise.all([
        apiFetch<TaxSummaryResponse>(`/tax/summary?tax_year=${taxYear}`, {
          session,
          onSessionUpdate,
          signal,
        }),
        apiFetch<ExportBundleOut[]>(`/exports?tax_year=${taxYear}`, {
          session,
          onSessionUpdate,
          signal,
        }),
        apiFetch<AuditLogEntryOut[]>("/security/audit-log?limit=40", {
          session,
          onSessionUpdate,
          signal,
        }),
        apiFetch<AuditVerifyOut>("/security/audit-log/verify", {
          session,
          onSessionUpdate,
          signal,
        }),
      ]);
      setTaxSum(tRes);
      setBundles(bRes);
      setAuditLogs(aLogs);
      setAuditVerify(aVer);
    },
    [session, taxYear, onSessionUpdate],
  );

  useEffect(() => {
    const controller = new AbortController();
    let cancelled = false;
    setLoading(true);
    setError(null);
    loadAll(controller.signal)
      .catch((err) => {
        if (cancelled || (err instanceof DOMException && err.name === "AbortError")) return;
        setError(err instanceof Error ? err.message : "Failed to load exports & audit trail.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [loadAll]);

  const handleGenerate = async () => {
    setGenerating(true);
    setError(null);
    try {
      const created = await apiFetch<ExportBundleOut>("/exports/generate", {
        method: "POST",
        session,
        onSessionUpdate,
        body: { tax_year: taxYear, include_evidence_files: true },
      });
      const ver = await apiFetch<ManifestVerificationResult>(`/exports/${created.id}/verify`, {
        session,
        onSessionUpdate,
      });
      setVerifyMap((prev) => ({ ...prev, [created.id]: ver }));
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate IRIS ZIP package.");
    } finally {
      setGenerating(false);
    }
  };

  const handleVerifyBundle = async (bundleId: string) => {
    setError(null);
    try {
      const ver = await apiFetch<ManifestVerificationResult>(`/exports/${bundleId}/verify`, {
        session,
        onSessionUpdate,
      });
      setVerifyMap((prev) => ({ ...prev, [bundleId]: ver }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Bundle verification failed.");
    }
  };

  if (loading) {
    return <div className="h-72 animate-pulse rounded-xl border border-[#E6E4DD] bg-white" aria-busy="true" />;
  }

  const irisLines = taxSum
    ? irisTab === "income"
      ? taxSum.iris_mapping.income_and_computation_lines
      : taxSum.iris_mapping.ftr_and_wht_lines
    : [];

  return (
    <div className="min-w-0 space-y-6">
      {error ? (
        <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs font-medium text-red-800">
          {error}
        </div>
      ) : null}

      {/* One-Click IRIS Pack & SHA-256 Verification */}
      <section className="min-w-0 rounded-xl border border-[#E6E4DD] bg-white p-4 sm:p-5">
        <div className="flex flex-col gap-3 border-b border-[#E6E4DD] pb-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-base font-semibold text-[#111827]">
              IRIS-Mapped Return Pack &amp; SHA-256 Evidence Bundle (TY{taxYear})
            </h2>
            <p className="text-xs text-[#6B7280]">
              Generates ReportLab A4 IRIS Return PDF, Sec 116 Wealth PDF/CSV, Transactions CSV, decrypted Vault evidence &amp; SHA-256 manifest.
            </p>
          </div>
          <button
            type="button"
            disabled={generating}
            onClick={handleGenerate}
            className="shrink-0 rounded-lg bg-[#0B5D45] px-4 py-2 text-xs font-semibold text-white hover:bg-[#094A37] disabled:opacity-60"
          >
            {generating ? "Building PDFs & Hashing ZIP..." : "Generate Filing Pack ZIP"}
          </button>
        </div>

        <p className="mt-3 rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] px-3 py-2 text-[0.8125rem] text-[#4B5563]">
          {taxSum?.iris_mapping.alignment_note}
        </p>

        {/* Bundle History List */}
        <div className="mt-4 space-y-3">
          {bundles.length === 0 ? (
            <p className="rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-4 text-center text-xs text-[#6B7280]">
              No export bundles generated yet for TY{taxYear}. Click &ldquo;Generate Filing Pack ZIP&rdquo; above.
            </p>
          ) : (
            bundles.map((b) => {
              const ver = verifyMap[b.id];
              return (
                <div key={b.id} className="rounded-xl border border-[#E6E4DD] bg-[#F8F7F4] p-4">
                  <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
                    <div className="min-w-0">
                      <p className="font-mono text-xs font-semibold text-[#111827]">
                        TY{b.tax_year} IRIS Evidence Bundle · {b.iris_version_tag}
                      </p>
                      <p className="mt-0.5 truncate font-mono text-[0.8125rem] text-[#4B5563]">
                        Manifest SHA-256: {b.manifest_sha256}
                      </p>
                      <p className="mt-0.5 text-[0.8125rem] text-[#6B7280]">
                        Created: {new Date(b.created_at).toLocaleString()}
                      </p>
                    </div>
                    <div className="flex shrink-0 flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() => handleVerifyBundle(b.id)}
                        className="rounded-md border border-[#D1CFC7] bg-white px-3 py-1.5 text-xs font-medium text-[#111827] hover:bg-[#F2F0EA]"
                      >
                        Verify Manifest
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          apiDownloadBlob(
                            `/exports/${b.id}/download`,
                            `taxpilot_iris_pack_TY${b.tax_year}_${b.id.slice(0, 8)}.zip`,
                            session,
                            onSessionUpdate,
                          ).catch((e) => setError(e instanceof Error ? e.message : "Download failed."))
                        }
                        className="rounded-md bg-[#0B5D45] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#094A37]"
                      >
                        Download ZIP
                      </button>
                    </div>
                  </div>
                  {ver ? (
                    <div
                      className={`mt-3 rounded-lg border px-3 py-2 text-xs ${
                        ver.valid
                          ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                          : "border-red-200 bg-red-50 text-red-900"
                      }`}
                    >
                      <p className="font-semibold">
                        {ver.valid
                          ? `Manifest Verified Byte-for-Byte (${ver.verified_files.length} files intact)`
                          : `Integrity Failure: ${ver.reason ?? "Hash mismatch"}`}
                      </p>
                      <p className="mt-1 break-words font-mono text-[0.8125rem]">
                        Files: {ver.verified_files.join(", ")}
                      </p>
                    </div>
                  ) : null}
                </div>
              );
            })
          )}
        </div>
      </section>

      {/* Live IRIS Code Preview Table */}
      <section className="min-w-0 rounded-xl border border-[#E6E4DD] bg-white p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
          <h2 id="iris-preview-caption" className="text-base font-semibold text-[#111827]">
            FBR IRIS Line-Item Mapping Preview (TY{taxYear})
          </h2>
          <div className="flex w-full flex-wrap gap-1 rounded-md border border-[#D1CFC7] bg-[#F8F7F4] p-0.5 text-xs sm:w-auto sm:flex-nowrap">
            <button
              type="button"
              onClick={() => setIrisTab("income")}
              className={`flex-1 rounded px-2.5 py-1 text-center font-medium sm:flex-initial ${irisTab === "income" ? "bg-[#0B5D45] text-white" : "text-[#4B5563]"}`}
            >
              Income &amp; Tax (1000–9210)
            </button>
            <button
              type="button"
              onClick={() => setIrisTab("wht")}
              className={`flex-1 rounded px-2.5 py-1 text-center font-medium sm:flex-initial ${irisTab === "wht" ? "bg-[#0B5D45] text-white" : "text-[#4B5563]"}`}
            >
              FTR &amp; WHT (64060290–64152701)
            </button>
          </div>
        </div>

        <div tabIndex={0} role="region" aria-labelledby="iris-preview-caption" className="tp-table-wrapper">
          <table className="tp-table tp-stack-mobile">
            <caption className="visually-hidden">IRIS return code mapping table</caption>
            <thead>
              <tr>
                <th>IRIS Code</th>
                <th>Group</th>
                <th>Description</th>
                <th>Statute</th>
                <th className="text-right">Amount</th>
              </tr>
            </thead>
            <tbody>
              {irisLines.map((line) => (
                <tr key={line.iris_code}>
                  <th scope="row" className="tp-row-head font-mono text-xs text-[#0B5D45]">
                    {line.iris_code}
                  </th>
                  <td data-label="Group" className="text-xs text-[#4B5563]">{line.section_group}</td>
                  <td data-label="Description" className="text-xs text-[#111827]">{line.description}</td>
                  <td data-label="Statute" className="font-mono text-xs text-[#1D4ED8]">{line.statutory_ref}</td>
                  <td data-label="Amount" className="whitespace-nowrap text-right font-mono text-xs font-semibold tabular-nums">
                    {formatPkr(line.amount_pkr, 2)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Tamper-Evident Audit Hash Chain */}
      <section className="min-w-0 rounded-xl border border-[#E6E4DD] bg-white p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
          <div>
            <h2 id="audit-chain-caption" className="text-base font-semibold text-[#111827]">
              Tamper-Evident SHA-256 Hash-Chained Audit Log
            </h2>
            <p className="text-xs text-[#6B7280]">
              Every computation, upload, override, copilot call &amp; export is chained sequentially from GENESIS.
            </p>
          </div>
          {auditVerify ? (
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`rounded-md border px-2.5 py-1 font-mono text-xs font-semibold ${
                  auditVerify.valid
                    ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                    : "border-red-200 bg-red-50 text-red-800"
                }`}
              >
                {auditVerify.valid
                  ? `CHAIN VALID · ${auditVerify.total_entries} ENTRIES`
                  : `TAMPER DETECTED AT #${auditVerify.broken_at_seq}`}
              </span>
              <button
                type="button"
                onClick={() => loadAll()}
                className="rounded-md border border-[#D1CFC7] px-2.5 py-1 text-xs font-medium text-[#111827] hover:bg-[#F2F0EA]"
              >
                Re-Verify
              </button>
            </div>
          ) : null}
        </div>

        <div tabIndex={0} role="region" aria-labelledby="audit-chain-caption" className="tp-table-wrapper">
          <table className="tp-table tp-stack-mobile">
            <caption className="visually-hidden">Immutable audit log hash chain</caption>
            <thead>
              <tr>
                <th>Seq</th>
                <th>Action</th>
                <th>Resource</th>
                <th>Timestamp</th>
                <th>Entry SHA-256</th>
              </tr>
            </thead>
            <tbody>
              {auditLogs.map((log) => (
                <tr key={log.seq_no}>
                  <th scope="row" className="tp-row-head font-mono text-xs">#{log.seq_no}</th>
                  <td data-label="Action" className="font-mono text-xs font-semibold text-[#0B5D45]">
                    {log.action}
                  </td>
                  <td data-label="Resource" className="text-xs text-[#4B5563]">
                    {log.resource_type} {log.resource_id ? `(${log.resource_id.slice(0, 8)})` : ""}
                  </td>
                  <td data-label="Timestamp" className="font-mono text-[0.8125rem] text-[#6B7280]">
                    {new Date(log.timestamp).toLocaleString()}
                  </td>
                  <td data-label="Entry SHA-256" className="font-mono text-[0.8125rem] text-[#4B5563]">
                    {log.entry_hash.slice(0, 18)}…
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
