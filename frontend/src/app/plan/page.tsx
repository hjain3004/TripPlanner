"use client";

import { useRef, useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Alert } from "@/components/ui/alert";
import { PollingView } from "@/components/product/plan/plan-progress";
import { ResultsView } from "@/components/product/plan/plan-results";
import {
  STEPS,
  StepPreferences,
  StepReview,
  StepSubmit,
  StepTripBasics,
  StepWallet,
  stepHeading,
} from "@/components/product/plan/plan-wizard-steps";
import { parsePlanJobStatus } from "@/lib/api/schemas";
import { apiClient } from "@/lib/api/client-config";
import { getJobStatusPlanJobIdGet, planPlanPost, sessionJobPlanningSessionsSessionIdJobGet } from "@/lib/api";
import type { PlanJobStatus, TripIntakeRequest } from "@/lib/api";
import { composeRawRequest, parseWallet } from "@/lib/wizard/composeRequest";
import type { WizardData } from "@/lib/wizard/types";
import { EMPTY_WIZARD } from "@/lib/wizard/types";

type PagePhase =
  | "form"
  | "submitting"
  | "polling"
  | "complete"
  | "needs_clarification"
  | "failed"
  | "contract_error"
  | "timeout";

const POLL_INTERVAL = 1500;
const TIMEOUT_MS = 120_000;

