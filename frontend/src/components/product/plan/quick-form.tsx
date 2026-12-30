"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  STEPS, StepMustPlanAround, StepPreferences, StepReview, StepTripBasics, StepWallet, stepHeading, type SavedWallet,
} from "@/components/product/plan/plan-wizard-steps";
import { getWalletProjectionAccountWalletProjectionGet, planPlanPost, type PlanOptionsOut } from "@/lib/api";
import { apiClient, csrfHeaders } from "@/lib/api/client-config";
import { failureFrom, unwrap } from "@/lib/api/failure";
import { signInHref } from "@/lib/auth/safe-next";
import { useSession } from "@/lib/auth/use-session";
import { today } from "@/lib/plan/dates";
import { linkedAnswers, quickAddress } from "@/lib/plan/linked-answers";
import { exactPlace, linkedDestination } from "@/lib/plan/places";
import { rentalChoiceVisible, startQuickSession, type MustPlanAround } from "@/lib/plan/quick-session";
import { usePlanOptions } from "@/lib/plan/use-plan-options";
import { composeRawRequest, parseWallet } from "@/lib/wizard/composeRequest";
import type { WizardData } from "@/lib/wizard/types";
import { basicsErrors, type BasicsErrors } from "@/lib/wizard/validate";
import { arriveAt } from "@/lib/ui/arrive";
import { singleFlight } from "@/lib/ui/double-press";
import { cn } from "@/lib/utils";

interface QuickFormProps {
  wizard: WizardData;
  onChange: (next: WizardData) => void;
  /** True when the first step was answered before this page. */
  basicsDone: boolean;
  /** What planning asked for last time, if it came back with questions. */
  questions: string[];
  /** The destination the address asked for, as written there. */
  asked: string | null;
  /** The address to go to: the plan being made, or the guided questions when they are needed. */
  onStarted: (address: string) => void;
}

function useSavedWallet(signedIn: boolean): SavedWallet | null {
  const wallet = useQuery({
    queryKey: ["wallet-projection"],
    enabled: signedIn,
    queryFn: async () => unwrap(await getWalletProjectionAccountWalletProjectionGet({ client: apiClient })),
  });
  if (!signedIn) return null;
  if (wallet.data) return { state: "ready", wallet: wallet.data };
  return wallet.isError ? { state: "error", retry: () => void wallet.refetch() } : { state: "loading" };
}

export function QuickForm(props: QuickFormProps) {
  const options = usePlanOptions();
  const { wizard, onChange, asked } = props;
  const link = useSearchParams().toString();
  const filled = useRef<string | null>(null);
  // Once for each link, so that a visitor who clears the box is not overruled.
  useEffect(() => {
    const known = linkedAnswers(new URLSearchParams(link));
    if (!options.data || !(asked || Object.keys(known).length > 0) || filled.current === link) return;
    const first = filled.current === null;
    filled.current = link;
    if (first && wizard.destination && wizard.origin) return; // back at a form that was filled in before
    const origin = known.origin ? exactPlace(options.data.origins, known.origin)?.code ?? "" : "";
    const destination = linkedDestination(options.data.destinations, asked);
    const { origin: _ignored, ...rest } = known;
    void _ignored;
    if (origin || destination || Object.keys(rest).length > 0) {
      onChange({
        ...wizard,
        ...rest,
        ...(!wizard.origin && origin && { origin }),
        ...(!wizard.destination && destination && { destination }),
      });
    }
  }, [asked, link, onChange, options.data, wizard]);
  if (options.isPending) {
    return <div role="status" aria-label="Loading the form" className="space-y-4"><Skeleton className="h-10 w-2/3" /><Skeleton className="h-48 w-full" /></div>;
  }
  if (options.isError) {
    return (
      <div role="alert" className="rounded-lg border border-warning/50 bg-warning/10 px-5 py-4">
        <p>We couldn&rsquo;t load the list of cities and cards. {failureFrom(options.error).code === "network" ? "The server could not be reached." : ""}</p>
        <Button variant="outline" className="mt-4 min-h-11" onClick={() => void options.refetch()}>Try again</Button>
      </div>
    );
  }
  return <Steps {...props} options={options.data} />;
}

