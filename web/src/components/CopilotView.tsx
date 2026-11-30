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
    label: "Sec 154A PSEB Rate (0.25%)",
    question: "What tax rate applies to a PSEB-registered IT freelancer receiving Upwork remittances through Tax Year 2029?",
  },
  {
    label: "Sec 154B Creator Rules",
    question: "How are YouTube AdSense, TikTok, and social media creator revenues withheld for resident vs non-resident creators under Finance Act 2026?",
  },
  {
    label: "Late Filing & ATL Penalty",
    question: "What happens if an individual misses the September 30 income tax return filing deadline?",
  },
  {
    label: "Sec 63 Pension Tax Credit",
    question: "How does the Section 63 Voluntary Pension Scheme (VPS) tax credit work for individuals?",
  },
];

function renderInlineMarkdown(text: string): React.ReactNode[] {
  const tokens = text.split(/(\*\*(?:[^*]|\*(?!\*))+\*\*|\*(?:[^*]|\*\*[^*]+\*\*)+\*|`[^`]+`)/g);
  return tokens.map((tok, i) => {
    if (tok.startsWith("**") && tok.endsWith("**") && tok.length > 4) {
      return (
        <strong key={i} className="font-semibold text-[#111827]">
          {renderInlineMarkdown(tok.slice(2, -2))}
        </strong>
      );
    }
    if (tok.startsWith("*") && tok.endsWith("*") && tok.length > 2) {
      return (
        <em key={i} className="italic">
          {renderInlineMarkdown(tok.slice(1, -1))}
        </em>
      );
    }
    if (tok.startsWith("`") && tok.endsWith("`") && tok.length > 2) {
      return (
        <code key={i} className="rounded bg-[#E6E4DD]/70 px-1 py-0.5 font-mono text-[0.9em]">
          {tok.slice(1, -1)}
        </code>
      );
    }
    return tok;
  });
}

function FormattedCopilotContent({ content }: { content: string }) {
  const lines = content.split(/\r?\n/);
  const nodes: React.ReactNode[] = [];
  let listItems: string[] = [];

  const flushList = (keyBase: number) => {
    if (listItems.length === 0) return;
    nodes.push(
      <ul key={`ul-${keyBase}`} className="list-disc space-y-1 pl-5 leading-relaxed text-[#111827]">
        {listItems.map((item, j) => (
          <li key={j}>{renderInlineMarkdown(item)}</li>
        ))}
      </ul>,
    );
    listItems = [];
  };

  lines.forEach((rawLine, idx) => {
    const bulletMatch = rawLine.match(/^\s*[-*]\s+(.+)$/);
    if (bulletMatch) {
      listItems.push(bulletMatch[1]);
      return;
    }
    flushList(idx);
    if (!rawLine.trim()) return;
    nodes.push(
      <p key={`p-${idx}`} className="leading-relaxed text-[#111827]">
        {renderInlineMarkdown(rawLine)}
      </p>,
    );
  });
  flushList(lines.length);

  return <div className="space-y-1.5">{nodes}</div>;
}

interface Props {
  session: StoredSession;
  taxYear: TaxYear;
  onSessionUpdate: (s: StoredSession | null) => void;
}

export function CopilotView({ session, taxYear, onSessionUpdate }: Props) {
  const [sessions, setSessions] = useState<CopilotSessionOut[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<CopilotMessageOut[]>([]);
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
        setError(err instanceof Error ? err.message : "Failed to load conversations.");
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
      await loadSessions();
      await loadMessages(resp.session_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Assistant request failed.");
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
            <h2 className="text-sm font-semibold text-[#111827]">Conversations</h2>
            <p className="text-[0.8125rem] text-[#6B7280]">Saved tax discussions</p>
          </div>
          <button
            type="button"
            onClick={() => {
              setActiveSessionId(null);
              setMessages([]);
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
              Tax Assistant
            </h2>
            <p className="text-xs text-[#6B7280]">
              Ask questions about Pakistan income tax rules and FBR regulations.
            </p>
          </div>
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
                  <span>{msg.role === "USER" ? "You" : "Tax Assistant"}</span>
                  {msg.pii_redactions_count > 0 ? (
                    <span className="rounded bg-amber-100 px-1.5 py-0.5 text-amber-900">
                      Personal info protected
                    </span>
                  ) : null}
                </div>
                <FormattedCopilotContent content={msg.content} />
                {msg.citations && msg.citations.length > 0 ? (
                  <div className="mt-2.5 flex flex-wrap gap-1.5 border-t border-[#E6E4DD] pt-2">
                    {msg.citations.map((cit) => (
                      <button
                        key={cit.chunk_id}
                        type="button"
                        title={`${cit.citation_tag} — ${cit.title}`}
                        onClick={() => setActiveCitation(cit)}
                        className="max-w-full truncate rounded-md border border-blue-200 bg-[#EFF6FF] px-2 py-0.5 text-left font-mono text-[0.8125rem] font-medium text-[#1D4ED8] hover:bg-blue-100"
                      >
                        {cit.citation_tag} {cit.title.length > 28 ? `${cit.title.slice(0, 27)}…` : cit.title}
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
            {sending ? "Thinking..." : "Send"}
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
            ? `Source: ${activeCitation.source_doc} · Section: ${activeCitation.section_number}`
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