export default function PlanPage() {
  const [phase, setPhase] = useState<PagePhase>("form");
  const [currentStep, setCurrentStep] = useState(1);
  const [wizard, setWizard] = useState<WizardData>(EMPTY_WIZARD);
  const [unresolvedList, setUnresolvedList] = useState<string[]>([]);
  const [jobStatus, setJobStatus] = useState<PlanJobStatus | null>(null);
  const [errorMessage, setErrorMessage] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const jobIdRef = useRef<string | null>(null);
  useEffect(() => { if (jobIdRef.current) setJobId(jobIdRef.current); }, []);
  const startTimeRef = useRef(0);
  const pollTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const phaseRef = useRef<PagePhase>("form");

  useEffect(() => {
    const sessionId = typeof window === "undefined" ? null : new URLSearchParams(window.location.search).get("session");
    if (!sessionId) return;
    let active = true;
    const poll = async () => {
      const result = await sessionJobPlanningSessionsSessionIdJobGet({ client: apiClient, path: { session_id: sessionId } });
      if (!active || result.error || !result.data) return;
      const parsed = parsePlanJobStatus(result.data) as PlanJobStatus;
      setJobStatus(parsed);
      if (parsed.status === "complete") { setPhase("complete"); return; }
      if (parsed.status === "needs_clarification") { setUnresolvedList(parsed.unresolved ?? []); setPhase("needs_clarification"); return; }
      if (parsed.status === "failed") { setErrorMessage(parsed.error?.message ?? "Pipeline failed"); setPhase("failed"); return; }
      setPhase("polling");
      pollTimerRef.current = setTimeout(() => void poll(), POLL_INTERVAL);
    };
    void poll();
    return () => { active = false; if (pollTimerRef.current) clearTimeout(pollTimerRef.current); };
  }, []);

  useEffect(() => { phaseRef.current = phase; }, [phase]);

  useEffect(() => {
    headingRef.current?.focus();
  }, [phase, currentStep]);

  useEffect(() => {
    return () => { if (pollTimerRef.current) clearTimeout(pollTimerRef.current); };
  }, []);

  const schedulePoll = () => {
    const jid = jobIdRef.current;
    if (!jid) return;
    const pollFn = async () => {
      if (!jobIdRef.current) return;
      const elapsed = Date.now() - startTimeRef.current;
      if (elapsed >= TIMEOUT_MS) {
        if (phaseRef.current === "polling") setPhase("timeout");
        return;
      }
      try {
        const { data, error } = await getJobStatusPlanJobIdGet({
          client: apiClient, path: { job_id: jobIdRef.current },
        });
        if (error) throw new Error("Poll request failed");
        const parsed = parsePlanJobStatus(data) as PlanJobStatus;
        setJobStatus(parsed);
        if (parsed.status === "complete") { setPhase("complete"); return; }
        if (parsed.status === "needs_clarification") {
          setPhase("needs_clarification");
          if (parsed.unresolved) setUnresolvedList(parsed.unresolved);
          return;
        }
        if (parsed.status === "failed") {
          setPhase("failed");
          setErrorMessage(parsed.error?.message ?? "Pipeline failed");
          return;
        }
        schedulePoll();
      } catch {
        setPhase("failed");
        setErrorMessage("Failed to check plan status");
      }
    };
    pollTimerRef.current = setTimeout(pollFn, POLL_INTERVAL);
  };

  const submitMutation = useMutation({
    mutationFn: async (body: TripIntakeRequest) => {
      const { data, error } = await planPlanPost({ client: apiClient, body });
      if (error) throw new Error("Submission failed");
      return data;
    },
    onSuccess: (data) => {
      const jid = data?.job_id;
      if (!jid) { setPhase("failed"); setErrorMessage("No job_id in response"); return; }
      jobIdRef.current = jid;
      startTimeRef.current = Date.now();
      setPhase("polling");
      schedulePoll();
    },
    onError: () => { setPhase("failed"); setErrorMessage("Failed to submit plan request"); },
  });

  const handleSubmit = () => {
    const raw = wizard.editedRawRequest ?? composeRawRequest(wizard);
    if (!raw.trim()) return;
    setPhase("submitting");
    const wallet = parseWallet(wizard);
    submitMutation.mutate({ raw_request: raw, wallet });
  };

  const handleRetry = () => {
    setPhase("form");
    setCurrentStep(unresolvedList.length > 0 ? 4 : 1);
    setJobStatus(null);
    setErrorMessage("");
    setUnresolvedList([]);
    jobIdRef.current = null;
  };

  // ── Step renderers ──────────────────────────────────────────

  const update = (patch: Partial<WizardData>) => setWizard((prev) => ({ ...prev, ...patch }));

  const stepContent = () => {
    switch (currentStep) {
      case 1: return <StepTripBasics wizard={wizard} update={update} />;
      case 2: return <StepWallet wizard={wizard} update={update} />;
      case 3: return <StepPreferences wizard={wizard} update={update} />;
      case 4: return <StepReview wizard={wizard} update={update} composeRawRequest={composeRawRequest} unresolvedList={unresolvedList} />;
      case 5: return <StepSubmit wizard={wizard} composeRawRequest={composeRawRequest} />;
    }
  };

  const canAdvance = () => {
    switch (currentStep) {
      case 1: return wizard.origin.trim().length > 0 && wizard.destination.trim().length > 0 && wizard.startDate.trim().length > 0;
      case 4: return true;
      case 5: {
        const raw = wizard.editedRawRequest ?? composeRawRequest(wizard);
        return raw.trim().length > 0;
      }
      default: return true;
    }
  };

  // ── Render ──────────────────────────────────────────────────

  if (phase === "form" || phase === "submitting") {
    return (
      <div className="min-h-screen bg-bg font-ui text-text">
        <div className="mx-auto max-w-lg px-6 py-12">
          {/* Step indicator */}
          <nav aria-label="Wizard steps" className="flex items-center gap-1 mb-8 text-xs font-medium">
            {STEPS.map((s) => (
              <span key={s.num} className="flex items-center gap-1">
                <span
                  className={`flex size-6 items-center justify-center rounded-full text-xs ${
                    s.num === currentStep
                      ? "bg-primary text-text-on-primary"
                      : s.num < currentStep
                      ? /* token-lint-disable-next-line no-dead-classes -- arbitrary opacity compiles to direct CSS */
                        "bg-primary/20 text-text"
                      : "bg-accent-2 text-text-muted"
                  }`}
                >
                  {s.num < currentStep ? "✓" : s.num}
                </span>
                <span className={`hidden sm:inline ${s.num === currentStep ? "text-text" : "text-text"}`}>
                  {s.label}
                </span>
                {s.num < STEPS.length && <span className="w-4 h-px bg-border mx-1" />}
              </span>
            ))}
          </nav>

          <h1 ref={headingRef} tabIndex={-1} className="font-display display-hero text-h1 mb-6 outline-none">
            {stepHeading(currentStep, unresolvedList)}
          </h1>

          <div role="region" aria-label={`Step ${currentStep}`} aria-live="polite">
            {stepContent()}
          </div>

          <div className="flex items-center justify-between mt-8">
            <div>
              {currentStep > 1 && currentStep <= 5 && (
                <Button variant="outline" onClick={() => setCurrentStep((s) => s - 1)}>
                  Back
                </Button>
              )}
            </div>
            {currentStep < 5 ? (
              <Button onClick={() => setCurrentStep((s) => s + 1)} disabled={!canAdvance()}>
                Next
              </Button>
            ) : (
              <Button onClick={handleSubmit} disabled={!canAdvance() || phase === "submitting"}>
                {phase === "submitting" ? "Submitting..." : "Generate plan"}
              </Button>
            )}
          </div>
        </div>
      </div>
    );
  }

  // ── Post-submit states ──────────────────────────────────────

  if (phase === "polling") {
    return (
      <PollingView
        jobStatus={jobStatus}
        headingRef={headingRef}
        destination={wizard.destination || "Singapore"}
         jobId={jobId || "loading"}
      />
    );
  }

  if (phase === "complete" && jobStatus?.report) {
    return <ResultsView report={jobStatus.report} onRetry={handleRetry} />;
  }

  if (phase === "needs_clarification") {
    return (
      <div className="min-h-screen bg-bg font-ui text-text">
        <div className="mx-auto max-w-lg px-6 py-16">
          <h1 ref={headingRef} tabIndex={-1} className="font-display display-hero text-h1 mb-4 outline-none" role="alert">A few details needed</h1>
          <ul className="space-y-2 text-sm mb-8">
            {unresolvedList.map((q, i) => (
              <li key={i} className="flex items-start gap-2"><span className="text-savings-text shrink-0 mt-0.5">&rarr;</span><span>{q}</span></li>
            ))}
          </ul>
          <Button onClick={() => { setPhase("form"); setCurrentStep(4); }}>Return to review</Button>
        </div>
      </div>
    );
  }

  if (phase === "failed" || phase === "contract_error" || phase === "timeout") {
    const m = phase === "failed"
      ? { title: "Something went wrong", msg: errorMessage || "The plan could not be completed." }
      : phase === "contract_error"
      ? { title: "Version mismatch", msg: "The API response does not match the expected format. This may happen after an update." }
      : { title: "Taking longer than expected", msg: "The plan is still being generated. You can wait or try again." };
    return (
      <div className="min-h-screen bg-bg font-ui text-text">
        <div className="mx-auto max-w-lg px-6 py-16">
          <Alert>
            <h2 ref={headingRef} tabIndex={-1} className="font-medium outline-none" role="alert">{m.title}</h2>
            <p className="text-sm mt-1">{m.msg}</p>
            {phase === "contract_error" && jobStatus?.job_id && <p className="text-xs text-text-muted mt-2">Reference: {jobStatus.job_id}</p>}
            {phase === "timeout" && jobStatus?.report?.trace_id && <p className="text-xs text-text-muted mt-2">Reference: {jobStatus.report.trace_id}</p>}
          </Alert>
          <div className="mt-6 flex gap-3">
            <Button onClick={handleRetry}>Try again</Button>
            {phase === "timeout" && <Button variant="outline" onClick={schedulePoll}>Check again</Button>}
          </div>
        </div>
      </div>
    );
  }

  return null;
}
