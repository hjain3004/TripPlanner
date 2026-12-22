"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { RequireSession } from "@/components/product/auth/require-session";
import { SiteHeader } from "@/components/product/site-header";
import {
  InterviewPanel,
  ReviewTripBrief,
  controlFromServer,
  type AnswerValue,
  type InterviewQuestion,
} from "@/components/product/conversational";
import {
  amendSessionPlanningSessionsSessionIdAmendPost,
  answerSessionPlanningSessionsSessionIdAnswersPost,
  approveProfileUpdatePlanningSessionsSessionIdProfileUpdatesProposalIdApprovePost,
  backSessionPlanningSessionsSessionIdBackPost,
  confirmSessionPlanningSessionsSessionIdConfirmPost,
  createSessionPlanningSessionsPost,
  readSessionPlanningSessionsSessionIdGet,
  type AnswerRequest,
  type SessionOut,
} from "@/lib/api";
import { interpretSessionPlanningSessionsSessionIdInterpretPost } from "@/lib/api/generated/sdk.gen";
import { payloadForValue, supportsInterpretation, valueFromPayload } from "@/components/product/conversational/answer-payload";
import { AssistanceStatus, ContradictionReview, InterpretationControl } from "@/components/product/conversational/interview-assistance";
import { presentBrief } from "@/components/product/conversational/brief-presentation";
import { tripProblem } from "@/components/product/conversational/trip-essentials-control";
import { apiClient, csrfHeaders } from "@/lib/api/client-config";
import { usePlanOptions } from "@/lib/plan/use-plan-options";

function hasPendingAssistance(session: SessionOut | null | undefined): boolean {
  return session?.status === "awaiting_assistant" || session?.assistance_pending === true;
}
function valueForAnswer(session: SessionOut, questionId: string): AnswerValue {
  const answer = session.answers[questionId as keyof typeof session.answers];
  if (!answer || answer.delegated || !answer.payload) return answer?.delegated ? "no_preference" : null;
  const definition = (session.question_catalog ?? []).find((item) => item.id === questionId);
  return definition ? valueFromPayload(definition, answer.payload) : null;
}

function questionView(session: SessionOut, value: AnswerValue): InterviewQuestion | null {
  const current = session.current_question;
  if (!current) return null;
  return {
    id: current.id,
    title: current.prompt,
    description: current.required ? undefined : "Optional — skip it and let TripPlanner choose.",
    step: session.progress.completed + 1,
    totalSteps: session.progress.maximum_total,
    required: current.required,
    canSkip: current.allow_delegate,
    control: controlFromServer(current.control),
    answer: { value, source: session.answers[current.id]?.delegated ? "delegated" : "trip" },
  };
}