function Steps({ basicsDone, wizard, onChange, questions, onStarted, options }: Omit<QuickFormProps, "asked"> & { options: PlanOptionsOut }) {
  const { status } = useSession();
  const saved = useSavedWallet(status === "signed-in");
  const [step, setStep] = useState(questions.length > 0 ? STEPS.length : basicsDone ? 2 : 1);
  // Which way the last move went, so the next step comes in from that side.
  const [way, setWay] = useState<"on" | "back" | undefined>();
  const [errors, setErrors] = useState<BasicsErrors>({});
  const headingRef = useRef<HTMLHeadingElement>(null);
  const moved = useRef(false);
  useEffect(() => { if (moved.current) arriveAt(headingRef.current); }, [step]);

  // Signed in, the plan is made as a trip of the visitor's own, which is what makes it saveable.
  const owned = status === "signed-in";
  const queryClient = useQueryClient();
  const [around, setAround] = useState<MustPlanAround | null>(null);
  const [aroundMissing, setAroundMissing] = useState(false);
  // An attempt that stopped halfway is carried on, unless the answers have changed since.
  const attempt = useRef<{ answers: string; sessionId: string } | null>(null);

  // Two quick presses are one: the button is only greyed out after the page has drawn again.
  const [starting] = useState(singleFlight);

  const submit = useMutation({
    mutationFn: async (): Promise<string> => {
      if (owned && around) {
        const answers = JSON.stringify([wizard, around]);
        const resume = attempt.current?.answers === answers ? attempt.current.sessionId : null;
        const { sessionId, next } = await startQuickSession(wizard, around, resume, (id) => { attempt.current = { answers, sessionId: id }; });
        void queryClient.invalidateQueries({ queryKey: ["workspace", "sessions"] });
        return `${next === "plan" ? "/plan" : "/plan/conversation"}?session=${encodeURIComponent(sessionId)}`;
      }
      const { job_id } = unwrap(await planPlanPost({
        client: apiClient,
        headers: csrfHeaders(),
        body: { raw_request: composeRawRequest(wizard), wallet: parseWallet(wizard) },
      }));
      if (!job_id) throw new Error("the server started no plan");
      return `/plan?job=${encodeURIComponent(job_id)}`;
    },
    onSuccess: onStarted,
    onError: () => starting.release(),
  });
  const failure = submit.isError ? failureFrom(submit.error) : null;
  const make = () => {
    if (owned && !around) {
      setAroundMissing(true);
      document.getElementById("around-nothing")?.focus();
      return;
    }
    if (starting.take()) submit.mutate();
  };

  const update = (patch: Partial<WizardData>) => {
    const nextWizard = { ...wizard, ...patch };
    onChange(nextWizard);
    if ("origin" in patch && typeof window !== "undefined") {
      const nextParams = new URLSearchParams(window.location.search);
      if (nextWizard.origin) nextParams.set("from", nextWizard.origin);
      else nextParams.delete("from");
      const query = nextParams.toString();
      window.history.replaceState(null, "", query ? `${window.location.pathname}?${query}` : window.location.pathname);
    }
    setErrors((current) => Object.fromEntries(Object.entries(current).filter(([field]) => !(field in patch))));
  };
  const goTo = (next: number) => { moved.current = true; setWay(next > step ? "on" : "back"); setStep(next); };
  const next = () => {
    if (step === 1) {
      const found = basicsErrors(wizard, options, today());
      setErrors(found);
      const first = (["origin", "destination", "startDate", "endDate", "travelers"] as const).find((field) => found[field]);
      if (first) {
        document.getElementById({ origin: "origin", destination: "destination", startDate: "start-date", endDate: "end-date", travelers: "travelers" }[first])?.focus();
        return;
      }
    }
    goTo(step + 1);
  };
  const backHere = quickAddress(wizard);
  const last = step === STEPS.length;
  const walletBlocked = saved !== null && saved.state !== "ready" && step >= 2;

  return (
    <div>
      <ol aria-label="Steps" className="mb-9 flex gap-2">
        {STEPS.map((label, index) => {
          const number = index + 1;
          return (
            <li key={label} aria-current={number === step ? "step" : undefined} className={cn("flex-1 text-[14px]", number === step ? "font-semibold text-text" : "text-text-muted")}>
              <span aria-hidden="true" className="mb-2 block h-1 overflow-hidden rounded-full bg-accent-1">
                <span className={cn("block h-full origin-left rounded-full bg-primary transition-transform dur-base", number <= step ? "scale-x-100" : "scale-x-0")} />
              </span>
              {label}
            </li>
          );
        })}
      </ol>
      <div key={step} data-way={way} className="step-in">
      <h1 ref={headingRef} tabIndex={-1} className="mb-8 font-display display-hero text-h1 leading-[1.08] outline-none">{stepHeading(step, questions.length > 0)}</h1>

      <form noValidate onSubmit={(event) => { event.preventDefault(); if (last) make(); else next(); }}>
        {step === 1 ? <StepTripBasics wizard={wizard} update={update} options={options} errors={errors} owned={owned} />
          : step === 2 ? <StepWallet wizard={wizard} update={update} options={options} saved={saved} />
          : step === 3 ? <StepPreferences wizard={wizard} update={update} />
          : <StepReview wizard={wizard} options={options} saved={saved} questions={questions} goTo={goTo} />}
        {step === 3 && rentalChoiceVisible(owned, process.env.NEXT_PUBLIC_RENTALS_ENABLED) ? (
          <fieldset className="mt-8 space-y-3">
            <legend className="mb-2 text-[16px] font-semibold text-text">Where to stay</legend>
            <label className="flex min-h-11 items-center gap-3"><input type="radio" name="stay" checked={wizard.stay === "hotel"} onChange={() => update({ stay: "hotel" })} />Hotel</label>
            <label className="flex min-h-11 items-center gap-3"><input type="radio" name="stay" checked={wizard.stay === "rental"} onChange={() => update({ stay: "rental" })} />Airbnb (whole home)</label>
          </fieldset>
        ) : null}
        {last && owned ? <StepMustPlanAround value={around} missing={aroundMissing} onPick={(value) => { setAround(value); setAroundMissing(false); }} /> : null}
        {failure ? (
          <p role="alert" className="mt-6 rounded-lg border border-warning/50 bg-warning/10 px-5 py-4 text-[15px]">
            {failure.status === 401
              ? <>Your plan was not started, because your sign-in has expired. <Link href={signInHref(backHere)} className="font-semibold text-primary underline underline-offset-4">Sign in again</Link></>
              : <>Your plan was not started. {failure.message}</>}
          </p>
        ) : null}
        <div className="mt-10 flex items-center justify-between gap-4">
          {step > 1 ? <Button type="button" variant="outline" size="lg" onClick={() => goTo(step - 1)}>Back</Button> : <span />}
          <Button type="submit" size="lg" disabled={submit.isPending || walletBlocked}>
            {last ? submit.isPending ? "Starting…" : owned && around === "something" ? "Continue" : "Make my plan" : "Next"}
          </Button>
        </div>
      </form>
      </div>

      {status === "signed-out" ? (
        <p className="mt-10 border-t border-border pt-5 text-[14px] text-text-muted">
          Want to keep this plan? <Link href={signInHref(backHere)} className="font-semibold text-primary underline underline-offset-4">Sign in</Link> before you make it. A plan made without an account can&rsquo;t be saved later.
        </p>
      ) : null}
    </div>
  );
}
