"use client";

import React, { useEffect, useState } from "react";
import {
  Layers,
  Mail,
  Phone,
  ShieldCheck,
  Sparkles,
  KeyRound,
  ArrowRight,
  ArrowLeft,
  CheckCircle2,
  AlertCircle,
  Loader2,
  GitCompare,
  Plug,
  Database,
} from "lucide-react";
import { AuthMe, OtpRequestResponse } from "@/lib/types";
import { api } from "@/lib/api";

interface AuthGateProps {
  authInfo: AuthMe | null;
  onAuthenticated: () => Promise<void>;
}

const ROLES = [
  "Principal Data Architect",
  "Data Architect",
  "Lead Lakehouse Architect",
  "Enterprise Data Modeler",
  "Analytics Engineer",
  "Data Engineer",
];

export function AuthGate({ authInfo, onAuthenticated }: AuthGateProps) {
  const defaultTab = (authInfo?.registered_users_count ?? 0) === 0 ? "register" : "login";
  const [mode, setMode] = useState<"login" | "register">(defaultTab);
  const [step, setStep] = useState<"contact" | "otp">("contact");

  const [fullName, setFullName] = useState("");
  const [contact, setContact] = useState("");
  const [organization, setOrganization] = useState("");
  const [role, setRole] = useState("Data Architect");

  const [challenge, setChallenge] = useState<OtpRequestResponse | null>(null);
  const [otpCode, setOtpCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cooldown, setCooldown] = useState(0);

  useEffect(() => {
    if (cooldown <= 0) return;
    const t = setInterval(() => setCooldown((c) => Math.max(0, c - 1)), 1000);
    return () => clearInterval(t);
  }, [cooldown]);

  const isEmailInput = contact.includes("@");
  const isPhoneInput = !isEmailInput && /\d{4,}/.test(contact);

  const handleRequestOtp = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res =
        mode === "register"
          ? await api.registerRequestOtp({
              full_name: fullName.trim(),
              contact: contact.trim(),
              organization: organization.trim(),
              role,
            })
          : await api.loginRequestOtp({
              contact: contact.trim(),
            });
      setChallenge(res);
      setOtpCode("");
      setStep("otp");
      setCooldown(12);
    } catch (err: any) {
      setError(err.message || "Could not send verification code.");
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyOtp = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!challenge) return;
    setBusy(true);
    setError(null);
    try {
      await api.verifyOtp({
        challenge_id: challenge.challenge_id,
        contact: challenge.contact,
        code: otpCode.trim(),
      });
      await onAuthenticated();
    } catch (err: any) {
      setError(err.message || "Verification failed.");
    } finally {
      setBusy(false);
    }
  };

  const switchMode = (next: "login" | "register") => {
    setMode(next);
    setStep("contact");
    setChallenge(null);
    setOtpCode("");
    setError(null);
  };

  return (
    <div className="min-h-screen w-full bg-[#090d16] text-slate-100 flex items-center justify-center p-4 md:p-8 relative overflow-hidden">
      {/* Subtle Ambient Glow */}
      <div className="pointer-events-none absolute -top-40 -left-40 h-96 w-96 rounded-full bg-indigo-600/15 blur-3xl" />
      <div className="pointer-events-none absolute -bottom-40 -right-40 h-96 w-96 rounded-full bg-sky-500/15 blur-3xl" />

      <div className="relative z-10 w-full max-w-5xl grid grid-cols-1 lg:grid-cols-12 rounded-3xl border border-slate-800 bg-[#0d1424]/95 shadow-2xl overflow-hidden">
        {/* Left Brand & Value Proposition Panel */}
        <div className="lg:col-span-6 p-8 md:p-10 bg-gradient-to-br from-indigo-950/60 via-[#0d1424] to-slate-950 border-b lg:border-b-0 lg:border-r border-slate-800/80 flex flex-col justify-between space-y-8">
          <div className="space-y-6">
            <div className="flex items-center gap-3">
              <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-sky-500 shadow-lg shadow-indigo-500/30">
                <Layers className="h-6 w-6 text-white" />
              </div>
              <div>
                <div className="text-xl font-bold tracking-tight text-white">
                  LakeModel <span className="text-indigo-400">AI</span>
                </div>
                <div className="text-[11px] text-slate-400">
                  Open-Source Multi-Platform Agentic Data Modeler
                </div>
              </div>
            </div>

            <div className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/35 bg-emerald-500/10 px-3 py-1 text-[11px] font-semibold text-emerald-300">
              <ShieldCheck className="h-3.5 w-3.5" /> MIT Open Source · Passwordless Email &amp; Phone OTP
            </div>

            <div className="space-y-2">
              <h1 className="text-2xl md:text-3xl font-bold text-white leading-tight">
                Enterprise ER &amp; Medallion Modeling, Built for Humans and AI Agents.
              </h1>
              <p className="text-xs md:text-sm text-slate-400 leading-relaxed">
                Register with your email or mobile number to enter the collaborative studio—design strict platform-native models for Databricks, Snowflake, BigQuery, Iceberg &amp; PostgreSQL.
              </p>
            </div>

            <div className="space-y-3 pt-1 text-xs">
              {[
                {
                  icon: Sparkles,
                  color: "text-violet-300",
                  title: "AI Medallion Modeler & Surgical Co-Architect",
                  desc: "Generate Bronze/Silver/Gold + Kimball Star Schemas from JSON, XML, CSV, SQL, Parquet, or Erwin XML.",
                },
                {
                  icon: Database,
                  color: "text-sky-300",
                  title: "Strict Multi-Platform Datatype Engine",
                  desc: "Platform-validated physical models & 1-click Erwin-style Retarget/Clone across 5 cloud data engines.",
                },
                {
                  icon: GitCompare,
                  color: "text-emerald-300",
                  title: "Complete Compare, Peer Review & 2-Architect Quorum",
                  desc: "Live SSE collaboration, Checkout Locks, breaking-change ALTER TABLE diffs, and separation of duties.",
                },
                {
                  icon: Plug,
                  color: "text-amber-300",
                  title: "16-Tool Governed MCP Server",
                  desc: "Connect ChatGPT Desktop, Claude Code, VS Code, Cursor & Antigravity directly to your live ERD canvas.",
                },
              ].map((item) => {
                const Icon = item.icon;
                return (
                  <div key={item.title} className="flex items-start gap-3">
                    <div className="mt-0.5 rounded-lg border border-slate-800 bg-slate-900/90 p-1.5 shrink-0">
                      <Icon className={`h-4 w-4 ${item.color}`} />
                    </div>
                    <div>
                      <div className="font-semibold text-slate-100">{item.title}</div>
                      <div className="text-[11px] text-slate-400 leading-snug">{item.desc}</div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="pt-4 border-t border-slate-800/80 flex items-center justify-between text-[11px] text-slate-500">
            <span>Supports Email (SMTP) &amp; Phone (SMS / Twilio) OTP</span>
            <span className="font-mono text-slate-400">MIT License</span>
          </div>
        </div>

        {/* Right Interactive Registration & OTP Sign-In Panel */}
        <div className="lg:col-span-6 p-8 md:p-10 flex flex-col justify-center">
          {/* Mode Tabs */}
          <div className="grid grid-cols-2 rounded-xl border border-slate-800 bg-slate-950/70 p-1 mb-6">
            <button
              type="button"
              onClick={() => switchMode("login")}
              className={`rounded-lg py-2 text-xs font-semibold transition ${
                mode === "login"
                  ? "bg-indigo-600 text-white shadow"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Sign In (OTP)
            </button>
            <button
              type="button"
              onClick={() => switchMode("register")}
              className={`rounded-lg py-2 text-xs font-semibold transition ${
                mode === "register"
                  ? "bg-indigo-600 text-white shadow"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Create Account
            </button>
          </div>

          {step === "contact" ? (
            <form onSubmit={handleRequestOtp} className="space-y-4 text-xs">
              <div>
                <h2 className="text-lg font-bold text-white">
                  {mode === "register" ? "Create your LakeModel AI account" : "Sign in with a one-time code"}
                </h2>
                <p className="text-slate-400 mt-0.5">
                  {mode === "register"
                    ? "Enter your email address or phone number — we will send a 6-digit OTP to verify and sign you in."
                    : "Enter your registered email address or phone number to receive a 6-digit verification code."}
                </p>
              </div>

              {mode === "register" && (
                <div>
                  <label className="block text-[11px] font-medium text-slate-300 mb-1">
                    Full Name <span className="text-rose-400">*</span>
                  </label>
                  <input
                    required
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="e.g., Alex Rivera"
                    className="w-full rounded-xl border border-slate-700 bg-slate-900 px-3.5 py-2.5 text-xs text-white placeholder-slate-500 focus:border-indigo-400 focus:outline-none"
                  />
                </div>
              )}

              <div>
                <label className="block text-[11px] font-medium text-slate-300 mb-1">
                  Email Address or Phone Number <span className="text-rose-400">*</span>
                </label>
                <div className="relative">
                  <div className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400">
                    {isPhoneInput ? <Phone className="h-4 w-4 text-sky-400" /> : <Mail className="h-4 w-4 text-indigo-400" />}
                  </div>
                  <input
                    required
                    value={contact}
                    onChange={(e) => setContact(e.target.value)}
                    placeholder="alex@company.com  or  +1 555 234 5678"
                    className="w-full rounded-xl border border-slate-700 bg-slate-900 pl-10 pr-24 py-2.5 text-xs text-white placeholder-slate-500 focus:border-indigo-400 focus:outline-none"
                  />
                  {(isEmailInput || isPhoneInput) && (
                    <span className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-md bg-slate-800 border border-slate-700 px-2 py-0.5 font-mono text-[10px] text-slate-300">
                      {isEmailInput ? "EMAIL OTP" : "SMS OTP"}
                    </span>
                  )}
                </div>
              </div>

              {mode === "register" && (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="block text-[11px] font-medium text-slate-300 mb-1">
                      Organization / Team
                    </label>
                    <input
                      value={organization}
                      onChange={(e) => setOrganization(e.target.value)}
                      placeholder="e.g., Acme Data Platform"
                      className="w-full rounded-xl border border-slate-700 bg-slate-900 px-3 py-2.5 text-xs text-white placeholder-slate-500 focus:border-indigo-400 focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-medium text-slate-300 mb-1">
                      Role
                    </label>
                    <select
                      value={role}
                      onChange={(e) => setRole(e.target.value)}
                      className="w-full rounded-xl border border-slate-700 bg-slate-900 px-3 py-2.5 text-xs text-white focus:border-indigo-400 focus:outline-none"
                    >
                      {ROLES.map((r) => (
                        <option key={r} value={r}>
                          {r}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              )}

              {error && (
                <div className="rounded-xl border border-rose-500/40 bg-rose-950/35 p-3 text-rose-200 flex items-start gap-2">
                  <AlertCircle className="h-4 w-4 text-rose-400 shrink-0 mt-0.5" />
                  <div className="space-y-1.5">
                    <div>{error}</div>
                    {mode === "login" && error.toLowerCase().includes("no account found") && (
                      <button
                        type="button"
                        onClick={() => switchMode("register")}
                        className="font-semibold text-indigo-300 hover:text-indigo-200 underline"
                      >
                        Create an account with this {isPhoneInput ? "phone number" : "email"} →
                      </button>
                    )}
                    {mode === "register" && error.toLowerCase().includes("already registered") && (
                      <button
                        type="button"
                        onClick={() => switchMode("login")}
                        className="font-semibold text-indigo-300 hover:text-indigo-200 underline"
                      >
                        Switch to Sign In →
                      </button>
                    )}
                  </div>
                </div>
              )}

              <button
                type="submit"
                disabled={busy}
                className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 px-4 py-3 text-xs font-bold text-white shadow-lg shadow-indigo-900/40 hover:from-indigo-500 hover:to-violet-500 disabled:opacity-50 transition"
              >
                {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <KeyRound className="h-4 w-4" />}
                {busy ? "Sending Verification Code..." : "Send 6-Digit Verification Code (OTP)"}
                {!busy && <ArrowRight className="h-3.5 w-3.5" />}
              </button>

              {authInfo?.otp_delivery?.dev_preview_enabled && (
                <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3 text-[11px] text-slate-400">
                  <strong className="text-slate-200">Zero-Setup Open-Source Mode:</strong> No SMTP or SMS gateway is configured yet, so your 6-digit OTP will appear directly on the next screen (and in server logs). Configure <code className="text-indigo-300">SMTP_HOST</code> or <code className="text-indigo-300">TWILIO_*</code> in <code className="text-indigo-300">.env</code> for real email/SMS delivery.
                </div>
              )}
            </form>
          ) : (
            <form onSubmit={handleVerifyOtp} className="space-y-4 text-xs">
              <button
                type="button"
                onClick={() => {
                  setStep("contact");
                  setError(null);
                }}
                className="inline-flex items-center gap-1 text-[11px] text-slate-400 hover:text-white"
              >
                <ArrowLeft className="h-3.5 w-3.5" /> Change email or phone
              </button>

              <div>
                <h2 className="text-lg font-bold text-white">Enter your 6-digit verification code</h2>
                <p className="text-slate-400 mt-0.5">
                  Sent via <strong className="text-slate-200 uppercase">{challenge?.channel}</strong> to{" "}
                  <strong className="text-indigo-300 font-mono">{challenge?.contact}</strong>.
                </p>
              </div>

              {challenge?.dev_otp_preview && (
                <div className="rounded-xl border border-emerald-500/40 bg-emerald-950/25 p-3.5 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 font-semibold text-emerald-300 text-[11px]">
                      <CheckCircle2 className="h-3.5 w-3.5" /> Local Open-Source OTP Preview
                    </span>
                    <button
                      type="button"
                      onClick={() => setOtpCode(challenge.dev_otp_preview || "")}
                      className="rounded-md bg-emerald-600/30 border border-emerald-400/40 px-2.5 py-0.5 text-[10.5px] font-semibold text-emerald-200 hover:bg-emerald-600/50"
                    >
                      Auto-Fill Code
                    </button>
                  </div>
                  <div className="rounded-lg bg-slate-950 border border-emerald-500/30 py-2 text-center font-mono text-2xl font-bold tracking-[0.35em] text-emerald-300">
                    {challenge.dev_otp_preview}
                  </div>
                  <div className="text-[10.5px] text-emerald-200/75">
                    Configure SMTP or Twilio in <code className="font-mono">.env</code> to disable local preview and send live emails/SMS.
                  </div>
                </div>
              )}

              <div>
                <label className="block text-[11px] font-medium text-slate-300 mb-1">
                  6-Digit OTP Code
                </label>
                <input
                  required
                  autoFocus
                  inputMode="numeric"
                  maxLength={6}
                  value={otpCode}
                  onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                  placeholder="000000"
                  className="w-full rounded-xl border border-slate-700 bg-slate-900 px-4 py-3 text-center font-mono text-xl font-bold tracking-[0.4em] text-white placeholder-slate-600 focus:border-indigo-400 focus:outline-none"
                />
              </div>

              {error && (
                <div className="rounded-xl border border-rose-500/40 bg-rose-950/35 p-3 text-rose-200 flex items-start gap-2">
                  <AlertCircle className="h-4 w-4 text-rose-400 shrink-0 mt-0.5" />
                  <span>{error}</span>
                </div>
              )}

              <button
                type="submit"
                disabled={busy || otpCode.length < 6}
                className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-emerald-600 px-4 py-3 text-xs font-bold text-white shadow-lg shadow-emerald-950/40 hover:bg-emerald-500 disabled:opacity-45 transition"
              >
                {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}
                {busy ? "Verifying Code..." : "Verify OTP & Enter Studio"}
              </button>

              <div className="flex items-center justify-between text-[11px] text-slate-400 pt-1">
                <span>Code valid for 10 minutes</span>
                <button
                  type="button"
                  disabled={cooldown > 0 || busy}
                  onClick={() => handleRequestOtp()}
                  className="text-indigo-300 hover:text-indigo-200 disabled:text-slate-600 font-medium"
                >
                  {cooldown > 0 ? `Resend OTP in ${cooldown}s` : "Resend OTP"}
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
