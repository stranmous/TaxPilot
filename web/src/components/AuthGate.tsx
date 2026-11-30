"use client";

import { useState } from "react";
import { apiFetch, tokenResponseToSession, type StoredSession } from "@/lib/api";
import { DEMO_PERSONAS, SEGMENT_LABELS } from "@/lib/format";
import type { TaxpayerSegment, TokenResponse } from "@/lib/types";

interface AuthGateProps {
  onAuthenticated: (session: StoredSession) => void;
}

export function AuthGate({ onAuthenticated }: AuthGateProps) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [fullName, setFullName] = useState("");
  const [cnic, setCnic] = useState("");
  const [ntn, setNtn] = useState("");
  const [segment, setSegment] = useState<TaxpayerSegment>("FREELANCER_IT");
  const [busy, setBusy] = useState(false);
  const [busyPersona, setBusyPersona] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const switchMode = (nextMode: "login" | "register") => {
    setMode(nextMode);
    setEmail("");
    setPassword("");
    setShowPassword(false);
    setError(null);
  };

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const endpoint = mode === "login" ? "/auth/login" : "/auth/register";
      const payload =
        mode === "login"
          ? { email: email.trim(), password }
          : {
              email: email.trim(),
              password,
              full_name: fullName.trim(),
              cnic: cnic.trim() || null,
              ntn: ntn.trim() || null,
              taxpayer_segment: segment,
            };
      const res = await apiFetch<TokenResponse>(endpoint, {
        method: "POST",
        body: payload,
      });
      onAuthenticated(tokenResponseToSession(res));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setBusy(false);
    }
  };

  const handlePersonaDemo = async (persona: (typeof DEMO_PERSONAS)[number]) => {
    setError(null);
    setBusyPersona(persona.key);
    try {
      const res = await apiFetch<TokenResponse>("/auth/login", {
        method: "POST",
        body: { email: persona.email, password: persona.password },
      });
      onAuthenticated(tokenResponseToSession(res));
    } catch (err) {
      setError(
        err instanceof Error
          ? `Demo login failed (${persona.email}): ${err.message}`
          : "Demo persona login failed.",
      );
    } finally {
      setBusyPersona(null);
    }
  };

  return (
    <main className="min-h-screen bg-[#F8F7F4] text-[#111827]">
      <div className="mx-auto grid min-h-screen max-w-6xl grid-cols-1 gap-8 px-4 py-6 sm:px-6 lg:grid-cols-12 lg:items-center lg:py-8">
        {/* Left account switcher column */}
        <section className="min-w-0 space-y-6 lg:col-span-7">
          <div className="space-y-2.5">
            <div className="inline-flex items-center gap-2 rounded-full border border-[#D1CFC7] bg-white px-3 py-1 text-xs font-medium text-[#0B5D45]">
              <span className="h-2 w-2 rounded-full bg-[#0B5D45]" aria-hidden="true" />
              Pakistan FBR · TY2026 &amp; TY2027
            </div>
            <h1 className="text-3xl font-semibold tracking-tight text-[#111827] sm:text-4xl">
              TaxPilot
            </h1>
            <p className="max-w-xl text-sm leading-relaxed text-[#4B5563]">
              Sign in to manage your income tax returns, receipts, Section 116 wealth statement, and IRIS exports.
            </p>
          </div>

          <div className="rounded-xl border border-[#E6E4DD] bg-white p-4">
            <div className="border-b border-[#E6E4DD] pb-2.5">
              <h2 className="text-sm font-semibold text-[#111827]">Demo Accounts</h2>
              <p className="text-xs text-[#6B7280]">
                Select a sample taxpayer profile to sign in with one click.
              </p>
            </div>

            <div className="mt-3 grid gap-2.5 md:grid-cols-3">
              {DEMO_PERSONAS.map((p) => {
                const isLoading = busyPersona === p.key;
                return (
                  <button
                    key={p.key}
                    type="button"
                    disabled={busy || busyPersona !== null}
                    onClick={() => handlePersonaDemo(p)}
                    className="group flex flex-col justify-between rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-3 text-left transition hover:border-[#0B5D45] hover:bg-[#ECFDF5]/60 disabled:opacity-60"
                  >
                    <div>
                      <div className="flex items-start justify-between gap-1.5">
                        <span className="text-sm font-semibold leading-tight text-[#111827] group-hover:text-[#0B5D45]">
                          {p.name}
                        </span>
                        <span className="shrink-0 whitespace-nowrap rounded border border-[#D1CFC7] bg-white px-1.5 py-0.5 text-[0.75rem] font-medium text-[#4B5563]">
                          {p.city}
                        </span>
                      </div>
                      <p className="mt-1.5 inline-block rounded bg-[#ECFDF5] px-1.5 py-0.5 text-[0.8125rem] font-medium text-[#0B5D45]">
                        {p.badge}
                      </p>
                      <p className="mt-1.5 text-xs leading-snug text-[#4B5563]">{p.summary}</p>
                    </div>
                    <span className="mt-2.5 text-xs font-semibold text-[#0B5D45]">
                      {isLoading ? "Signing in..." : `Sign in as ${p.name.split(" ")[0]} ->`}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        </section>

        {/* Right Auth Form Column */}
        <section className="min-w-0 lg:col-span-5">
          <div className="rounded-2xl border border-[#E6E4DD] bg-white p-6 shadow-sm sm:p-7">
            <div className="flex rounded-lg border border-[#E6E4DD] bg-[#F8F7F4] p-1">
              <button
                type="button"
                onClick={() => switchMode("login")}
                className={`flex-1 rounded-md py-2 text-sm font-medium transition ${
                  mode === "login"
                    ? "bg-white text-[#111827] shadow-xs"
                    : "text-[#4B5563] hover:text-[#111827]"
                }`}
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => switchMode("register")}
                className={`flex-1 rounded-md py-2 text-sm font-medium transition ${
                  mode === "register"
                    ? "bg-white text-[#111827] shadow-xs"
                    : "text-[#4B5563] hover:text-[#111827]"
                }`}
              >
                Create Account
              </button>
            </div>

            <form onSubmit={handleSubmit} className="mt-6 space-y-4">
              {mode === "register" ? (
                <div className="tp-field">
                  <label htmlFor="auth-fullname" className="block text-xs font-semibold text-[#111827]">
                    Full Legal Name
                  </label>
                  <span id="fullname-hint" className="mt-0.5 block text-[0.8125rem] text-[#6B7280]">
                    Matches your CNIC or NTN record
                  </span>
                  <input
                    id="auth-fullname"
                    name="full_name"
                    type="text"
                    required
                    minLength={2}
                    autoComplete="name"
                    aria-describedby="fullname-hint"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="Muhammad Bilal Qureshi"
                    className="tp-input mt-1"
                  />
                  <div className="tp-error-msg">Enter your full name (at least 2 characters).</div>
                </div>
              ) : null}

              <div className="tp-field">
                <label htmlFor="auth-email" className="block text-xs font-semibold text-[#111827]">
                  Email Address
                </label>
                <span id="email-hint" className="mt-0.5 block text-[0.8125rem] text-[#6B7280]">
                  e.g. name@domain.pk
                </span>
                <input
                  id="auth-email"
                  name="email"
                  type="email"
                  required
                  spellCheck={false}
                  autoComplete={mode === "login" ? "username" : "email"}
                  enterKeyHint="next"
                  aria-describedby="email-hint"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="hamza.freelancer@taxpilot.pk"
                  className="tp-input mt-1"
                />
                <div className="tp-error-msg">Enter a valid email address like you@example.pk.</div>
              </div>

              <div className="tp-field">
                <div className="flex items-center justify-between">
                  <label htmlFor="auth-password" className="block text-xs font-semibold text-[#111827]">
                    Password
                  </label>
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    className="text-xs font-medium text-[#0B5D45] hover:underline"
                  >
                    {showPassword ? "Hide password" : "Show password"}
                  </button>
                </div>
                {mode === "register" ? (
                  <span id="password-rules" className="tp-rules-hint mt-0.5 block text-[0.8125rem] text-[#6B7280]">
                    At least 8 characters (letters, numbers &amp; symbols supported)
                  </span>
                ) : null}
                <input
                  id="auth-password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  required
                  minLength={8}
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                  enterKeyHint="done"
                  aria-describedby={mode === "register" ? "password-rules" : undefined}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••••••"
                  className="tp-input mt-1"
                />
                <div className="tp-error-msg">Password must be at least 8 characters.</div>
              </div>

              {mode === "register" ? (
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <label htmlFor="auth-cnic" className="block text-xs font-semibold text-[#111827]">
                      CNIC (Optional)
                    </label>
                    <input
                      id="auth-cnic"
                      name="cnic"
                      type="text"
                      value={cnic}
                      onChange={(e) => setCnic(e.target.value)}
                      placeholder="35202-1234567-1"
                      className="tp-input mt-1 font-mono"
                    />
                  </div>
                  <div>
                    <label htmlFor="auth-ntn" className="block text-xs font-semibold text-[#111827]">
                      NTN (Optional)
                    </label>
                    <input
                      id="auth-ntn"
                      name="ntn"
                      type="text"
                      value={ntn}
                      onChange={(e) => setNtn(e.target.value)}
                      placeholder="1234567-8"
                      className="tp-input mt-1 font-mono"
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <label htmlFor="auth-segment" className="block text-xs font-semibold text-[#111827]">
                      Primary Taxpayer Category
                    </label>
                    <select
                      id="auth-segment"
                      value={segment}
                      onChange={(e) => setSegment(e.target.value as TaxpayerSegment)}
                      className="tp-input mt-1"
                    >
                      {(Object.keys(SEGMENT_LABELS) as TaxpayerSegment[]).map((seg) => (
                        <option key={seg} value={seg}>
                          {SEGMENT_LABELS[seg]}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              ) : null}

              {error ? (
                <div
                  role="alert"
                  className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs font-medium text-red-800"
                >
                  {error}
                </div>
              ) : null}

              <button
                type="submit"
                disabled={busy}
                className="w-full rounded-lg bg-[#0B5D45] px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-[#094A37] disabled:opacity-60"
              >
                {busy
                  ? mode === "login"
                    ? "Signing in..."
                    : "Creating account..."
                  : mode === "login"
                    ? "Sign In"
                    : "Create Account"}
              </button>
            </form>
          </div>
        </section>
      </div>
    </main>
  );
}
