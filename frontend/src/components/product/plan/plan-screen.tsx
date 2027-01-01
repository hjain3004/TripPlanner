"use client";

import { useDeferredValue, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Turn } from "@/components/product/page-transition";
import { PlanFrame } from "@/components/product/plan/plan-frame";
import { PollingView } from "@/components/product/plan/plan-progress";
import { ResultsView } from "@/components/product/plan/plan-results";
import { PlanStart } from "@/components/product/plan/plan-start";
import { planFromWords, requestFor } from "@/lib/plan/described-trip";
import { DescribeTrip } from "@/components/product/plan/describe-trip";
import { PlanStopped, type StoppedAction } from "@/components/product/plan/plan-stopped";
import { QuickForm } from "@/components/product/plan/quick-form";
import { TripSoFar } from "@/components/product/plan/trip-so-far";
import { failureFrom } from "@/lib/api/failure";
import { signInHref } from "@/lib/auth/safe-next";
import { useSession } from "@/lib/auth/use-session";
import { usePlanJob, type PlanSource } from "@/lib/plan/use-plan-job";
import { arriveAt } from "@/lib/ui/arrive";
import { EMPTY_WIZARD, type WizardData } from "@/lib/wizard/types";

/**
 * The address says what is on screen, so a reload or a shared bookmark lands in the same place:
 * `?session=` a signed-in visitor's plan, from the guided questions or the quick form, `?job=` one
 * made without an account, `?quick=1` the quick form.
 * `&to=SIN` fills in the form's destination, `&leaving=DEL` where the trip starts, `&seat=`, `&likes=` and `&spend=` what was chosen on the way.
 */
export function PlanScreen() {
  const router = useRouter();
  const params = useSearchParams();
  const { status, retry } = useSession();
  const [wizard, setWizard] = useState<WizardData>(EMPTY_WIZARD);
  const [questions, setQuestions] = useState<string[]>([]);
  // The plan the form on this page just started, so its answers can be put right in the same form.
  const [started, setStarted] = useState<string | null>(null);
  // Where, when and how many were already answered on the page before.
  const [basicsDone, setBasicsDone] = useState(false);
  const headingRef = useRef<HTMLHeadingElement>(null);

  const session = params.get("session");
  const job = params.get("job");
  const asked = params.get("to");
  const source: PlanSource | null = session ? { kind: "session", id: session } : job ? { kind: "job", id: job } : null;

  if (source) {
    return (
      <PlanJob
        key={`${source.kind}:${source.id}`}
        source={source}
        formFilled={wizard.destination !== "" && started === `/plan?${source.kind}=${encodeURIComponent(source.id)}`}
        destination={wizard.destination}
        onBackToForm={(asked) => { setQuestions(asked); router.push("/plan?quick=1"); }}
      />
    );
  }
  if (status === "loading") {
    return <Turn key="form"><PlanFrame><div role="status" aria-label="Checking your account" className="space-y-4"><Skeleton className="h-10 w-1/2" /><Skeleton className="h-40 w-full" /></div></PlanFrame></Turn>;
  }
  if (status === "signed-in" && params.get("quick") === null) {
    return <Turn key="start"><PlanStart headingRef={headingRef} wizard={wizard} onChange={setWizard} onDone={() => { setBasicsDone(true); router.push("/plan?quick=1"); }} /></Turn>;
  }
  return (
    <Turn key="form">
    <PlanFrame place={wizard.destination || asked || ""} aside={<TripSoFar wizard={wizard} />}>
      {status === "unavailable" ? (
        <div role="alert" className="mb-8 rounded-lg border border-warning/50 bg-warning/10 px-5 py-4 text-[15px]">
          <p>We couldn&rsquo;t check whether you&rsquo;re signed in, so your saved wallet isn&rsquo;t used here and a plan made now can&rsquo;t be saved.</p>
          <Button variant="outline" className="mt-3 min-h-11" onClick={retry}>Try again</Button>
        </div>
      ) : null}
      <div className="mb-10"><DescribeTrip /></div>
      <QuickForm basicsDone={basicsDone && !asked} wizard={wizard} onChange={setWizard} questions={questions} onStarted={(address) => { setQuestions([]); setStarted(address); router.push(address); }} />
    </PlanFrame>
    </Turn>
  );
}

