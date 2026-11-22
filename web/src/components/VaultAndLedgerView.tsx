"use client";

import { useCallback, useEffect, useState } from "react";
import { apiDownloadBlob, apiFetch, apiUpload, type StoredSession } from "@/lib/api";
import { TAX_CATEGORIES, formatPkr, getCategoryLabel } from "@/lib/format";
import type {
  DocumentOut,
  TaxCategory,
  TaxYear,
  TransactionOut,
  TransactionSummaryOut,
} from "@/lib/types";
import { ModalDialog } from "./ModalDialog";

interface VaultProps {
  session: StoredSession;
  taxYear: TaxYear;
  onSessionUpdate: (s: StoredSession | null) => void;
}

export function VaultAndLedgerView({ session, taxYear, onSessionUpdate }: VaultProps) {
  const [docs, setDocs] = useState<DocumentOut[]>([]);
  const [txs, setTxs] = useState<TransactionOut[]>([]);
  const [summary, setSummary] = useState<TransactionSummaryOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  // Upload state
  const [docType, setDocType] = useState("AUTO");
  const [bankHint, setBankHint] = useState("Unknown");
  const [uploading, setUploading] = useState(false);
  const [dragActive, setDragActive] = useState(false);

  // Filters
  const [searchQuery, setSearchQuery] = useState("");
  const [catFilter, setCatFilter] = useState<string>("ALL");
  const [needsReviewOnly, setNeedsReviewOnly] = useState(false);

  // Modals
  const [inspectDoc, setInspectDoc] = useState<DocumentOut | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<DocumentOut | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [addTxOpen, setAddTxOpen] = useState(false);
  const [newTx, setNewTx] = useState({
    tx_date: `${taxYear - 1}-11-18`,
    bank_or_wallet: "Meezan Bank",
    raw_narration: "",
    amount_pkr: "",
    direction: "CREDIT" as "CREDIT" | "DEBIT",
    wht_amount_pkr: "0",
  });
  const [addingTx, setAddingTx] = useState(false);

  const loadAll = useCallback(
    async (signal?: AbortSignal) => {
      const [docsRes, txRes, sumRes] = await Promise.all([
        apiFetch<DocumentOut[]>(`/documents?tax_year=${taxYear}`, {
          session,
          onSessionUpdate,
          signal,
        }),
        apiFetch<TransactionOut[]>(`/transactions?tax_year=${taxYear}&limit=300`, {
          session,
          onSessionUpdate,
          signal,
        }),
        apiFetch<TransactionSummaryOut>(`/transactions/summary?tax_year=${taxYear}`, {
          session,
          onSessionUpdate,
          signal,
        }),
      ]);
      setDocs(docsRes);
      setTxs(txRes);
      setSummary(sumRes);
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
        setError(err instanceof Error ? err.message : "Failed to load vault & transactions.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [loadAll]);

  const handleFileUpload = async (file: File | undefined) => {
    if (!file) return;
    setUploading(true);
    setError(null);
    setBanner(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("tax_year", String(taxYear));
      fd.append("doc_type", docType);
      fd.append("bank_or_wallet", bankHint);
      const uploaded = await apiUpload<DocumentOut>("/documents/upload", fd, session, onSessionUpdate);
      await loadAll();
      setBanner(
        `Processed ${uploaded.original_filename} (${uploaded.doc_type}) -> status ${uploaded.ocr_status}, ${uploaded.transactions_created} transaction(s) added.`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const handleCategoryOverride = async (txId: string, category: TaxCategory) => {
    setError(null);
    try {
      await apiFetch<TransactionOut>(`/transactions/${txId}`, {
        method: "PATCH",
        session,
        onSessionUpdate,
        body: { user_confirmed_category: category },
      });
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update transaction category.");
    }
  };

  const handlePrcLink = async (txId: string, prcDocId: string) => {
    if (!prcDocId) return;
    setError(null);
    try {
      await apiFetch<TransactionOut>(`/transactions/${txId}`, {
        method: "PATCH",
        session,
        onSessionUpdate,
        body: { linked_prc_doc_id: prcDocId },
      });
      await loadAll();
      setBanner("Linked FX transaction to encrypted bank e-PRC document.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to link PRC document.");
    }
  };

  const handleDeleteConfirm = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    setError(null);
    try {
      await apiFetch(`/documents/${deleteTarget.id}`, {
        method: "DELETE",
        session,
        onSessionUpdate,
      });
      setDeleteTarget(null);
      await loadAll();
      setBanner("Document deleted from encrypted vault.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete document.");
    } finally {
      setDeleting(false);
    }
  };

  const handleAddTransaction = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setAddingTx(true);
    setError(null);
    try {
      await apiFetch<TransactionOut>("/transactions", {
        method: "POST",
        session,
        onSessionUpdate,
        body: {
          tax_year: taxYear,
          tx_date: newTx.tx_date,
          bank_or_wallet: newTx.bank_or_wallet,
          raw_narration: newTx.raw_narration,
          amount_pkr: Number(newTx.amount_pkr),
          direction: newTx.direction,
          wht_amount_pkr: Number(newTx.wht_amount_pkr || "0"),
        },
      });
      setAddTxOpen(false);
      setNewTx({ ...newTx, raw_narration: "", amount_pkr: "" });
      await loadAll();
      setBanner("Added transaction & classified via trained Pakistani ML model.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create transaction.");
    } finally {
      setAddingTx(false);
    }
  };

  const prcDocs = docs.filter((d) => d.doc_type === "PRC");
  const filteredTxs = txs.filter((tx) => {
    if (needsReviewOnly && !tx.needs_review) return false;
    if (catFilter !== "ALL" && tx.effective_category !== catFilter) return false;
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      if (
        !tx.raw_narration.toLowerCase().includes(q) &&
        !tx.bank_or_wallet.toLowerCase().includes(q)
      ) {
        return false;
      }
    }
    return true;
  });

  if (loading) {
    return (
      <div className="space-y-4" aria-busy="true">
        <div className="h-36 animate-pulse rounded-xl border border-[#E6E4DD] bg-white" />
        <div className="h-72 animate-pulse rounded-xl border border-[#E6E4DD] bg-white" />
      </div>
    );
  }

  return (
    <div className="min-w-0 space-y-6">
      {error ? (
        <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs font-medium text-red-800">
          {error}
        </div>
      ) : null}
      {banner ? (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-900">
          {banner}
        </div>
      ) : null}

      {/* Upload Dropzone & Document Vault */}
      <section className="min-w-0 rounded-xl border border-[#E6E4DD] bg-white p-4 sm:p-5">
        <div className="flex flex-col gap-3 border-b border-[#E6E4DD] pb-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-base font-semibold text-[#111827]">
              Encrypted Evidence Vault &amp; Local CPU Document AI (TY{taxYear})
            </h2>
            <p className="text-xs text-[#6B7280]">
              AES-256-GCM encrypted at rest · PyMuPDF + RapidOCR extraction · SHA-256 duplicate &amp; arithmetic verification
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <label htmlFor="doc-type-select" className="visually-hidden">Document Type</label>
            <select
              id="doc-type-select"
              value={docType}
              onChange={(e) => setDocType(e.target.value)}
              className="rounded-lg border border-[#D1CFC7] bg-[#F8F7F4] px-2.5 py-1.5 text-xs font-medium text-[#111827]"
            >
              <option value="AUTO">Auto-Detect Doc Type</option>
              <option value="BANK_CSV">Bank Statement (CSV)</option>
              <option value="PRC">Bank e-PRC Certificate</option>
              <option value="SALARY_SLIP">Salary Slip §149</option>
              <option value="UTILITY_BILL">Utility Bill §235</option>
              <option value="TELECOM_BILL">Telecom Bill §236</option>
              <option value="DONATION_RECEIPT">Donation / VPS §61/§63</option>
            </select>
            <input
              type="text"
              aria-label="Bank or Wallet hint"
              value={bankHint}
              onChange={(e) => setBankHint(e.target.value)}
              placeholder="Bank hint (optional)"
              className="w-full rounded-lg border border-[#D1CFC7] bg-white px-2.5 py-1.5 text-xs text-[#111827] sm:w-36"
            />
          </div>
        </div>

        {/* Drag-and-drop Upload Area */}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragActive(false);
            handleFileUpload(e.dataTransfer.files[0]);
          }}
          className={`mt-4 flex flex-col items-center justify-center rounded-xl border-2 border-dashed px-4 py-6 text-center transition ${
            dragActive
              ? "border-[#0B5D45] bg-[#ECFDF5]"
              : "border-[#D1CFC7] bg-[#F8F7F4]"
          }`}
        >
          <p className="text-sm font-medium text-[#111827]">
            Drop Pakistani bank CSV, e-PRC image/PDF, salary slip, or WHT utility bill here
          </p>
          <p className="mt-1 text-xs text-[#6B7280]">
            Max 15 MB · Local CPU OCR only — raw financial files never leave TaxPilot for external AI APIs
          </p>
          <label className="mt-3 cursor-pointer rounded-lg bg-[#0B5D45] px-4 py-2 text-xs font-semibold text-white hover:bg-[#094A37]">
            {uploading ? "Encrypting & Running OCR..." : "Select Document to Upload"}
            <input
              type="file"
              disabled={uploading}
              accept=".csv,.pdf,.png,.jpg,.jpeg,.webp"
              onChange={(e) => {
                handleFileUpload(e.target.files?.[0]);
                e.currentTarget.value = "";
              }}
              className="visually-hidden"
            />
          </label>
        </div>

        {/* Uploaded Documents Grid */}
        {docs.length === 0 ? (
          <p className="mt-4 rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-4 text-xs text-[#6B7280]">
            No vault documents uploaded for TY{taxYear} yet. Upload a CSV statement, PRC, salary slip, or WHT bill above.
          </p>
        ) : (
          <div className="mt-4 grid min-w-0 gap-3 md:grid-cols-2">
            {docs.map((doc) => {
              const confPct = doc.overall_confidence !== null ? Math.round(doc.overall_confidence * 100) : null;
              const warnings = doc.extracted_json?.statutory_warnings ?? [];
              return (
                <article
                  key={doc.id}
                  className="flex min-w-0 flex-col justify-between rounded-xl border border-[#E6E4DD] bg-white p-4"
                >
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-semibold text-[#111827]" title={doc.original_filename}>
                          {doc.original_filename}
                        </p>
                        <p className="mt-0.5 font-mono text-[0.8125rem] text-[#6B7280]">
                          {doc.doc_type} · SHA-256 {doc.sha256_hash.slice(0, 12)}…
                        </p>
                      </div>
                      <span
                        className={`shrink-0 rounded border px-2 py-0.5 text-[0.75rem] font-semibold ${
                          doc.ocr_status === "VERIFIED"
                            ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                            : doc.ocr_status === "DUPLICATE"
                              ? "border-amber-200 bg-amber-50 text-amber-800"
                              : "border-red-200 bg-red-50 text-red-800"
                        }`}
                      >
                        {doc.ocr_status}
                      </span>
                    </div>

                    {confPct !== null ? (
                      <div className="mt-3">
                        <div className="flex justify-between text-[0.8125rem] text-[#4B5563]">
                          <span>Extraction Confidence</span>
                          <span className="font-mono font-semibold tabular-nums">{confPct}%</span>
                        </div>
                        <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-[#E6E4DD]">
                          <div
                            className={`h-full rounded-full ${
                              confPct >= 80 ? "bg-[#0B5D45]" : confPct >= 65 ? "bg-amber-600" : "bg-red-600"
                            }`}
                            style={{ width: `${Math.min(100, Math.max(0, confPct))}%` }}
                          />
                        </div>
                      </div>
                    ) : null}

                    {!doc.arithmetic_valid && doc.arithmetic_issues.length > 0 ? (
                      <div className="mt-2.5 rounded-md border border-red-200 bg-red-50 px-2.5 py-1.5 text-[0.8125rem] text-red-800">
                        Arithmetic Check Failed: {doc.arithmetic_issues[0]}
                      </div>
                    ) : null}

                    {warnings.length > 0 ? (
                      <div className="mt-2 rounded-md border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[0.8125rem] font-medium text-amber-900">
                        {warnings[0]}
                      </div>
                    ) : null}
                  </div>

                  <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-[#E6E4DD] pt-3">
                    <button
                      type="button"
                      onClick={() => setInspectDoc(doc)}
                      className="rounded-md border border-[#D1CFC7] bg-white px-2.5 py-1 text-xs font-medium text-[#111827] hover:bg-[#F2F0EA]"
                    >
                      Inspect Fields
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        apiDownloadBlob(
                          `/documents/${doc.id}/download`,
                          doc.original_filename,
                          session,
                          onSessionUpdate,
                        ).catch((e) => setError(e instanceof Error ? e.message : "Download failed."))
                      }
                      className="rounded-md border border-[#D1CFC7] bg-white px-2.5 py-1 text-xs font-medium text-[#0B5D45] hover:bg-[#ECFDF5]"
                    >
                      Decrypt &amp; Download
                    </button>
                    <button
                      type="button"
                      onClick={() => setDeleteTarget(doc)}
                      className="ml-auto rounded-md border border-transparent px-2 py-1 text-xs font-medium text-red-700 hover:bg-red-50"
                    >
                      Delete
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>

      {/* Transaction Ledger & 1-Tap Category Override */}
      <section className="min-w-0 rounded-xl border border-[#E6E4DD] bg-white p-4 sm:p-5">
        <div className="flex flex-col gap-3 border-b border-[#E6E4DD] pb-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 id="tx-ledger-caption" className="text-base font-semibold text-[#111827]">
              Transaction Ledger &amp; ML Category Review (TY{taxYear})
            </h2>
            <p className="text-xs text-[#6B7280]">
              Classifications powered by locally running Pakistani TF-IDF + Tabular LogReg model (OOD Macro-F1 0.9406)
            </p>
          </div>
          <button
            type="button"
            onClick={() => setAddTxOpen(true)}
            className="rounded-lg bg-[#0B5D45] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#094A37]"
          >
            + Add Manual Transaction
          </button>
        </div>

        {summary ? (
          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
            {[
              { label: "Total Credits", value: formatPkr(summary.total_credits_pkr), tone: "text-[#0B5D45]" },
              { label: "Total Debits", value: formatPkr(summary.total_debits_pkr), tone: "text-[#111827]" },
              { label: "WHT Recorded", value: formatPkr(summary.total_wht_recorded_pkr), tone: "text-[#111827]" },
              {
                label: "Bank Living Floor",
                value: formatPkr(summary.bank_inferred_personal_expense_floor_pkr),
                tone: "text-[#111827]",
              },
              {
                label: "Unmatched FX PRCs",
                value: String(summary.unmatched_fx_export_count),
                tone: summary.unmatched_fx_export_count > 0 ? "text-amber-700" : "text-[#0B5D45]",
              },
              {
                label: "SBP 9471 Flags",
                value: String(summary.sbp_9471_warning_count),
                tone: summary.sbp_9471_warning_count > 0 ? "text-red-700" : "text-[#0B5D45]",
              },
            ].map((k) => (
              <div key={k.label} className="rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-2.5">
                <p className="text-[0.8125rem] text-[#6B7280]">{k.label}</p>
                <p className={`mt-0.5 font-mono text-sm font-semibold tabular-nums ${k.tone}`}>{k.value}</p>
              </div>
            ))}
          </div>
        ) : null}

        {/* Filter Bar */}
        <div className="mt-4 flex flex-wrap items-center gap-2.5">
          <input
            type="search"
            aria-label="Search transaction narration"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search bank narration..."
            className="w-full rounded-lg border border-[#D1CFC7] bg-white px-3 py-1.5 text-xs text-[#111827] sm:w-60"
          />
          <select
            aria-label="Filter by category"
            value={catFilter}
            onChange={(e) => setCatFilter(e.target.value)}
            className="rounded-lg border border-[#D1CFC7] bg-white px-2.5 py-1.5 text-xs text-[#111827]"
          >
            <option value="ALL">All Categories ({txs.length})</option>
            {TAX_CATEGORIES.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </select>
          <label className="inline-flex items-center gap-1.5 text-xs font-medium text-[#374151]">
            <input
              type="checkbox"
              checked={needsReviewOnly}
              onChange={(e) => setNeedsReviewOnly(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-[#D1CFC7]"
            />
            Needs Review Only
          </label>
        </div>

        <div tabIndex={0} role="region" aria-labelledby="tx-ledger-caption" className="tp-table-wrapper mt-4">
          <table className="tp-table tp-stack-mobile">
            <caption className="visually-hidden">TaxPilot classified Pakistani bank and wallet transactions</caption>
            <thead>
              <tr>
                <th>Date / Bank</th>
                <th>Narration</th>
                <th className="text-right">Amount</th>
                <th>ML Confidence</th>
                <th>Tax Category (1-Tap Override)</th>
                <th>PRC Evidence</th>
              </tr>
            </thead>
            <tbody>
              {filteredTxs.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-xs text-[#6B7280]">
                    No transactions match your current filter.
                  </td>
                </tr>
              ) : (
                filteredTxs.map((tx) => {
                  const confPct =
                    tx.prediction_confidence !== null ? Math.round(tx.prediction_confidence * 100) : null;
                  return (
                    <tr key={tx.id}>
                      <th scope="row" className="tp-row-head whitespace-nowrap">
                        <span className="block font-mono text-xs">{tx.tx_date}</span>
                        <span className="block text-[0.8125rem] font-normal text-[#6B7280]">{tx.bank_or_wallet}</span>
                      </th>
                      <td data-label="Narration" className="max-w-xs text-xs text-[#111827]">
                        <span className="line-clamp-2" title={tx.raw_narration}>
                          {tx.raw_narration}
                        </span>
                        {tx.sbp_purpose_code ? (
                          <span
                            className={`mt-1 inline-block rounded px-1.5 py-0.5 font-mono text-[0.75rem] font-semibold ${
                              tx.sbp_purpose_code === "9471"
                                ? "bg-red-100 text-red-800"
                                : "bg-[#EFF6FF] text-[#1D4ED8]"
                            }`}
                          >
                            SBP-{tx.sbp_purpose_code}
                          </span>
                        ) : null}
                      </td>
                      <td
                        data-label="Amount"
                        className={`whitespace-nowrap text-right font-mono text-xs font-semibold tabular-nums ${
                          tx.direction === "CREDIT" ? "text-[#0B5D45]" : "text-[#111827]"
                        }`}
                      >
                        {tx.direction === "CREDIT" ? "+" : "-"}
                        {formatPkr(tx.amount_pkr)}
                      </td>
                      <td data-label="ML Confidence" className="whitespace-nowrap">
                        <span
                          className={`rounded border px-1.5 py-0.5 font-mono text-[0.75rem] font-semibold ${
                            tx.user_confirmed_category
                              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                              : tx.needs_review
                                ? "border-amber-200 bg-amber-50 text-amber-800"
                                : "border-[#D1CFC7] bg-[#F8F7F4] text-[#374151]"
                          }`}
                        >
                          {tx.user_confirmed_category
                            ? "CONFIRMED"
                            : confPct !== null
                              ? `${confPct}% ML`
                              : "MANUAL"}
                        </span>
                      </td>
                      <td data-label="Category">
                        <select
                          aria-label={`Override category for ${tx.raw_narration}`}
                          value={tx.effective_category ?? ""}
                          onChange={(e) => handleCategoryOverride(tx.id, e.target.value as TaxCategory)}
                          className="max-w-full rounded-md border border-[#D1CFC7] bg-white px-2 py-1 text-xs font-medium text-[#111827]"
                        >
                          {TAX_CATEGORIES.map((c) => (
                            <option key={c.value} value={c.value}>
                              {c.label} ({c.section})
                            </option>
                          ))}
                        </select>
                        {tx.user_confirmed_category &&
                        tx.predicted_category &&
                        tx.user_confirmed_category !== tx.predicted_category ? (
                          <span className="mt-0.5 block text-[0.75rem] text-[#6B7280]">
                            ML suggested: {getCategoryLabel(tx.predicted_category)}
                          </span>
                        ) : null}
                      </td>
                      <td data-label="PRC Evidence" className="whitespace-nowrap">
                        {tx.effective_category === "IT_EXPORT_FX_154A" ? (
                          tx.linked_prc_doc_id ? (
                            <span className="rounded bg-emerald-50 px-2 py-0.5 text-[0.8125rem] font-medium text-emerald-800">
                              e-PRC Linked
                            </span>
                          ) : prcDocs.length > 0 ? (
                            <select
                              aria-label="Link PRC document"
                              defaultValue=""
                              onChange={(e) => handlePrcLink(tx.id, e.target.value)}
                              className="max-w-full rounded border border-amber-300 bg-amber-50 px-2 py-1 text-[0.8125rem] text-amber-900"
                            >
                              <option value="" disabled>
                                Link e-PRC…
                              </option>
                              {prcDocs.map((p) => (
                                <option key={p.id} value={p.id}>
                                  {p.original_filename}
                                </option>
                              ))}
                            </select>
                          ) : (
                            <span className="rounded bg-amber-50 px-2 py-0.5 text-[0.8125rem] font-medium text-amber-800">
                              Missing e-PRC
                            </span>
                          )
                        ) : (
                          <span className="text-[0.8125rem] text-[#6B7280]">{tx.tax_section}</span>
                        )}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Inspect OCR Fields Dialog */}
      <ModalDialog
        open={inspectDoc !== null}
        onClose={() => setInspectDoc(null)}
        title={inspectDoc ? inspectDoc.original_filename : "Document Extraction"}
        subtitle={
          inspectDoc
            ? `${inspectDoc.doc_type} · Method: ${inspectDoc.extracted_json?.ocr_method ?? "N/A"}`
            : undefined
        }
      >
        {inspectDoc ? (
          <div className="space-y-4">
            <div className="grid gap-2 sm:grid-cols-2">
              {Object.entries(inspectDoc.extracted_json?.fields ?? {}).map(([k, f]) => (
                <div key={k} className="rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-2.5">
                  <div className="flex items-center justify-between text-[0.8125rem] text-[#6B7280]">
                    <span className="uppercase">{k.replace(/_/g, " ")}</span>
                    <span className="font-mono">{Math.round((f.confidence ?? 0) * 100)}%</span>
                  </div>
                  <p className="mt-1 font-mono text-xs font-semibold text-[#111827]">{f.value ?? "—"}</p>
                </div>
              ))}
            </div>
            {inspectDoc.extracted_json?.detected_bank ? (
              <div className="rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-3 text-xs">
                Bank: <strong>{inspectDoc.extracted_json.detected_bank}</strong> · Parsed Rows:{" "}
                <strong className="font-mono">{inspectDoc.extracted_json.parsed_row_count ?? 0}</strong>
              </div>
            ) : null}
          </div>
        ) : null}
      </ModalDialog>

      {/* Delete Confirmation Dialog */}
      <ModalDialog
        open={deleteTarget !== null}
        onClose={() => setDeleteTarget(null)}
        title="Delete Encrypted Document?"
        subtitle="Removes the encrypted file from Vault disk and detaches source links."
        footer={
          <>
            <button
              type="button"
              autoFocus
              onClick={() => setDeleteTarget(null)}
              className="rounded-lg border border-[#D1CFC7] bg-white px-3 py-1.5 text-xs font-medium text-[#111827]"
            >
              Keep Document
            </button>
            <button
              type="button"
              disabled={deleting}
              onClick={handleDeleteConfirm}
              className="rounded-lg bg-red-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-red-800 disabled:opacity-60"
            >
              {deleting ? "Deleting..." : "Delete Document"}
            </button>
          </>
        }
      >
        <p className="text-sm text-[#374151]">
          Are you sure you want to permanently remove{" "}
          <strong className="font-semibold text-[#111827]">{deleteTarget?.original_filename}</strong>?
        </p>
      </ModalDialog>

      {/* Add Manual Transaction Modal */}
      <ModalDialog
        open={addTxOpen}
        onClose={() => setAddTxOpen(false)}
        title={`Add Transaction (TY${taxYear})`}
        subtitle="Automatically classified using TaxPilot's local Pakistani ML model."
      >
        <form onSubmit={handleAddTransaction} className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="tx-date" className="block text-xs font-semibold text-[#111827]">
                Date
              </label>
              <input
                id="tx-date"
                type="date"
                required
                value={newTx.tx_date}
                onChange={(e) => setNewTx({ ...newTx, tx_date: e.target.value })}
                className="tp-input mt-1 font-mono"
              />
            </div>
            <div>
              <label htmlFor="tx-bank" className="block text-xs font-semibold text-[#111827]">
                Bank or Wallet
              </label>
              <input
                id="tx-bank"
                type="text"
                required
                value={newTx.bank_or_wallet}
                onChange={(e) => setNewTx({ ...newTx, bank_or_wallet: e.target.value })}
                className="tp-input mt-1"
              />
            </div>
            <div>
              <label htmlFor="tx-dir" className="block text-xs font-semibold text-[#111827]">
                Direction
              </label>
              <select
                id="tx-dir"
                value={newTx.direction}
                onChange={(e) => setNewTx({ ...newTx, direction: e.target.value as "CREDIT" | "DEBIT" })}
                className="tp-input mt-1"
              >
                <option value="CREDIT">CREDIT (Inflow)</option>
                <option value="DEBIT">DEBIT (Outflow)</option>
              </select>
            </div>
            <div>
              <label htmlFor="tx-amt" className="block text-xs font-semibold text-[#111827]">
                Amount (PKR)
              </label>
              <input
                id="tx-amt"
                type="number"
                required
                min={1}
                step="0.01"
                value={newTx.amount_pkr}
                onChange={(e) => setNewTx({ ...newTx, amount_pkr: e.target.value })}
                className="tp-input mt-1 font-mono"
              />
            </div>
          </div>
          <div>
            <label htmlFor="tx-narr" className="block text-xs font-semibold text-[#111827]">
              Bank Narration
            </label>
            <input
              id="tx-narr"
              type="text"
              required
              placeholder="e.g. INWARD FX REMITTANCE PAYONEER SBP-9186"
              value={newTx.raw_narration}
              onChange={(e) => setNewTx({ ...newTx, raw_narration: e.target.value })}
              className="tp-input mt-1"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setAddTxOpen(false)}
              className="rounded-lg border border-[#D1CFC7] px-3 py-1.5 text-xs font-medium text-[#111827]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={addingTx}
              className="rounded-lg bg-[#0B5D45] px-4 py-1.5 text-xs font-semibold text-white hover:bg-[#094A37] disabled:opacity-60"
            >
              {addingTx ? "Classifying..." : "Classify & Save"}
            </button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
