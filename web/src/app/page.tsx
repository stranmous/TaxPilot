"use client";

import { useCallback, useEffect, useState } from "react";
import { AuthGate } from "@/components/AuthGate";
import { CommandShell, type WorkspaceTab } from "@/components/CommandShell";
import { ComplianceView } from "@/components/ComplianceView";
import { CopilotView } from "@/components/CopilotView";
import { ExportsAndAuditView } from "@/components/ExportsAndAuditView";
import { OverviewAndForecastView } from "@/components/OverviewAndForecastView";
import { RiskAndMlLabView } from "@/components/RiskAndMlLabView";
import { VaultAndLedgerView } from "@/components/VaultAndLedgerView";
import { WealthAndOptimizerView } from "@/components/WealthAndOptimizerView";
import {
  apiFetch,
  loadStoredSession,
  saveStoredSession,
  type StoredSession,
} from "@/lib/api";
import type { ComplianceEventOut, TaxProfileOut, TaxYear } from "@/lib/types";

export default function Home() {
  const [hydrated, setHydrated] = useState(false);
  const [session, setSession] = useState<StoredSession | null>(null);
  const [taxYear, setTaxYear] = useState<TaxYear>(2027);
  const [activeTab, setActiveTab] = useState<WorkspaceTab>("overview");
  const [profile, setProfile] = useState<TaxProfileOut | null>(null);
  const [openAlertsCount, setOpenAlertsCount] = useState(0);

  useEffect(() => {
    setSession(loadStoredSession());
    setHydrated(true);
  }, []);

  const handleSessionChange = useCallback((next: StoredSession | null) => {
    saveStoredSession(next);
    setSession(next);
    if (!next) {
      setProfile(null);
      setOpenAlertsCount(0);
    }
  }, []);

  useEffect(() => {
    if (!session) return;
    const controller = new AbortController();
    let cancelled = false;

    Promise.all([
      apiFetch<TaxProfileOut>(`/profile/${taxYear}`, {
        session,
        onSessionUpdate: handleSessionChange,
        signal: controller.signal,
      }),
      apiFetch<ComplianceEventOut[]>(
        `/compliance/alerts?tax_year=${taxYear}&as_of=2026-11-22`,
        {
          session,
          onSessionUpdate: handleSessionChange,
          signal: controller.signal,
        },
      ),
    ])
      .then(([prof, alerts]) => {
        if (cancelled) return;
        setProfile(prof);
        setOpenAlertsCount(alerts.length);
      })
      .catch(() => {
        // Non-blocking top-bar metadata fetch; active tabs surface explicit errors
      });

    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [session, taxYear, handleSessionChange]);

  if (!hydrated) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F8F7F4] text-sm text-[#4B5563]">
        Loading TaxPilot Workspace…
      </div>
    );
  }

  if (!session) {
    return <AuthGate onAuthenticated={handleSessionChange} />;
  }

  const viewKey = `${session.user.id}:${taxYear}`;

  return (
    <CommandShell
      session={session}
      taxYear={taxYear}
      activeTab={activeTab}
      profile={profile}
      openAlertsCount={openAlertsCount}
      onSelectTab={setActiveTab}
      onChangeTaxYear={setTaxYear}
      onSwitchSession={(next) => {
        handleSessionChange(next);
        setActiveTab("overview");
      }}
      onSignOut={() => handleSessionChange(null)}
    >
      {activeTab === "overview" ? (
        <OverviewAndForecastView
          key={`overview:${viewKey}`}
          session={session}
          taxYear={taxYear}
          onSessionUpdate={handleSessionChange}
          onProfileUpdated={setProfile}
        />
      ) : activeTab === "vault" ? (
        <VaultAndLedgerView
          key={`vault:${viewKey}`}
          session={session}
          taxYear={taxYear}
          onSessionUpdate={handleSessionChange}
        />
      ) : activeTab === "wealth" ? (
        <WealthAndOptimizerView
          key={`wealth:${viewKey}`}
          session={session}
          taxYear={taxYear}
          onSessionUpdate={handleSessionChange}
        />
      ) : activeTab === "analytics" ? (
        <RiskAndMlLabView
          key={`analytics:${viewKey}`}
          session={session}
          taxYear={taxYear}
          onSessionUpdate={handleSessionChange}
        />
      ) : activeTab === "copilot" ? (
        <CopilotView
          key={`copilot:${viewKey}`}
          session={session}
          taxYear={taxYear}
          onSessionUpdate={handleSessionChange}
        />
      ) : activeTab === "compliance" ? (
        <ComplianceView
          key={`compliance:${viewKey}`}
          session={session}
          taxYear={taxYear}
          onSessionUpdate={handleSessionChange}
          onAlertsCountChange={setOpenAlertsCount}
        />
      ) : (
        <ExportsAndAuditView
          key={`exports:${viewKey}`}
          session={session}
          taxYear={taxYear}
          onSessionUpdate={handleSessionChange}
        />
      )}
    </CommandShell>
  );
}