function PlanJob({ source, destination, formFilled, onBackToForm }: {
  source: PlanSource;
  destination: string;
  formFilled: boolean;
  onBackToForm: (questions: string[]) => void;
}) {
  const router = useRouter();
  const plan = usePlanJob(source);
  // Deferred, so that the wait gives way to the plan as one page does to another.
  const job = useDeferredValue(plan.data);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const status = plan.isError ? "unreadable" : job?.status ?? "queued";
  const phase = status === "queued" || status === "running" ? "working" : status;
  useEffect(() => { arriveAt(headingRef.current); }, [phase]);

  const guided = source.kind === "session";
  const again: StoppedAction = guided && !formFilled
    ? { label: "Check your answers", href: `/plan/conversation?session=${encodeURIComponent(source.id)}` }
    : { label: formFilled ? "Change trip details" : "Start again", onClick: () => onBackToForm([]) };

  if (job?.status === "complete" && job.report) {
    return <Turn key="plan"><ResultsView report={job.report} source={source} onReload={async () => (await plan.refetch()).data?.report ?? null} onRetry={() => router.push("/plan")} /></Turn>;
  }
  if (plan.isError) {
    const { status: httpStatus, code, message } = failureFrom(plan.error);
    const retry: StoppedAction = { label: "Try again", onClick: () => void plan.refetch() };
    const stopped = httpStatus === 401 || httpStatus === 403
      ? { title: "Sign in to see this plan", message: "This plan belongs to an account. Sign in with that account to open it.", actions: [{ label: "Sign in", href: signInHref(`/plan?${source.kind}=${source.id}`) }] }
      : httpStatus === 404 && code === "JOB_NOT_STARTED"
        ? { title: "This plan hasn’t started", message: "Finish the questions and confirm your trip first.", actions: [again] }
        : httpStatus === 404 || httpStatus === 410
          ? { title: "This plan is no longer here", message: "We keep unsaved plans for a short time only. Make it again to get a fresh one.", actions: [guided && !formFilled ? { label: "Plan it again", href: "/plan" } : again] }
          : plan.error instanceof Error && plan.error.name === "ZodError"
            ? { title: "We couldn’t read this plan", message: "The site was probably updated while your plan was being made. Reload the page, or make the plan again.", actions: [retry, again] }
            : { title: "We couldn’t check your plan", message: `${message} Your plan may still be running.`, actions: [retry] };
    return <Turn key="stopped"><PlanFrame><PlanStopped headingRef={headingRef} {...stopped} /></PlanFrame></Turn>;
  }
  if (job?.status === "needs_clarification") {
    const asked = job.unresolved ?? [];
    const words = source.kind === "job" ? requestFor(source.id) : null;
    const ideas = words ? job.destination_ideas ?? [] : [];
    if (words && ideas.length > 0) {
      const pick = (code: string) => { void planFromWords(words, code).then((address) => router.push(address)); };
      return (
        <Turn key="stopped"><PlanFrame>
          <PlanStopped headingRef={headingRef} title="Where would you like to go?" message="You didn’t name a place, so here are some that fit what you asked for. Pick one and we plan the trip there."
            details={ideas.map((idea) => (idea.why ? `${idea.name}: ${idea.why}` : idea.name))}
            actions={[...ideas.map((idea) => ({ label: `Plan ${idea.name}`, onClick: () => pick(idea.code) })), { label: "Start again", onClick: () => onBackToForm([]) }]} />
        </PlanFrame></Turn>
      );
    }
    return (
      <Turn key="stopped"><PlanFrame>
        <PlanStopped headingRef={headingRef} title="A few details needed" message="We stopped before making a plan, because we would have had to guess:" details={asked}
          actions={[guided && !formFilled ? again : { label: formFilled ? "Fix these details" : "Start again", onClick: () => onBackToForm(formFilled ? asked : []) }]} />
      </PlanFrame></Turn>
    );
  }
  if (job?.status === "failed") {
    return (
      <Turn key="stopped"><PlanFrame>
        <PlanStopped headingRef={headingRef} title="Your plan was not made" message={job.error?.message ?? "Planning stopped before it finished. Nothing was booked or saved."} actions={[again]} />
      </PlanFrame></Turn>
    );
  }
  return <Turn key="working"><PlanFrame place={destination}><PollingView jobStatus={job ?? null} headingRef={headingRef} destination={destination || "_generic"} planId={source.id} /></PlanFrame></Turn>;
}
