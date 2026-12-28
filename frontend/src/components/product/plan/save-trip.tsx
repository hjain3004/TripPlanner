"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { CheckIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import type { ApiFailure } from "@/lib/api/failure";
import { signInHref } from "@/lib/auth/safe-next";
import { useSession } from "@/lib/auth/use-session";
import { pressedTwice } from "@/lib/ui/double-press";
import type { PlanSource } from "@/lib/plan/use-plan-job";
import { saveProblem } from "@/lib/trips/save-problem";
import type { SavePlan } from "@/lib/trips/use-save-plan";

const COVER_LINK = "inline-flex min-h-11 items-center text-[15px] font-semibold text-on-deep underline decoration-on-deep/50 underline-offset-4 transition-colors hover:decoration-on-deep";
const NAME_MAX = 80;

/** Keeps the finished plan in the visitor's trips, and says at all times whether it is kept. */
export function SaveTrip({ source, plan, automaticName, busy }: {
  source: PlanSource;
  plan: SavePlan;
  /** What the trip is called when the visitor gives it no name. */
  automaticName: string;
  /** The plan is being changed right now. */
  busy: boolean;
}) {
  const [asking, setAsking] = useState(false);
  const [name, setName] = useState("");
  const openedAt = useRef<number | null>(null);
  const saveRef = useRef<HTMLButtonElement>(null);
  const openRef = useRef<HTMLAnchorElement>(null);

  if (source.kind === "job") return <NotKept />;
  const { state, pending, failure, alreadySaved } = plan;

  return (
    <div data-testid="save-trip" className="mt-8 min-h-12">
      {state.phase === "checking" ? <div role="status" aria-label="Checking whether this plan is saved"><Skeleton className="h-12 w-36 opacity-30" /></div> : null}
      {state.phase === "unknown" ? <Unknown failure={state.failure} sessionId={source.id} onRetry={state.retry} /> : null}
      {state.phase === "unsaved" ? (
        <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
          <Button ref={saveRef} variant="cover" size="lg" disabled={busy} onClick={(event) => { openedAt.current = event.timeStamp; plan.reset(); setAsking(true); }}>Save trip</Button>
          <p className="max-w-[44ch] text-[15px] text-on-deep-muted">Keeps this plan in your trips just as you see it now.</p>
        </div>
      ) : null}
      <div className={state.phase === "saved" ? "flex flex-wrap items-center gap-x-6 gap-y-3" : undefined}>
        <div role="status" className={state.phase === "saved" && state.changed ? "w-full" : undefined}>
          {state.phase === "saved" ? (
            <p className="flex min-h-11 items-center gap-2 text-[17px] font-semibold">
              {state.changed ? "Saved, but without your latest changes" : <><CheckIcon aria-hidden="true" className="size-5 text-accent-3" />{alreadySaved ? "Already saved to your trips" : "Saved to your trips"}</>}
            </p>
          ) : null}
        </div>
        {state.phase === "saved" && state.changed ? <Button variant="cover" size="lg" disabled={busy || pending} onClick={() => plan.save()}>{pending ? "Saving…" : "Save changes"}</Button> : null}
        {state.phase === "saved" ? <Link ref={openRef} href={`/trips/${encodeURIComponent(state.tripId)}`} className={COVER_LINK}>Open saved trip</Link> : null}
      </div>
      {failure && !asking ? <div className="mt-4 max-w-[56ch]"><Problem failure={failure} sessionId={source.id} /></div> : null}

      <Dialog open={asking} onOpenChange={(next) => { if (!pending) setAsking(next); }}>
        <DialogContent showCloseButton={false} className="sm:max-w-md" onPointerDownOutside={(event) => { if (pressedTwice(openedAt.current, event.detail.originalEvent.timeStamp)) event.preventDefault(); }} onCloseAutoFocus={(event) => { event.preventDefault(); (openRef.current ?? saveRef.current)?.focus(); }}>
          <DialogTitle className="text-[20px] font-semibold text-text">Save this trip</DialogTitle>
          <DialogDescription className="text-[15px] text-text">The plan is saved as you see it now, including any changes you made to it.</DialogDescription>
          <form onSubmit={(event) => { event.preventDefault(); plan.save(name, () => setAsking(false)); }}>
            <label htmlFor="trip-name" className="mb-1.5 block text-[15px] font-semibold text-text">Name (optional)</label>
            <Input id="trip-name" value={name} maxLength={NAME_MAX} autoComplete="off" readOnly={pending} aria-describedby="trip-name-help" onChange={(event) => setName(event.target.value)} />
            <p id="trip-name-help" className="mt-1.5 text-[14px] text-text-muted">Leave it empty to call it {automaticName}. You can&rsquo;t change the name later.</p>
            {failure ? <div className="mt-4"><Problem failure={failure} sessionId={source.id} /></div> : null}
            <div className="mt-6 flex flex-wrap gap-4">
              <Button type="submit" className="min-h-11 px-5" disabled={pending}>{pending ? "Saving…" : "Save trip"}</Button>
              <Button type="button" variant="outline" className="min-h-11 px-5" disabled={pending} onClick={() => setAsking(false)}>Cancel</Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function Problem({ failure, sessionId, onRetry }: { failure: ApiFailure; sessionId: string; onRetry?: () => void }) {
  const { message, way } = saveProblem(failure, sessionId);
  const link = way?.kind === "sign-in" ? { label: "Sign in", href: signInHref(`/plan?session=${sessionId}`) } : way?.kind === "link" ? way : null;
  return (
    <div role="alert" className="rounded-lg border border-warning/50 bg-surface px-4 py-3 text-[15px] text-text">
      <p>{message}</p>
      {link ? <Link href={link.href} className="mt-1 inline-flex min-h-11 items-center font-semibold text-primary underline underline-offset-4">{link.label}</Link> : null}
      {onRetry && !link ? <Button variant="outline" className="mt-3" onClick={onRetry}>Try again</Button> : null}
    </div>
  );
}

/** We could not read whether the plan is saved: usually a passing fault, sometimes a plan that is gone. */
function Unknown({ failure, sessionId, onRetry }: { failure: ApiFailure; sessionId: string; onRetry: () => void }) {
  if (failure.status !== null && [401, 404, 410].includes(failure.status)) return <div className="max-w-[56ch]"><Problem failure={failure} sessionId={sessionId} /></div>;
  return (
    <div role="alert" className="flex flex-wrap items-center gap-x-5 gap-y-3">
      <p className="text-[15px]">We couldn&rsquo;t check whether this plan is saved.</p>
      <Button variant="outline" onClick={onRetry}>Try again</Button>
    </div>
  );
}

/** A plan made without an account belongs to nobody, so there is no safe way to give it to someone later. */
function NotKept() {
  const { status } = useSession();
  if (status === "loading") return null;
  return (
    <p data-testid="save-trip" className="mt-8 max-w-[56ch] text-[15px] text-on-deep">
      {status === "signed-in" ? (
        <>This plan was made without your account, so it can&rsquo;t be saved. <Link href="/plan" className="font-semibold underline underline-offset-4">Make it again</Link> and you can keep it.</>
      ) : (
        <>This plan was made without an account, so it can&rsquo;t be saved. To keep one, <Link href={signInHref("/plan")} className="font-semibold underline underline-offset-4">sign in</Link> first and make the plan again.</>
      )}
    </p>
  );
}
