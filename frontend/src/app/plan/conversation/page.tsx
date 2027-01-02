"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { RequireSession } from "@/components/product/auth/require-session";
import { AppFrame } from "@/components/product/app-frame";
import { PageCover } from "@/components/product/city-cover";
import { PlanFrame } from "@/components/product/plan/plan-frame";
import { TripSoFar } from "@/components/product/plan/trip-so-far";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  InterviewPanel,
  ReviewTripBrief,
  controlFromServer,
  type AnswerValue,
  type InterviewQuestion,
  type StructuredAnswerValue,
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
import { needsInterpretation, payloadForValue, valueFromPayload } from "@/components/product/conversational/answer-payload";
import { answerProblem, keepAnswers, startingAnswer, travelersGiven } from "@/components/product/conversational/kept-answers";
import { AssistanceStatus, ContradictionReview, InterpretationControl } from "@/components/product/conversational/interview-assistance";
import { presentBrief } from "@/components/product/conversational/brief-presentation";
import { basicsFromAnswer, tripProblem } from "@/components/product/conversational/trip-essentials-control";
import { apiClient, csrfHeaders } from "@/lib/api/client-config";
import { unwrap } from "@/lib/api/failure";
import { useSession } from "@/lib/auth/use-session";
import { usePlanOptions } from "@/lib/plan/use-plan-options";

function hasPendingAssistance(session: SessionOut | null | undefined): boolean {
  return session?.status === "awaiting_assistant" || session?.assistance_pending === true;
}
function valueForAnswer(session: SessionOut, questionId: string): AnswerValue {
  const answer = session.answers[questionId as keyof typeof session.answers];
  if (!answer || answer.delegated || !answer.payload) return answer?.delegated ? "no_preference" : startingAnswer(questionId);
  const definition = (session.question_catalog ?? []).find((item) => item.id === questionId);
  return definition ? valueFromPayload(definition, answer.payload) : null;
}

function questionView(session: SessionOut, value: AnswerValue): InterviewQuestion | null {
  const current = session.current_question;
  if (!current) return null;
  return {
    id: current.id,
    title: current.prompt,
    description: current.required ? undefined : "Optional — skip it and let Cardinerary choose.",
    step: session.progress.completed + 1,
    totalSteps: session.progress.maximum_total,
    required: current.required,
    canSkip: current.allow_delegate,
    control: controlFromServer(current.control, travelersGiven(session.answers.trip_essentials?.payload)),
    answer: { value, source: session.answers[current.id]?.delegated ? "delegated" : "trip" },
  };
}

