"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  X,
  CheckCircle2,
  Clock,
  Send,
  Users,
  ShieldCheck,
  XCircle,
  RotateCcw,
  Lock,
  Rocket,
  ExternalLink,
} from "lucide-react";
import { AuthMe, ProjectDetail } from "@/lib/types";
import { api } from "@/lib/api";

const ARCHITECTS = [
  { name: "Priya Nair", role: "Principal Data Architect" },
  { name: "Marcus Vance", role: "Lead Lakehouse Architect" },
  { name: "Elena Rostova", role: "Enterprise Data Modeler" },
  { name: "David Chen", role: "Domain Architect" },
];

interface ModelApprovalModalProps {
  project: ProjectDetail;
  currentUser?: AuthMe | null;
  onClose: () => void;
  onStatusChanged: () => Promise<void>;
}

export function ModelApprovalModal({
  project,
  currentUser,
  onClose,
  onStatusChanged,
}: ModelApprovalModalProps) {
  const lockedToVerifiedUser = Boolean(currentUser?.authenticated && !currentUser?.allow_persona_switcher);
  const [data, setData] = useState<any | null>(null);
  const [selectedPersona, setSelectedPersona] = useState(ARCHITECTS[0]);
  const actingPersona = lockedToVerifiedUser
    ? { name: currentUser!.display_name, role: currentUser!.role || "Data Architect" }
    : selectedPersona;
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const load = useCallback(async () => {
    const res = await api.getModelReviews(project.id);
    setData(res);
  }, [project.id]);

  useEffect(() => {
    load().catch(() => {});
  }, [load]);

  const status: string = data?.status || project.status;
  const owner: string = data?.owner || project.created_by;
  const isOwner = actingPersona.name.toLowerCase() === owner.toLowerCase();

  const handleSubmitForReview = async () => {
    setBusy(true);
    setFeedback(null);
    try {
      const res = await api.submitModelForReview(project.id, {
        submitted_by: actingPersona.name,
        comment,
      });
      setData(res);
      setComment("");
      await onStatusChanged();
      setFeedback({
        type: "ok",
        text: `Submitted for peer review by ${actingPersona.name}. Switch the Acting Architect selector to a peer architect to review and approve.`,
      });
    } catch (e: any) {
      setFeedback({ type: "err", text: e.message || "Failed to submit for review" });
    } finally {
      setBusy(false);
    }
  };

  const handleDecision = async (decision: "APPROVED" | "CHANGES_REQUESTED") => {
    setBusy(true);
    setFeedback(null);
    try {
      const res = await api.reviewModel(project.id, {
        reviewer_name: actingPersona.name,
        reviewer_role: actingPersona.role,
        decision,
        comment,
      });
      setData(res);
      setComment("");
      await onStatusChanged();
      setFeedback({
        type: "ok",
        text:
          decision === "APPROVED"
            ? `Model APPROVED by ${actingPersona.name}! Databricks Dev deployment, CI/CD export, and Business Portal publishing are now unlocked.`
            : `Changes requested by ${actingPersona.name}. Model returned to DRAFT for the owner (${owner}) to update.`,
      });
    } catch (e: any) {
      setFeedback({ type: "err", text: e.message || "Review action failed" });
    } finally {
      setBusy(false);
    }
  };

  const handleReopenDraft = async () => {
    setBusy(true);
    setFeedback(null);
    try {
      const res = await api.reopenModelAsDraft(project.id, {
        actor_name: actingPersona.name,
        comment,
      });
      setData(res);
      setComment("");
      await onStatusChanged();
      setFeedback({
        type: "ok",
        text: `Re-opened as ${res.version_tag} DRAFT. Submit for peer review again when revisions are complete.`,
      });
    } catch (e: any) {
      setFeedback({ type: "err", text: e.message || "Failed to reopen draft" });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="w-full max-w-2xl rounded-2xl border border-slate-700 bg-[#0d1424] shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
        <div className="flex items-center justify-between border-b border-slate-800 px-6 py-4 bg-slate-900">
          <div>
            <h2 className="text-base font-bold text-white flex items-center gap-2">
              <ShieldCheck className="h-5 w-5 text-emerald-400" />
              Model Governance &amp; Peer Architect Review
            </h2>
            <p className="text-xs text-slate-400">
              Models must be reviewed and approved by a peer architect/data modeler before Databricks deployment or Business Portal publishing.
            </p>
          </div>
          <button onClick={onClose} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-6 space-y-5 text-xs">
          {/* Lifecycle Stepper */}
          <div className="grid grid-cols-3 gap-2">
            {[
              { key: "DRAFT", label: "1. Draft Authoring", sub: "Owner designs model" },
              { key: "IN_REVIEW", label: "2. Peer Review", sub: "Another architect reviews" },
              { key: "APPROVED", label: "3. Approved", sub: "Deploy & Publish unlocked" },
            ].map((step) => {
              const active = status === step.key;
              const passed =
                (status === "IN_REVIEW" && step.key === "DRAFT") ||
                (status === "APPROVED" && step.key !== "APPROVED");
              return (
                <div
                  key={step.key}
                  className={`rounded-xl border p-3 ${
                    active
                      ? step.key === "APPROVED"
                        ? "border-emerald-400 bg-emerald-950/35"
                        : step.key === "IN_REVIEW"
                        ? "border-sky-400 bg-sky-950/35"
                        : "border-amber-400 bg-amber-950/30"
                      : passed
                      ? "border-emerald-500/30 bg-slate-900/60"
                      : "border-slate-800 bg-slate-900/40 opacity-60"
                  }`}
                >
                  <div className="font-bold text-white flex items-center gap-1.5">
                    {passed || (active && step.key === "APPROVED") ? (
                      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                    ) : active ? (
                      <Clock className="h-3.5 w-3.5 text-amber-300" />
                    ) : (
                      <Lock className="h-3 w-3 text-slate-500" />
                    )}
                    {step.label}
                  </div>
                  <div className="text-[10.5px] text-slate-400 mt-0.5">{step.sub}</div>
                </div>
              );
            })}
          </div>

          {/* Model Readiness Summary + Acting Architect Persona Switcher */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-sm font-bold text-white">{project.name}</div>
                <div className="text-[11px] text-slate-400">
                  Owner: <strong className="text-slate-200">{owner}</strong> · Version:{" "}
                  <strong className="font-mono text-indigo-300">{data?.version_tag || project.version_tag}</strong>
                </div>
              </div>
              <div className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5">
                <Users className="h-3.5 w-3.5 text-indigo-400" />
                {lockedToVerifiedUser ? (
                  <>
                    <span className="text-[11px] text-slate-400">Signed in as:</span>
                    <span className="text-xs font-semibold text-emerald-300">{actingPersona.name}</span>
                    <span className="rounded bg-emerald-500/15 border border-emerald-400/30 px-1.5 py-0.5 text-[9.5px] font-mono text-emerald-300">
                      VERIFIED
                    </span>
                  </>
                ) : (
                  <>
                    <span className="text-[11px] text-slate-400">Acting As:</span>
                    <select
                      value={selectedPersona.name}
                      onChange={(e) => {
                        const p = ARCHITECTS.find((x) => x.name === e.target.value);
                        if (p) setSelectedPersona(p);
                      }}
                      className="bg-transparent text-xs font-semibold text-white focus:outline-none"
                    >
                      {ARCHITECTS.map((p) => (
                        <option key={p.name} value={p.name} className="bg-slate-900">
                          {p.name} ({p.role.split(" ")[0]})
                        </option>
                      ))}
                    </select>
                  </>
                )}
              </div>
            </div>

            <div className="grid grid-cols-4 gap-2 text-center">
              {[
                ["Tables", project.entities.length, "text-white"],
                ["PK/FK Rels", project.relationships.length, "text-sky-300"],
                ["S2T Rules", project.mappings.length, "text-indigo-300"],
                [
                  "Standards",
                  `${data?.compliance_score ?? 100}%`,
                  (data?.compliance_score ?? 100) >= 90 ? "text-emerald-400" : "text-amber-300",
                ],
              ].map(([lbl, val, cls]) => (
                <div key={String(lbl)} className="rounded-lg bg-slate-950 border border-slate-800 p-2">
                  <div className={`text-sm font-bold ${cls}`}>{val}</div>
                  <div className="text-[10px] text-slate-400">{lbl}</div>
                </div>
              ))}
            </div>
          </div>

          {/* Action Panel Based on Current Lifecycle Status */}
          {status === "DRAFT" && (
            <div className="rounded-xl border border-amber-500/40 bg-amber-950/20 p-4 space-y-3">
              <div className="font-semibold text-amber-200">
                Ready for Peer Review? Submit this Draft Model
              </div>
              <textarea
                rows={2}
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                placeholder="Notes for the reviewing architect (e.g., Bronze Raw/Hydrate Event Hub CDC + Silver PaymentEventNotification ready for review)..."
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
              />
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] text-slate-400">
                  Submitting as Owner: <strong className="text-white">{actingPersona.name}</strong>
                </span>
                <button
                  type="button"
                  onClick={handleSubmitForReview}
                  disabled={busy}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
                >
                  <Send className="h-3.5 w-3.5" /> Submit for Peer Review
                </button>
              </div>
            </div>
          )}

          {status === "IN_REVIEW" && (
            <div className="rounded-xl border border-sky-500/40 bg-sky-950/20 p-4 space-y-3">
              <div className="font-semibold text-sky-200">
                Peer Review In Progress — Approval Required to Unlock Deploy &amp; Publish
              </div>
              {isOwner ? (
                <div className="rounded-lg border border-amber-500/40 bg-amber-950/30 p-3 text-amber-200 space-y-1.5">
                  <div>
                    <strong>Separation of Duties:</strong> You are signed in as the model owner (
                    <strong>{owner}</strong>), so you cannot approve your own model.
                  </div>
                  {lockedToVerifiedUser ? (
                    <div className="text-[11px] text-amber-200/85">
                      Have a peer architect sign in with their own account (or open a Private/Incognito window and register a second email/phone via OTP) to review and approve this model.{" "}
                      <span className="text-slate-400">(For solo local demos, set <code className="font-mono text-amber-100">DEMO_PERSONA_SWITCHER=true</code> in <code className="font-mono text-amber-100">backend/.env</code>.)</span>
                    </div>
                  ) : (
                    <div className="text-[11px] text-amber-200/85">
                      Switch the <strong>Acting As</strong> selector above to another architect (e.g., <strong>Marcus Vance</strong> or <strong>Elena Rostova</strong>) to review and approve this model.
                    </div>
                  )}
                </div>
              ) : (
                <>
                  <textarea
                    rows={2}
                    value={comment}
                    onChange={(e) => setComment(e.target.value)}
                    placeholder={`Enter peer review feedback as ${actingPersona.name}...`}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-white"
                  />
                  <div className="flex items-center justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => handleDecision("CHANGES_REQUESTED")}
                      disabled={busy}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/15 px-3.5 py-2 font-semibold text-rose-200 hover:bg-rose-500/25 disabled:opacity-50"
                    >
                      <XCircle className="h-3.5 w-3.5" /> Request Changes (Back to Draft)
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDecision("APPROVED")}
                      disabled={busy}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" /> Approve Model for Deploy &amp; Publish
                    </button>
                  </div>
                </>
              )}
            </div>
          )}

          {status === "APPROVED" && (
            <div className="rounded-xl border border-emerald-500/40 bg-emerald-950/25 p-4 space-y-3">
              <div className="flex items-center justify-between">
                <div className="font-semibold text-emerald-300 flex items-center gap-1.5">
                  <CheckCircle2 className="h-4 w-4" />
                  Model Approved — Ready for Databricks Dev Deploy, CI/CD &amp; Business Portal
                </div>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                <div className="flex items-center gap-3 text-[11px] text-emerald-200/80">
                  <span className="inline-flex items-center gap-1">
                    <Rocket className="h-3.5 w-3.5" /> Databricks Deploy Unlocked
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <ExternalLink className="h-3.5 w-3.5" /> Business Portal Published
                  </span>
                </div>
                <button
                  type="button"
                  onClick={handleReopenDraft}
                  disabled={busy}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-[11px] font-medium text-slate-200 hover:border-amber-400"
                >
                  <RotateCcw className="h-3.5 w-3.5" /> Create New Draft Revision
                </button>
              </div>
            </div>
          )}

          {feedback && (
            <div
              className={`rounded-lg border p-3 text-xs ${
                feedback.type === "ok"
                  ? "border-emerald-500/40 bg-emerald-950/35 text-emerald-200"
                  : "border-rose-500/40 bg-rose-950/35 text-rose-200"
              }`}
            >
              {feedback.text}
            </div>
          )}

          {/* Review Audit Trail */}
          {data?.reviews?.length > 0 && (
            <div className="space-y-2">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Review &amp; Approval Audit Trail
              </div>
              <div className="space-y-1.5">
                {data.reviews.map((r: any) => (
                  <div
                    key={r.id}
                    className="rounded-lg border border-slate-800 bg-slate-900/50 px-3 py-2 flex items-start justify-between gap-2"
                  >
                    <div>
                      <span
                        className={`font-bold mr-2 ${
                          r.action === "APPROVED"
                            ? "text-emerald-400"
                            : r.action === "CHANGES_REQUESTED"
                            ? "text-rose-400"
                            : "text-sky-300"
                        }`}
                      >
                        {r.action}
                      </span>
                      <span className="font-semibold text-white">{r.actor_name}</span>
                      <span className="text-slate-500 ml-1">({r.actor_role})</span>
                      {r.comment && (
                        <div className="text-slate-300 mt-0.5 italic">&quot;{r.comment}&quot;</div>
                      )}
                    </div>
                    <span className="text-[10px] text-slate-500 shrink-0">
                      {new Date(r.created_at).toLocaleString()}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        <div className="flex justify-end border-t border-slate-800 px-6 py-3 bg-slate-950/60">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-700 px-4 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