function Consultation() {
  const router = useRouter();
  const options = usePlanOptions();
  const [session, setSession] = useState<SessionOut | null>(null);
  const [value, setValue] = useState<AnswerValue>(null);
  const [draftPayload, setDraftPayload] = useState<AnswerRequest["payload"]>(null);
  const mutationInFlight = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [amendId, setAmendId] = useState<string | null>(null);
  const [assistancePollError, setAssistancePollError] = useState(false);
  const [resumeAttempt, setResumeAttempt] = useState(0);

  const hydrate = useCallback((next: SessionOut, answerId?: string) => {
    setSession(next);
    const id = answerId ?? next.current_question?.id;
    setValue(id ? valueForAnswer(next, id) : null);
    setDraftPayload(id ? next.answers[id as keyof typeof next.answers]?.payload ?? null : null);
  }, []);
  const load = useCallback(async (id?: string, answerId?: string) => {
    const result = id ? await readSessionPlanningSessionsSessionIdGet({ client: apiClient, path: { session_id: id } }) : await createSessionPlanningSessionsPost({ client: apiClient, headers: csrfHeaders() });
    if (result.error || !result.data) throw new Error(result.response?.status === 401 ? "Your sign-in has expired. Sign in again to continue." : result.response?.status === 404 ? "These answers are no longer here. Start again from Plan a trip." : "We could not load your answers. Reload the page to try again.");
    hydrate(result.data, answerId);
    if (!id && typeof window !== "undefined") window.history.replaceState(null, "", `/plan/conversation?session=${result.data.id}`);
  }, [hydrate]);
  useEffect(() => { void Promise.resolve().then(() => load(typeof window === "undefined" ? undefined : new URLSearchParams(window.location.search).get("session") ?? undefined)).catch((cause: unknown) => setError(cause instanceof Error ? cause.message : "We could not load your answers. Reload the page to try again.")); }, [load]);
  const question = useMemo(() => session ? questionView(session, value) : null, [session, value]);
  const awaitingAssistance = hasPendingAssistance(session);
  const assistanceSessionId = session?.id;
  useEffect(() => {
    if (!assistanceSessionId || !awaitingAssistance) return;
    let active = true;
    let timer: number | undefined;
    const poll = async () => {
      try {
        const result = await readSessionPlanningSessionsSessionIdGet({ client: apiClient, path: { session_id: assistanceSessionId } });
        if (!active) return;
        if (result.error || !result.data) throw new Error("resume");
        setAssistancePollError(false);
        // Only hydrate once assistance finishes, so repeated reads do not
        // overwrite any locally edited controls or remount a live region.
        if (!hasPendingAssistance(result.data)) {
          hydrate(result.data, amendId ?? undefined);
          return;
        }
      } catch {
        if (active) setAssistancePollError(true);
      }
      if (active) timer = window.setTimeout(() => void poll(), 1500);
    };
    timer = window.setTimeout(() => void poll(), 1500);
    return () => { active = false; window.clearTimeout(timer); };
  }, [assistanceSessionId, awaitingAssistance, hydrate, resumeAttempt, amendId]);
  const amendQuestion = useMemo(() => {
    if (!session || !amendId) return null;
    const definition = (session.question_catalog ?? []).find((item) => item.id === amendId);
    if (!definition) return null;
    return { id: definition.id, title: definition.prompt, description: undefined, step: 1, totalSteps: 1, required: definition.required, canSkip: false, control: controlFromServer(definition.control), answer: { value, source: "trip" as const } };
  }, [session, amendId, value]);
  // A synchronous guard covers double clicks before React has rendered busy.
  const mutate = async (action: () => Promise<void>, failureMessage: string) => {
    if (mutationInFlight.current || awaitingAssistance) return;
    mutationInFlight.current = true;
    setBusy(true);
    setError("");
    try {
      await action();
    } catch {
      setError(failureMessage);
    } finally {
      mutationInFlight.current = false;
      setBusy(false);
    }
  };

  // An incomplete or impossible trip is explained next to the fields and cannot be sent.
  const answerable = (questionId: string | undefined) => {
    if (value === null || value === "") return false;
    if (questionId !== "trip_essentials") return true;
    return options.data !== undefined && typeof value === "object" && !Array.isArray(value) && tripProblem(value, options.data) === null;
  };

  const submit = async (delegated = false) => {
    if (!session || !question) return;
    await mutate(async () => {
      const delegate = delegated || (value === "no_preference" && !draftPayload);
      const body: AnswerRequest = {
        question_id: question.id as AnswerRequest["question_id"],
        expected_version: session.version,
        delegated: delegate,
        payload: delegate ? null : payloadForValue(question.id, value, draftPayload),
        client_event_id: crypto.randomUUID(),
      };
      const result = await answerSessionPlanningSessionsSessionIdAnswersPost({ client: apiClient, path: { session_id: session.id }, body, headers: csrfHeaders() });
      if (result.error || !result.data) throw new Error("answer");
      hydrate(result.data);
    }, "That answer could not be saved. Reload the page and try again.");
  };
  const goBack = async () => {
    if (!session) return;
    await mutate(async () => {
      const result = await backSessionPlanningSessionsSessionIdBackPost({ client: apiClient, path: { session_id: session.id }, body: { expected_version: session.version, client_event_id: crypto.randomUUID() }, headers: csrfHeaders() });
      if (result.error || !result.data) throw new Error("back");
      hydrate(result.data);
    }, "We could not go back. Reload the page and try again.");
  };
  const openAmendment = (id: string) => {
    if (!session || busy || awaitingAssistance) return;
    setError("");
    setAmendId(id);
    setValue(valueForAnswer(session, id));
    setDraftPayload(session.answers[id as keyof typeof session.answers]?.payload ?? null);
  };
  const amend = async () => {
    if (!session || !amendId) return;
    await mutate(async () => {
      const delegated = value === "no_preference" && !draftPayload;
      const result = await amendSessionPlanningSessionsSessionIdAmendPost({
        client: apiClient, path: { session_id: session.id },
        body: { question_id: amendId as AnswerRequest["question_id"], expected_version: session.version, delegated, payload: delegated ? null : payloadForValue(amendId, value, draftPayload), client_event_id: crypto.randomUUID() },
        headers: csrfHeaders(),
      });
      if (result.error || !result.data) throw new Error("amend");
      setAmendId(null);
      hydrate(result.data);
    }, "That change could not be saved. Your earlier answer is unchanged.");
  };
  const confirm = async () => {
    if (!session?.brief || (session.contradictions ?? []).length > 0) return;
    const brief = session.brief;
    await mutate(async () => {
      const result = await confirmSessionPlanningSessionsSessionIdConfirmPost({ client: apiClient, path: { session_id: session.id }, body: { expected_version: session.version, brief, client_event_id: crypto.randomUUID() }, headers: csrfHeaders() });
      if (result.error || !result.data) {
        try { await load(session.id); } catch { /* retain the confirmation error */ }
        throw new Error("confirm");
      }
      hydrate(result.data);
      router.push(`/plan?session=${encodeURIComponent(session.id)}`);
    }, "Planning did not start. Your answers are safe. Try again.");
  };
  const approve = async (proposalId: string) => {
    if (!session) return;
    await mutate(async () => {
      const result = await approveProfileUpdatePlanningSessionsSessionIdProfileUpdatesProposalIdApprovePost({ client: apiClient, path: { session_id: session.id, proposal_id: proposalId }, body: { expected_version: session.version }, headers: csrfHeaders() });
      if (result.error || !result.data) throw new Error("approve");
      hydrate(result.data);
    }, "That profile suggestion could not be saved.");
  };
  const interpret = async (text: string, questionId: string) => {
    if (!session) return;
    await mutate(async () => {
      const result = await interpretSessionPlanningSessionsSessionIdInterpretPost({
        client: apiClient, path: { session_id: session.id },
        body: { question_id: questionId as AnswerRequest["question_id"], expected_version: session.version, text, client_event_id: crypto.randomUUID() },
        headers: csrfHeaders(),
      });
      if (result.error || !result.data) {
        // The server may have reserved a call before interruption. Read its
        // persisted diagnostics/budget before allowing another request.
        try { await load(session.id, amendId ?? undefined); } catch { /* keep typed controls available */ }
        throw new Error("interpret");
      }
      if ((amendId && result.data.status === "reviewing") || result.data.current_question?.id === questionId) {
        // A proposal changes session metadata, not the user's typed draft.
        setSession(result.data);
      } else {
        hydrate(result.data, amendId ?? undefined);
      }
    }, "Interpretation could not be completed. Use the answer controls, or reload to check your session.");
  };
  const useCandidate = () => {
    const pending = session?.pending_answer;
    const definition = amendId ? session?.question_catalog?.find((item) => item.id === amendId) : session?.current_question;
    if (!definition || pending?.question_id !== definition.id || busy || awaitingAssistance) return;
    setDraftPayload(pending.payload);
    setValue(valueFromPayload(definition, pending.payload));
  };

  const changeValue = (next: AnswerValue) => {
    if (awaitingAssistance) return;
    setValue(next);
    if (next === "no_preference") setDraftPayload(null);
  };

  const inReview = session?.status === "reviewing" || session?.status === "planning" || session?.status === "failed";
  const hasContradictions = Boolean(session?.contradictions?.length);
  return (
    <>
        {error ? <p role="alert" className="mb-5 border-2 border-warning bg-accent-2 px-4 py-3">{error}</p> : null}
        {session ? <AssistanceStatus session={session} pending={awaitingAssistance} /> : null}
        {awaitingAssistance ? <section className="mx-auto mb-6 max-w-3xl space-y-3 border-2 border-border bg-accent-2 p-5" aria-label="Assistance in progress">
          <p role="status" className="text-sm text-text">Your interview assistance is in progress. This consultation will resume automatically when it finishes.</p>
          {assistancePollError ? <div className="space-y-3"><p role="alert" className="text-sm text-text">We could not check assistance progress. Your saved answers are safe; we will keep trying.</p><button type="button" className="min-h-[44px] rounded-md border-2 border-border px-4 py-2 font-semibold text-text" onClick={() => setResumeAttempt((attempt) => attempt + 1)}>Check progress again</button></div> : null}
        </section> : null}
        {session && !amendId ? <ContradictionReview session={session} busy={busy || awaitingAssistance} onAmend={openAmendment} /> : null}
        {session?.status === "reviewing" && session.pending_answer && !amendId ? <section className="mx-auto mb-6 max-w-3xl space-y-3 border-2 border-border bg-accent-2 p-5" aria-label="Pending answer suggestion">
          <p className="text-sm text-text">A suggested answer is waiting for your review. It has not changed your trip brief.</p>
          <button type="button" className="min-h-[44px] rounded-md border-2 border-border px-4 py-2 font-semibold text-text" disabled={busy || awaitingAssistance} onClick={() => openAmendment(session.pending_answer!.question_id)}>Review suggested answer</button>
        </section> : null}
        {session && amendId && amendQuestion ? (
          <InterviewPanel question={amendQuestion} value={value} onChange={changeValue} onContinue={() => void amend()} continueLabel="Save answer" onBack={() => { setAmendId(null); hydrate(session); }} canGoBack onReview={() => { setAmendId(null); hydrate(session); }} canContinue={answerable(amendQuestion.id)} isSubmitting={busy} actionsDisabled={awaitingAssistance} controlsDisabled={awaitingAssistance} assistance={supportsInterpretation(amendQuestion.id) ? <InterpretationControl key={amendQuestion.id} session={session} questionId={amendQuestion.id} busy={busy || awaitingAssistance} onInterpret={(text) => void interpret(text, amendQuestion.id)} onUseCandidate={useCandidate} /> : undefined} />
        ) : session && inReview && !amendId ? (
          session.status === "planning" ? (
            <section className="mx-auto max-w-3xl space-y-5 py-12">
              <h1 className="text-[24px] font-semibold text-text">You already confirmed this trip</h1>
              <p className="text-[16px] text-text">Open the plan to see it, or to follow it while it is being made.</p>
              <Link href={`/plan?session=${encodeURIComponent(session.id)}`} className="inline-flex min-h-12 items-center border-2 border-border bg-primary px-5 font-semibold text-text-on-primary">Open your plan</Link>
            </section>
          ) : (
            <ReviewTripBrief brief={presentBrief(session, options.data)} wallet={session.wallet} cardNames={Object.fromEntries((options.data?.cards ?? []).map((card) => [card.card_id, `${card.issuer.replace(/ (Bank|Card)$/, "")} ${card.display_name}`]))} actionsDisabled={awaitingAssistance} isReady={!awaitingAssistance && !hasContradictions && (session.status === "reviewing" || session.status === "failed")} readinessMessage={awaitingAssistance ? "We are still checking your answers." : hasContradictions ? "Two of your answers disagree. Change one of them first." : session.status === "failed" ? (session.planning_error ?? "Planning did not start. Check your answers and try again.") : "Check your answers, then start planning."} onAmend={openAmendment} onApproveProfileChange={(id) => void approve(id)} onConfirm={() => void confirm()} confirming={busy} />
          )
        ) : session && question ? (
          <InterviewPanel question={question} value={value} onChange={changeValue} onContinue={() => void submit()} onBack={() => void goBack()} canGoBack={session.progress.completed > 0} onSkip={question.canSkip ? () => void submit(true) : undefined} onReview={() => setError("Finish the required questions before review.")} canContinue={!busy && answerable(question.id)} isSubmitting={busy} actionsDisabled={awaitingAssistance} controlsDisabled={awaitingAssistance} assistance={supportsInterpretation(question.id) ? <InterpretationControl key={question.id} session={session} questionId={question.id} busy={busy || awaitingAssistance} onInterpret={(text) => void interpret(text, question.id)} onUseCandidate={useCandidate} /> : undefined} />
        ) : awaitingAssistance || error ? null : <p className="py-20 text-center text-text-muted">Loading your questions…</p>}
    </>
  );
}

export default function ConversationalPlanPage() {
  return (
    <div className="min-h-screen bg-bg font-ui text-text">
      <SiteHeader />
      <div className="mx-auto w-full max-w-[1180px] bg-surface px-[62px] py-12 shadow-3 max-[650px]:px-[22px] max-[650px]:py-8">
        <nav aria-label="Breadcrumb" className="mb-7 text-[11px] font-mono uppercase tracking-[.08em] text-text-muted">
          <Link href="/" className="underline">TripPlanner</Link><span className="mx-2" aria-hidden="true">/</span><span>Plan a trip</span>
        </nav>
        <RequireSession next="/plan/conversation" reason="The guided interview saves your answers as you go, uses the cards in your wallet, and lets you pick up where you left off.">
          <Consultation />
        </RequireSession>
      </div>
    </div>
  );
}