function Consultation() {
  const router = useRouter();
  const [session, setSession] = useState<SessionOut | null>(null);
  const asked = session?.answers.trip_essentials?.payload as { origin?: string | null; destination?: string | null } | null | undefined;
  const options = usePlanOptions([asked?.origin, asked?.destination]);
  const [value, setValue] = useState<AnswerValue>(null);
  const [draftPayload, setDraftPayload] = useState<AnswerRequest["payload"]>(null);
  const mutationInFlight = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [amendId, setAmendId] = useState<string | null>(null);
  const [assistancePollError, setAssistancePollError] = useState(false);
  const [resumeAttempt, setResumeAttempt] = useState(0);

  const kept = useRef<SessionOut["answers"]>({});
  const hydrate = useCallback((next: SessionOut, answerId?: string) => {
    setSession(next);
    const id = answerId ?? next.current_question?.id;
    const answers = keepAnswers(kept.current, next.answers);
    kept.current = answers;
    setValue(id ? valueForAnswer({ ...next, answers }, id) : null);
    setDraftPayload(id ? answers[id as keyof typeof answers]?.payload ?? null : null);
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
    } catch (cause) {
      setError(answerProblem(cause, failureMessage));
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
      hydrate(unwrap(result));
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
      const changed = unwrap(result);
      setAmendId(null);
      hydrate(changed);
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
  const essentials = session?.answers["trip_essentials" as keyof typeof session.answers]?.payload;
  const answeringTrip = (amendId ?? question?.id) === "trip_essentials" && value !== null && typeof value === "object" && !Array.isArray(value);
  const trip = basicsFromAnswer((answeringTrip ? value : essentials ?? {}) as StructuredAnswerValue);
  const brief = session && inReview && !amendId && session.status !== "planning" ? presentBrief(session, options.data) : null;
  const body = (
    <>
        {error ? <p role="alert" className="mb-6 rounded-lg border border-warning/50 bg-warning/10 px-5 py-4 text-[15px]">{error}</p> : null}
        {session ? <AssistanceStatus session={session} pending={awaitingAssistance} /> : null}
        {awaitingAssistance ? <section className="mb-8 space-y-3 rounded-lg bg-accent-2 p-5" aria-label="Assistance in progress">
          <p role="status" className="text-[15px] leading-[1.6] text-text">Your interview assistance is in progress. This consultation will resume automatically when it finishes.</p>
          {assistancePollError ? <div className="space-y-3"><p role="alert" className="text-[15px] leading-[1.6] text-text">We could not check assistance progress. Your saved answers are safe; we will keep trying.</p><Button type="button" variant="outline" onClick={() => setResumeAttempt((attempt) => attempt + 1)}>Check progress again</Button></div> : null}
        </section> : null}
        {session && !amendId ? <ContradictionReview session={session} busy={busy || awaitingAssistance} onAmend={openAmendment} /> : null}
        {session?.status === "reviewing" && session.pending_answer && !amendId ? <section className="mb-8 space-y-3 rounded-lg bg-accent-2 p-5" aria-label="Pending answer suggestion">
          <p className="text-[15px] leading-[1.6] text-text">A suggested answer is waiting for your review. It has not changed your trip brief.</p>
          <Button type="button" variant="outline" disabled={busy || awaitingAssistance} onClick={() => openAmendment(session.pending_answer!.question_id)}>Review suggested answer</Button>
        </section> : null}
        {session && amendId && amendQuestion ? (
          <InterviewPanel question={amendQuestion} value={value} onChange={changeValue} onContinue={() => void amend()} continueLabel="Save answer" onBack={() => { setAmendId(null); hydrate(session); }} canGoBack onReview={() => { setAmendId(null); hydrate(session); }} canContinue={answerable(amendQuestion.id)} isSubmitting={busy} actionsDisabled={awaitingAssistance} controlsDisabled={awaitingAssistance} assistance={needsInterpretation(amendQuestion.id, amendQuestion.control.kind) ? <InterpretationControl key={amendQuestion.id} session={session} questionId={amendQuestion.id} busy={busy || awaitingAssistance} onInterpret={(text) => void interpret(text, amendQuestion.id)} onUseCandidate={useCandidate} /> : undefined} />
        ) : session && inReview && !amendId ? (
          session.status === "planning" ? (
            <section>
              <h1 className="max-w-[18ch] font-display display-hero text-h1 leading-[1.08] text-text">You already confirmed this trip</h1>
              <p className="mt-3 max-w-[52ch] text-[17px] leading-[1.6] text-text-muted">Open the plan to see it, or to follow it while it is being made.</p>
              <Button asChild size="lg" className="mt-7"><Link href={`/plan?session=${encodeURIComponent(session.id)}`}>Open your plan</Link></Button>
            </section>
          ) : (
            <ReviewTripBrief brief={brief ?? presentBrief(session, options.data)} wallet={session.wallet} cardNames={Object.fromEntries((options.data?.cards ?? []).map((card) => [card.card_id, `${card.issuer.replace(/ (Bank|Card)$/, "")} ${card.display_name}`]))} actionsDisabled={awaitingAssistance} isReady={!awaitingAssistance && !hasContradictions && (session.status === "reviewing" || session.status === "failed")} readinessMessage={awaitingAssistance ? "We are still checking your answers." : hasContradictions ? "Two of your answers disagree. Change one of them first." : session.status === "failed" ? (session.planning_error ?? "Planning did not start. Check your answers and try again.") : "Check your answers, then start planning."} onAmend={openAmendment} onApproveProfileChange={(id) => void approve(id)} onConfirm={() => void confirm()} confirming={busy} />
          )
        ) : session && question ? (
          <InterviewPanel question={question} value={value} onChange={changeValue} onContinue={() => void submit()} onBack={() => void goBack()} canGoBack={session.progress.completed > 0} onSkip={question.canSkip ? () => void submit(true) : undefined} onReview={() => setError("Finish the required questions before review.")} canContinue={!busy && answerable(question.id)} isSubmitting={busy} actionsDisabled={awaitingAssistance} controlsDisabled={awaitingAssistance} assistance={needsInterpretation(question.id, question.control.kind) ? <InterpretationControl key={question.id} session={session} questionId={question.id} busy={busy || awaitingAssistance} onInterpret={(text) => void interpret(text, question.id)} onUseCandidate={useCandidate} /> : undefined} />
        ) : awaitingAssistance || error ? null : <div role="status" aria-label="Loading your questions" className="space-y-5"><Skeleton className="h-1 w-full" /><Skeleton className="h-12 w-3/4" /><Skeleton className="h-64 w-full" /></div>}
    </>
  );
  if (brief) {
    return (
      <AppFrame cover={<PageCover place={trip.destination} title={brief.title ?? "Check your trip"} titleProps={{ id: "trip-brief-heading" }} intro={brief.subtitle} />}>
        {body}
      </AppFrame>
    );
  }
  return <PlanFrame place={trip.destination} aside={<TripSoFar wizard={trip} />}>{body}</PlanFrame>;
}

export default function ConversationalPlanPage() {
  const { status } = useSession();
  if (status === "signed-in") return <Consultation />;
  return (
    <PlanFrame>
      <h1 className="mb-8 font-display display-hero text-h1 leading-[1.08] text-text">Plan a trip</h1>
      <RequireSession next="/plan/conversation" reason="The guided interview saves your answers as you go, uses the cards in your wallet, and lets you pick up where you left off.">
        {null}
      </RequireSession>
    </PlanFrame>
  );
}
