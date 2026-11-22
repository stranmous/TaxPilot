"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch, type StoredSession } from "@/lib/api";
import type {
  CitationOut,
  CopilotAskResponse,
  CopilotMessageOut,
  CopilotSessionOut,
  TaxYear,
} from "@/lib/types";
import { ModalDialog } from "./ModalDialog";

const STARTER_PROMPTS = [
  {
    label: "Sec 154A PSEB Rate (TY2029)",
    question: "What tax rate applies to a PSEB-registered IT freelancer receiving Upwork remittances through Tax Year 2029?",
  },
  {
    label: "Sec 154B Creator Rules",
    question: "How are YouTube AdSense, TikTok, and social media creator revenues withheld for resident vs non-resident creators under Finance Act 2026?",
  },
  {
    label: "PII Redaction Gate Demo",
    question: "My CNIC is 35202-9876543-1 and IBAN is PK36MEZN0002010104567890. What happens if I miss the September 30 filing deadline?",
  },
  {
    label: "Out-of-Scope Refusal Demo",
    question: "Calculate 18% GST and SRB provincial sales tax input adjustment for a Private Limited company.",
  },
];

interface Props {
  session: StoredSession;
  taxYear: TaxYear;
  onSessionUpdate: (s: StoredSession | null) => void;
}

