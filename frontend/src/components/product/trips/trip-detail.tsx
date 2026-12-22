"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect } from "react";
import { DeleteTripDialog } from "@/components/product/trips/delete-trip-dialog";
import { SavedPlan } from "@/components/product/trips/saved-plan";
import { TripUpdatePanel } from "@/components/product/trips/trip-update";
import { Notice, TripsProblem } from "@/components/product/trips/trips-problem";
import { VersionHistory } from "@/components/product/trips/version-history";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import type { TripDetailOut } from "@/lib/api";
import { failureFrom } from "@/lib/api/failure";
import { formatDay } from "@/lib/plan/dates";
import { usePlanOptions } from "@/lib/plan/use-plan-options";
import { ageInWords, allPlaces, savedDay, tripName } from "@/lib/trips/trip-text";
import { useTripUpdate } from "@/lib/trips/use-trip-update";
import { useTrip, useTripVersion } from "@/lib/trips/use-trips";

const Loading = ({ label }: { label: string }) => (
  <div role="status" aria-label={label} className="space-y-4">
    <Skeleton className="h-10 w-2/3" />
    <Skeleton className="h-28 w-full" />
    <Skeleton className="h-64 w-full" />
  </div>
);

export function TripDetail({ tripId }: { tripId: string }) {
  const trip = useTrip(tripId);
  const { isPending: namesPending } = usePlanOptions();
  if (trip.isPending || namesPending) return <Loading label="Loading your trip" />;
  if (trip.isError) {
    if (failureFrom(trip.error).status === 404) {
      return (
        <section data-testid="trip-missing" className="border-2 border-border bg-surface px-6 py-8">
          <h1 className="text-[24px] font-semibold text-text">This trip isn&rsquo;t here</h1>
          <p className="mt-2 max-w-[52ch] text-[15px] text-text-muted">It may have been deleted, or it belongs to a different account.</p>
          <Button asChild className="mt-6 min-h-11 px-5"><Link href="/trips">See your trips</Link></Button>
        </section>
      );
    }
    return <TripsProblem error={trip.error} what="This trip" next={`/trips/${encodeURIComponent(tripId)}`} onRetry={() => void trip.refetch()} />;
  }
  return <OpenTrip trip={trip.data} onReload={() => void trip.refetch()} />;
}

function OpenTrip({ trip, onReload }: { trip: TripDetailOut; onReload: () => void }) {
  const router = useRouter();
  const params = useSearchParams();
  const { data: options } = usePlanOptions();
  const name = tripName(trip, allPlaces(options));
  const home = `/trips/${encodeURIComponent(trip.id)}`;

  const asked = params.get("version");
  const shown = asked === null ? trip.latest_revision : Number(asked);
  const summary = trip.revisions.find((item) => item.revision === shown);
  const version = useTripVersion(trip.id, summary ? shown : null);

  const { update, start, dismiss } = useTripUpdate({
    tripId: trip.id,
    jobId: params.get("update"),
    onStarted: (jobId) => router.replace(`${home}?${new URLSearchParams({ ...(asked ? { version: asked } : {}), update: jobId })}`, { scroll: false }),
    onFinished: () => router.replace(home, { scroll: false }),
  });
  useEffect(() => { document.title = `${name} · TripPlanner`; }, [name]);

  return (
    <article className="space-y-6">
      <header>
        <Link href="/trips" className="inline-flex min-h-11 items-center text-[14px] font-semibold text-primary underline underline-offset-4">Your trips</Link>
        <div className="mt-1 flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="font-display display-hero text-h1">{name}</h1>
            <p className="mt-1 text-[16px] text-text">{formatDay(trip.start_date)} to {formatDay(trip.end_date, true)}</p>
          </div>
          <DeleteTripDialog tripId={trip.id} name={name} versions={trip.revision_count} onDeleted={() => router.replace("/trips")} />
        </div>
      </header>

      {summary ? (
        <p data-testid="version-age" className="border-2 border-border bg-accent-2 px-5 py-4 text-[15px] text-text">
          This is version {summary.revision}, saved {savedDay(summary.computed_at)} ({ageInWords(summary.computed_at, new Date())}). Prices, offers and card rules may have changed since then.
          {summary.revision !== trip.latest_revision ? (
            <> There is a newer one: <Link href={home} scroll={false} className="font-semibold underline underline-offset-4">open version {trip.latest_revision}</Link>.</>
          ) : null}
        </p>
      ) : (
        <Notice testId="version-missing">
          <p>This trip has no version by that number.</p>
          <Button asChild variant="outline" className="mt-3 min-h-11 px-5"><Link href={home}>Open the latest version</Link></Button>
        </Notice>
      )}

      <div className="grid gap-6 lg:grid-cols-2 lg:items-start">
        <TripUpdatePanel trip={trip} update={update} onStart={start} onCheckAgain={() => { dismiss(); onReload(); }} />
        <VersionHistory trip={trip} shown={shown} />
      </div>

      {!summary ? null : version.isPending ? <Loading label="Loading this version" />
        : version.isError ? <TripsProblem error={version.error} what="This version" next={home} onRetry={() => void version.refetch()} />
          : <SavedPlan version={version.data} />}
    </article>
  );
}
