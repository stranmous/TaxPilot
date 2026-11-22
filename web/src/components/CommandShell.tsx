"use client";

import { useState } from "react";
import { apiFetch, tokenResponseToSession, type StoredSession } from "@/lib/api";
import { DEMO_PERSONAS, SEGMENT_LABELS } from "@/lib/format";
import type { TaxProfileOut, TaxYear, TokenResponse } from "@/lib/types";
import {
  ArchiveIcon,
  CalendarIcon,
  CopilotIcon,
  FlaskIcon,
  MenuIcon,
  OverviewIcon,
  ScaleIcon,
  VaultIcon,
} from "./Icons";
import { ModalDialog } from "./ModalDialog";

export type WorkspaceTab =
  | "overview"
  | "vault"
  | "wealth"
  | "analytics"
  | "copilot"
  | "compliance"
  | "exports";

export const NAV_ITEMS: {
  id: WorkspaceTab;
  label: string;
  shortDesc: string;
  Icon: typeof OverviewIcon;
}[] = [
  { id: "overview", label: "Overview & Forecast", shortDesc: "Tax ledger & slab headroom", Icon: OverviewIcon },
  { id: "vault", label: "Vault & Ledger", shortDesc: "OCR docs & ML transactions", Icon: VaultIcon },
  { id: "wealth", label: "§116 Wealth & Optimizer", shortDesc: "Anti-plug & what-if savings", Icon: ScaleIcon },
  { id: "analytics", label: "Risk & ML Lab", shortDesc: "Z-scores, OOD matrix & RAG", Icon: FlaskIcon },
  { id: "copilot", label: "Tax Copilot", shortDesc: "PII-redacted cited Q&A", Icon: CopilotIcon },
  { id: "compliance", label: "Compliance Calendar", shortDesc: "Deadlines & SBP 9471 alerts", Icon: CalendarIcon },
  { id: "exports", label: "IRIS Export & Audit", shortDesc: "PDF/ZIP pack & hash chain", Icon: ArchiveIcon },
];

interface CommandShellProps {
  session: StoredSession;
  taxYear: TaxYear;
  activeTab: WorkspaceTab;
  profile: TaxProfileOut | null;
  openAlertsCount: number;
  onSelectTab: (tab: WorkspaceTab) => void;
  onChangeTaxYear: (year: TaxYear) => void;
  onSwitchSession: (session: StoredSession) => void;
  onSignOut: () => void;
  children: React.ReactNode;
}