export function CopilotView({ session, taxYear, onSessionUpdate }: Props) {
  const [sessions, setSessions] = useState<CopilotSessionOut[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<CopilotMessageOut[]>([]);
  const [lastAskMeta, setLastAskMeta] = useState<CopilotAskResponse | null>(null);
  const [question, setQuestion] = useState("");
  const [sending, setSending] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeCitation, setActiveCitation] = useState<CitationOut | null>(null);

  const loadSessions = useCallback(
    async (signal?: AbortSignal) => {
      const list = await apiFetch<CopilotSessionOut[]>("/copilot/sessions", {
        session,
        onSessionUpdate,
        signal,
      });
      setSessions(list);
      return list;
    },
    [session, onSessionUpdate],
  );

  const loadMessages = useCallback(
    async (sid: string, signal?: AbortSignal) => {
      const msgs = await apiFetch<CopilotMessageOut[]>(`/copilot/sessions/${sid}/messages`, {
        session,
        onSessionUpdate,
        signal,
      });
      setMessages(msgs);
    },
    [session, onSessionUpdate],
  );

  useEffect(() => {
    const controller = new AbortController();
    let cancelled = false;
    setLoading(true);
    setError(null);
    loadSessions(controller.signal)
      .then(async (list) => {
        if (cancelled) return;
        const firstForYear = list.find((s) => s.tax_year === taxYear) ?? list[0] ?? null;
        if (firstForYear) {
          setActiveSessionId(firstForYear.id);
          await loadMessages(firstForYear.id, controller.signal);
        } else {
          setActiveSessionId(null);
          setMessages([]);
        }
      })
      .catch((err) => {
        if (cancelled || (err instanceof DOMException && err.name === "AbortError")) return;
        setError(err instanceof Error ? err.message : "Failed to load copilot sessions.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [loadSessions, loadMessages, taxYear]);

  const handleSelectSession = async (sid: string) => {
    setActiveSessionId(sid);
    setLastAskMeta(null);
    setError(null);
    try {
      await loadMessages(sid);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load messages.");
    }
  };

  const handleAsk = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const trimmed = question.trim();
    if (!trimmed) return;
    setSending(true);
    setError(null);
    try {
      const resp = await apiFetch<CopilotAskResponse>("/copilot/ask", {
        method: "POST",
        session,
        onSessionUpdate,
        body: {
          question: trimmed,
          tax_year: taxYear,
          session_id: activeSessionId,
          top_k: 5,
        },
      });
      setQuestion("");
      setActiveSessionId(resp.session_id);
      setLastAskMeta(resp);
      await loadSessions();
      await loadMessages(resp.session_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Copilot request failed.");
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="grid min-w-0 gap-6 lg:grid-cols-12">
      {/* Sessions Sidebar */}
      <aside className="min-w-0 rounded-xl border border-[#E6E4DD] bg-white p-4 lg:col-span-4">
        <div className="flex items-center justify-between border-b border-[#E6E4DD] pb-3">
          <div>
            <h2 className="text-sm font-semibold text-[#111827]">Grounded Sessions</h2>
            <p className="text-[0.8125rem] text-[#6B7280]">Titles scrubbed of PII before storage</p>
          </div>
          <button
            type="button"
            onClick={() => {
              setActiveSessionId(null);
              setMessages([]);
              setLastAskMeta(null);
            }}
            className="rounded-md bg-[#0B5D45] px-2.5 py-1 text-xs font-semibold text-white hover:bg-[#094A37]"
          >
            + New
          </button>
        </div>

        <div className="mt-3 space-y-1.5">
          {loading ? (
            <div className="h-24 animate-pulse rounded-lg bg-[#F8F7F4]" />
          ) : sessions.length === 0 ? (
            <p className="py-4 text-center text-xs text-[#6B7280]">No conversations yet. Ask a tax-law question.</p>
          ) : (
            sessions.map((s) => (
              <button
                key={s.id}
                type="button"
                onClick={() => handleSelectSession(s.id)}
                className={`w-full rounded-lg border px-3 py-2 text-left transition ${
                  activeSessionId === s.id
                    ? "border-[#0B5D45] bg-[#ECFDF5]/60"
                    : "border-[#E6E4DD] bg-[#F8F7F4] hover:border-[#0B5D45]"
                }`}
              >
                <p className="truncate text-xs font-medium text-[#111827]">{s.title}</p>
                <p className="mt-0.5 font-mono text-[0.75rem] text-[#6B7280]">
                  TY{s.tax_year} · {new Date(s.created_at).toLocaleDateString()}
                </p>
              </button>
            ))
          )}
        </div>
      </aside>

      {/* Main Copilot Workspace */}
      <section className="flex min-w-0 flex-col rounded-xl border border-[#E6E4DD] bg-white p-4 sm:p-5 lg:col-span-8">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E6E4DD] pb-3">
          <div>
            <h2 className="text-base font-semibold text-[#111827]">
              Grounded Legal Tax Copilot (ITO 2001 &amp; Finance Act 2026)
            </h2>
            <p className="text-xs text-[#6B7280]">
              Hybrid BM25 + fastembed RRF retrieval · Mandatory fail-closed PII redaction · Zero LLM Tax Math
            </p>
          </div>
          <span className="rounded border border-[#D1CFC7] bg-[#F8F7F4] px-2 py-0.5 font-mono text-[0.8125rem] text-[#374151]">
            189 chunks / 51 sections
          </span>
        </div>

        {/* Starter Prompts */}
        <div className="mt-3 flex flex-wrap gap-1.5">
          {STARTER_PROMPTS.map((sp) => (
            <button
              key={sp.label}
              type="button"
              onClick={() => setQuestion(sp.question)}
              className="rounded-full border border-[#D1CFC7] bg-[#F8F7F4] px-3 py-1 text-[0.8125rem] font-medium text-[#374151] hover:border-[#0B5D45] hover:text-[#0B5D45]"
            >
              {sp.label}
            </button>
          ))}
        </div>

        {error ? (
          <div role="alert" className="mt-3 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
            {error}
          </div>
        ) : null}

        {lastAskMeta ? (
          <div className="mt-3 flex flex-wrap items-center gap-2 rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] px-3 py-2 text-[0.8125rem]">
            <span className="font-semibold text-[#0B5D45]">
              PII Redaction Gate: {lastAskMeta.pii_redactions_count} item(s) scrubbed
            </span>
            {lastAskMeta.pii_redacted_types.length > 0 ? (
              <span className="font-mono text-[#4B5563]">
                [{lastAskMeta.pii_redacted_types.join(", ")}]
              </span>
            ) : null}
            <span className="font-mono text-[#6B7280] sm:ml-auto">
              {lastAskMeta.generation_mode} · {lastAskMeta.model_name}
            </span>
          </div>
        ) : null}

        {/* Messages Thread */}
        <div className="mt-4 min-h-[280px] flex-1 space-y-3 overflow-y-auto rounded-xl border border-[#E6E4DD] bg-[#F8F7F4] p-3 sm:p-4">
          {messages.length === 0 ? (
            <p className="py-12 text-center text-xs text-[#6B7280]">
              Select a starter prompt above or ask any question about Income Tax Ordinance 2001 / Finance Act 2026.
            </p>
          ) : (
            messages.map((msg) => (
              <div
                key={msg.id}
                className={`min-w-0 break-words rounded-xl border p-3.5 text-xs ${
                  msg.role === "USER"
                    ? "ml-2 border-[#D1CFC7] bg-white sm:ml-8"
                    : "mr-2 border-[#E6E4DD] bg-[#ECFDF5]/40 sm:mr-8"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2 pb-1 text-[0.75rem] font-semibold uppercase tracking-wide text-[#6B7280]">
                  <span>{msg.role === "USER" ? "Taxpayer (Redacted)" : "TaxPilot Copilot"}</span>
                  {msg.pii_redactions_count > 0 ? (
                    <span className="rounded bg-amber-100 px-1.5 py-0.5 font-mono text-amber-900">
                      {msg.pii_redactions_count} PII scrubbed
                    </span>
                  ) : null}
                </div>
                <p className="whitespace-pre-wrap leading-relaxed text-[#111827]">{msg.content}</p>
                {msg.citations && msg.citations.length > 0 ? (
                  <div className="mt-2.5 flex flex-wrap gap-1.5 border-t border-[#E6E4DD] pt-2">
                    {msg.citations.map((cit) => (
                      <button
                        key={cit.chunk_id}
                        type="button"
                        onClick={() => setActiveCitation(cit)}
                        className="max-w-full truncate rounded-md border border-blue-200 bg-[#EFF6FF] px-2 py-0.5 text-left font-mono text-[0.8125rem] font-medium text-[#1D4ED8] hover:bg-blue-100"
                      >
                        {cit.citation_tag} {cit.title.slice(0, 28)}
                      </button>
                    ))}
                  </div>
                ) : null}
              </div>
            ))
          )}
        </div>

        {/* Ask Form */}
        <form onSubmit={handleAsk} className="mt-4 flex flex-col gap-2 sm:flex-row">
          <label htmlFor="copilot-q" className="visually-hidden">
            Ask a Pakistan tax law question
          </label>
          <input
            id="copilot-q"
            type="text"
            required
            maxLength={2000}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask about Sec 154A, Sec 154B, TY2027 salary slabs, Sec 116 wealth, or Sec 182A..."
            className="tp-input flex-1"
          />
          <button
            type="submit"
            disabled={sending || !question.trim()}
            className="shrink-0 rounded-lg bg-[#0B5D45] px-5 py-2 text-xs font-semibold text-white hover:bg-[#094A37] disabled:opacity-60"
          >
            {sending ? "Scrubbing PII & Retrieving..." : "Ask Copilot"}
          </button>
        </form>
      </section>

      {/* Verbatim Statutory Excerpt Modal */}
      <ModalDialog
        open={activeCitation !== null}
        onClose={() => setActiveCitation(null)}
        title={activeCitation ? `${activeCitation.citation_tag} — ${activeCitation.title}` : "Citation"}
        subtitle={
          activeCitation
            ? `Source: ${activeCitation.source_doc} · Section: ${activeCitation.section_number} · RRF Score: ${activeCitation.score}`
            : undefined
        }
      >
        {activeCitation ? (
          <div className="space-y-2 text-xs leading-relaxed text-[#111827]">
            <p className="rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-3.5 font-mono whitespace-pre-wrap">
              {activeCitation.excerpt}
            </p>
          </div>
        ) : null}
      </ModalDialog>
    </div>
  );
}
