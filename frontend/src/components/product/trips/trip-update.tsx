"use client";

import Link from "next/link";
import { MoneyText } from "@/components/product/money-text";
import { Notice } from "@/components/product/trips/trips-problem";
import { Button } from "@/components/ui/button";
import type { TripDetailOut } from "@/lib/api";
import { signInHref } from "@/lib/auth/safe-next";
import type { TripUpdate } from "@/lib/trips/use-trip-update";

export const MOST_VERSIONS = 25;

const STAGES: Record<string, string> = {
  intake: "Reading your trip details",
  itinerary: "Arranging your days",
  costing: "Adding up the costs",
  optimizing: "Choosing how to pay",
  transfer: "Checking your points",
  critic: "Checking the plan",
  explaining: "Writing it up",
};

function whyStopped(code: string, message: string): string {
  switch (code) {
    case "JOB_INTERRUPTED": return "The server restarted before the new plan was ready.";
    case "NEEDS_DETAILS": return "The answers this trip was planned from are no longer enough to make a plan. Plan it as a new trip instead.";
    case "REVISION_LIMIT_REACHED": return `This trip already has ${MOST_VERSIONS} versions, the most it can hold.`;
    default: return message || "Planning stopped before it finished.";
  }
}

function whyRefused(code: string, message: string): string {
  switch (code) {
    case "RERUN_IN_PROGRESS": return "This trip is already being updated, perhaps in another tab. The new version will appear in the list when it is ready.";
    case "TRIP_NOT_RERUNNABLE": return "The answers this trip was planned from are gone, so it can’t be updated. You can still read it, or plan it as a new trip.";
    case "REVISION_LIMIT_REACHED": return `This trip already has ${MOST_VERSIONS} versions, the most it can hold. Plan it as a new trip instead.`;
    case "TRIP_REVISION_CONFLICT": return "This trip changed somewhere else at the same moment. Try again.";
    default: return message;
  }
}

/** "Update with current rules": the button, its progress and what came of it. */
export function TripUpdatePanel({ trip, shown, update, onStart, onCheckAgain }: {
  trip: TripDetailOut;
  /** The version on screen. */
  shown: number;
  update: TripUpdate;
  onStart: () => void;
  onCheckAgain: () => void;
}) {
  const working = update.phase === "working";
  const full = trip.revision_count >= MOST_VERSIONS;
  const waitingElsewhere = update.phase === "refused" && update.failure.code === "RERUN_IN_PROGRESS";
  const signedOut = update.phase === "refused" && update.failure.status === 401;

  return (
    <section aria-labelledby="update-heading" className="rounded-lg border border-border bg-surface p-5 sm:p-6">
      <h2 id="update-heading" className="text-[20px] font-semibold tracking-[-0.01em] text-text">Bring this plan up to date</h2>
      <p className="mt-1.5 max-w-[62ch] text-[15px] leading-relaxed text-text-muted">
        {full
          ? `This trip has ${trip.revision_count} versions, the most it can hold. To see current rules, plan it as a new trip.`
          : "Plans the same trip again with today’s card rules and the cards in your wallet now. It is saved as a new version; the ones you have stay as they are."}
      </p>
      {full ? (
        <Button asChild variant="outline" className="mt-4 min-h-11 px-5"><Link href="/plan">Plan a new trip</Link></Button>
      ) : (
        <Button className="mt-4 min-h-11 px-5" disabled={working} onClick={onStart}>{working ? "Updating…" : "Update with current rules"}</Button>
      )}
      <div role="status" className={working || update.phase === "done" ? "mt-4 border-t border-border pt-4 text-[15px] text-text" : ""}>
        {working ? <p data-testid="update-progress">{update.stage ? STAGES[update.stage] ?? "Making the new version" : "Waiting to start"}. You can leave this page; the new version will be saved to this trip.</p> : null}
        {update.phase === "done" ? <UpdateResult trip={trip} version={update.version} shown={shown} /> : null}
      </div>
      {update.phase === "stopped" ? (
        <div className="mt-4"><Notice testId="update-stopped">
          <p>The trip was not changed. {whyStopped(update.code, update.message)}</p>
        </Notice></div>
      ) : null}
      {update.phase === "refused" ? (
        <div className="mt-4"><Notice testId="update-refused">
          <p>{signedOut ? "Your sign-in has expired. Sign in again to update this trip." : whyRefused(update.failure.code, update.failure.message)}</p>
          {signedOut ? <Button asChild variant="outline" className="mt-3 min-h-11 px-5"><Link href={signInHref(`/trips/${encodeURIComponent(trip.id)}`)}>Sign in</Link></Button> : null}
          {waitingElsewhere ? <Button variant="outline" className="mt-3 min-h-11 px-5" onClick={onCheckAgain}>Check for it</Button> : null}
        </Notice></div>
      ) : null}
    </section>
  );
}

function UpdateResult({ trip, version, shown }: { trip: TripDetailOut; version: number; shown: number }) {
  const now = trip.revisions.find((item) => item.revision === version);
  const before = trip.revisions.filter((item) => item.revision < version).at(-1);
  return (
    <div data-testid="update-done">
      <p className="font-semibold">Version {version} is ready{shown === version ? " and shown below" : ""}.</p>
      {now?.cost && before?.cost ? (
        <p className="mt-1">
          Estimated cost after card rewards: <MoneyText minor={now.cost.effective_cost_minor} currency={now.cost.currency} />.{" "}
          Version {before.revision} had <MoneyText minor={before.cost.effective_cost_minor} currency={before.cost.currency} />.
        </p>
      ) : null}
    </div>
  );
}