export function CommandShell({
  session,
  taxYear,
  activeTab,
  profile,
  openAlertsCount,
  onSelectTab,
  onChangeTaxYear,
  onSwitchSession,
  onSignOut,
  children,
}: CommandShellProps) {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [switcherOpen, setSwitcherOpen] = useState(false);
  const [switchingKey, setSwitchingKey] = useState<string | null>(null);
  const [switchError, setSwitchError] = useState<string | null>(null);

  const activeNav = NAV_ITEMS.find((n) => n.id === activeTab) ?? NAV_ITEMS[0];

  const handlePersonaSwitch = async (persona: (typeof DEMO_PERSONAS)[number]) => {
    setSwitchError(null);
    setSwitchingKey(persona.key);
    try {
      const res = await apiFetch<TokenResponse>("/auth/login", {
        method: "POST",
        body: { email: persona.email, password: persona.password },
      });
      onSwitchSession(tokenResponseToSession(res));
      setSwitcherOpen(false);
    } catch (err) {
      setSwitchError(err instanceof Error ? err.message : "Switch failed.");
    } finally {
      setSwitchingKey(null);
    }
  };

  const renderSidebarContent = (showBrandHeader: boolean) => (
    <div className="flex h-full flex-col justify-between">
      <div>
        {showBrandHeader ? (
          <div className="flex items-center justify-between border-b border-[#E6E4DD] px-4 py-4">
            <div className="flex items-center gap-2.5">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#0B5D45] font-mono text-xs font-bold text-white">
                TP
              </div>
              <div>
                <p className="text-sm font-semibold tracking-tight text-[#111827]">TaxPilot</p>
                <p className="text-[0.8125rem] text-[#6B7280]">Pakistan FBR Ledger</p>
              </div>
            </div>
          </div>
        ) : null}

        <nav aria-label="Primary workspace navigation" className="space-y-1 px-2.5 py-3">
          {NAV_ITEMS.map(({ id, label, shortDesc, Icon }) => {
            const active = activeTab === id;
            return (
              <button
                key={id}
                type="button"
                onClick={() => {
                  onSelectTab(id);
                  setDrawerOpen(false);
                }}
                aria-current={active ? "page" : undefined}
                className={`flex w-full items-start gap-2.5 rounded-lg px-3 py-2 text-left transition ${
                  active
                    ? "bg-[#ECFDF5] text-[#0B5D45]"
                    : "text-[#374151] hover:bg-[#F2F0EA]"
                }`}
              >
                <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${active ? "text-[#0B5D45]" : "text-[#6B7280]"}`} />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-1.5">
                    <span className={`truncate text-xs ${active ? "font-semibold" : "font-medium"}`}>
                      {label}
                    </span>
                    {id === "compliance" && openAlertsCount > 0 ? (
                      <span className="rounded-full bg-red-100 px-1.5 py-0.5 font-mono text-[0.75rem] font-semibold text-red-800">
                        {openAlertsCount}
                      </span>
                    ) : null}
                  </div>
                  <p className="truncate text-[0.75rem] text-[#6B7280]">{shortDesc}</p>
                </div>
              </button>
            );
          })}
        </nav>
      </div>

      {/* Bottom taxpayer status card */}
      <div className="border-t border-[#E6E4DD] p-3">
        <div className="rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-3">
          <p className="truncate text-xs font-semibold text-[#111827]">{session.user.full_name}</p>
          <p className="truncate font-mono text-[0.8125rem] text-[#6B7280]">{session.user.email}</p>
          {profile ? (
            <div className="mt-2 flex flex-wrap gap-1">
              <span
                className={`rounded border px-1.5 py-0.5 text-[0.75rem] font-medium ${
                  profile.is_atl_filer
                    ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                    : "border-red-200 bg-red-50 text-red-800"
                }`}
              >
                {profile.is_atl_filer ? "ATL Filer" : "Non-ATL"}
              </span>
              {profile.is_pseb_registered ? (
                <span className="rounded border border-emerald-200 bg-emerald-50 px-1.5 py-0.5 text-[0.75rem] font-medium text-emerald-800">
                  PSEB 0.25%
                </span>
              ) : null}
            </div>
          ) : null}
          <div className="mt-2.5 flex gap-1.5">
            <button
              type="button"
              onClick={() => setSwitcherOpen(true)}
              className="flex-1 rounded-md border border-[#D1CFC7] bg-white px-2 py-1 text-[0.8125rem] font-medium text-[#111827] hover:bg-[#F2F0EA]"
            >
              Switch Persona
            </button>
            <button
              type="button"
              onClick={onSignOut}
              className="rounded-md border border-[#E6E4DD] px-2 py-1 text-[0.8125rem] font-medium text-[#4B5563] hover:bg-red-50 hover:text-red-800"
            >
              Sign Out
            </button>
          </div>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-[#F8F7F4] text-[#111827]">
      {/* Desktop Sidebar Rail */}
      <aside className="hidden w-64 shrink-0 border-r border-[#E6E4DD] bg-white lg:block">
        <div className="sticky top-0 h-screen">{renderSidebarContent(true)}</div>
      </aside>

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Sticky 64px Top Utility Bar */}
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between gap-3 border-b border-[#E6E4DD] bg-white/95 px-4 backdrop-blur sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              aria-label="Open navigation menu"
              className="rounded-md border border-[#E6E4DD] p-1.5 text-[#374151] hover:bg-[#F2F0EA] lg:hidden"
            >
              <MenuIcon className="h-4 w-4" />
            </button>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h1 className="truncate text-sm font-semibold text-[#111827] sm:text-base">
                  {activeNav.label}
                </h1>
                {profile ? (
                  <span className="hidden rounded-md border border-[#E6E4DD] bg-[#F8F7F4] px-2 py-0.5 text-[0.8125rem] font-medium text-[#4B5563] md:inline-block">
                    {SEGMENT_LABELS[profile.taxpayer_segment] ?? profile.taxpayer_segment}
                  </span>
                ) : null}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            {/* Tax Year Switcher TY2026 / TY2027 */}
            <div
              role="group"
              aria-label="Tax Year Selector"
              className="inline-flex rounded-lg border border-[#D1CFC7] bg-[#F8F7F4] p-0.5"
            >
              {([2026, 2027] as TaxYear[]).map((yr) => {
                const selected = taxYear === yr;
                return (
                  <button
                    key={yr}
                    type="button"
                    onClick={() => onChangeTaxYear(yr)}
                    aria-pressed={selected}
                    className={`rounded-md px-2.5 py-1 text-xs font-semibold tabular-nums transition ${
                      selected
                        ? "bg-[#0B5D45] text-white shadow-xs"
                        : "text-[#4B5563] hover:text-[#111827]"
                    }`}
                  >
                    TY{yr}
                  </button>
                );
              })}
            </div>

            <button
              type="button"
              onClick={() => setSwitcherOpen(true)}
              className="hidden rounded-lg border border-[#D1CFC7] bg-white px-2.5 py-1.5 text-xs font-medium text-[#111827] hover:bg-[#F2F0EA] sm:inline-block"
            >
              {session.user.full_name.split(" ")[0]} · Switch
            </button>
          </div>
        </header>

        {/* Workspace Main Body */}
        <main className="mx-auto w-full min-w-0 max-w-7xl flex-1 overflow-x-clip px-4 py-6 sm:px-6">
          {children}
        </main>
      </div>

      {/* Mobile Navigation Native Dialog */}
      <ModalDialog
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        title="TaxPilot Navigation"
        subtitle={`${session.user.full_name} · TY${taxYear}`}
      >
        <div className="space-y-1">{renderSidebarContent(false)}</div>
      </ModalDialog>

      {/* Quick Demo Persona Switcher Modal */}
      <ModalDialog
        open={switcherOpen}
        onClose={() => setSwitcherOpen(false)}
        title="Switch Taxpayer Persona"
        subtitle="Signs into a seeded Pakistani taxpayer profile and resets active session view."
      >
        <div className="space-y-2.5">
          {switchError ? (
            <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
              {switchError}
            </div>
          ) : null}
          {DEMO_PERSONAS.map((p) => {
            const isCurrent = session.user.email === p.email;
            return (
              <button
                key={p.key}
                type="button"
                disabled={switchingKey !== null}
                onClick={() => handlePersonaSwitch(p)}
                className={`flex w-full items-start justify-between gap-3 rounded-xl border p-3.5 text-left transition ${
                  isCurrent
                    ? "border-[#0B5D45] bg-[#ECFDF5]/60"
                    : "border-[#E6E4DD] bg-white hover:border-[#0B5D45]"
                }`}
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-semibold text-[#111827]">{p.name}</span>
                    <span className="rounded bg-[#F2F0EA] px-1.5 py-0.5 text-[0.75rem] font-medium text-[#4B5563]">
                      {p.city}
                    </span>
                    {isCurrent ? (
                      <span className="rounded bg-[#0B5D45] px-1.5 py-0.5 text-[0.75rem] font-semibold text-white">
                        Active
                      </span>
                    ) : null}
                  </div>
                  <p className="mt-1 text-xs text-[#4B5563]">{p.summary}</p>
                </div>
                <span className="shrink-0 text-xs font-semibold text-[#0B5D45]">
                  {switchingKey === p.key ? "Loading..." : isCurrent ? "Reload" : "Switch ->"}
                </span>
              </button>
            );
          })}
        </div>
      </ModalDialog>
    </div>
  );
}
