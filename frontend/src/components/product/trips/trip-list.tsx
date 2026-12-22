"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { MoneyText } from "@/components/product/money-text";
import { DeleteTripDialog } from "@/components/product/trips/delete-trip-dialog";
import { TripsProblem } from "@/components/product/trips/trips-problem";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDay } from "@/lib/plan/dates";
import { usePlanOptions } from "@/lib/plan/use-plan-options";
import { allPlaces, savedDay, tripName } from "@/lib/trips/trip-text";
import { tripKeys, useTrips } from "@/lib/trips/use-trips";

const MOST_TRIPS = 50;

export function TripList() {
  const trips = useTrips();
  const queryClient = useQueryClient();
  const { data: options, isPending: namesPending } = usePlanOptions();
  const [deleted, setDeleted] = useState<string | null>(null);
  const statusRef = useRef<HTMLParagraphElement>(null);

  if (trips.isPending || namesPending) {
    return (
      <div role="status" aria-label="Loading your trips" className="space-y-4">
        <Skeleton className="h-28 w-full" />
        <Skeleton className="h-28 w-full" />
      </div>
    );
  }
  if (trips.isError) return <TripsProblem error={trips.error} what="Your saved trips" next="/trips" onRetry={() => void trips.refetch()} />;

  const places = allPlaces(options);
  return (
    <>
      <p ref={statusRef} tabIndex={-1} role="status" className={deleted ? "mb-5 border-2 border-border bg-accent-2 px-5 py-3 text-[15px] text-text outline-none" : "sr-only"}>
        {deleted ? `${deleted} was deleted.` : ""}
      </p>
      {trips.data.length === 0 ? (
        <section data-testid="trips-empty" className="border-2 border-border bg-surface px-6 py-8 shadow-2">
          <h2 className="text-[20px] font-semibold text-text">No saved trips yet</h2>
          <p className="mt-2 max-w-[52ch] text-[15px] text-text-muted">
            Answer a few questions to get a plan, then save it. It will be kept here exactly as you saw it.
          </p>
          <Button asChild className="mt-6 min-h-12 px-6 text-[15px]"><Link href="/plan">Plan a trip</Link></Button>
        </section>
      ) : (
        <>
          <ul data-testid="trip-list" className="space-y-5">
            {trips.data.map((trip) => {
              const name = tripName(trip, places);
              return (
                <li key={trip.id} data-testid="trip-card" className="border-2 border-border bg-surface shadow-1">
                  <div className="flex flex-wrap items-start justify-between gap-x-8 gap-y-4 px-5 py-5">
                    <div className="min-w-0">
                      <h2 className="text-[20px] font-semibold leading-snug text-text">
                        <Link href={`/trips/${encodeURIComponent(trip.id)}`} className="underline-offset-4 hover:underline">{name}</Link>
                      </h2>
                      <p className="mt-1 text-[15px] text-text">{formatDay(trip.start_date)} to {formatDay(trip.end_date, true)}</p>
                      <p className="mt-1 text-[14px] text-text-muted">
                        {trip.revision_count === 1 ? "Saved" : `${trip.revision_count} versions, latest saved`} {savedDay(trip.latest_computed_at)}
                      </p>
                    </div>
                    <div className="sm:text-right">
                      {trip.latest_cost ? (
                        <>
                          <p className="text-[20px] font-semibold text-text"><MoneyText minor={trip.latest_cost.effective_cost_minor} currency={trip.latest_cost.currency} /></p>
                          <p className="text-[13px] text-text-muted">Estimated cost after card rewards, when saved</p>
                        </>
                      ) : (
                        <p className="text-[15px] text-text-muted">No prices for this trip yet</p>
                      )}
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-4 border-t border-border px-5 py-4">
                    <Button asChild className="min-h-11 px-5"><Link href={`/trips/${encodeURIComponent(trip.id)}`} aria-label={`Open ${name}`}>Open</Link></Button>
                    <DeleteTripDialog tripId={trip.id} name={name} versions={trip.revision_count} onDeleted={() => {
                      setDeleted(name);
                      void queryClient.invalidateQueries({ queryKey: tripKeys.list });
                      statusRef.current?.focus();
                    }} />
                  </div>
                </li>
              );
            })}
          </ul>
          <p className="mt-6 text-[14px] text-text-muted">
            {trips.data.length >= MOST_TRIPS
              ? `You have ${trips.data.length} saved trips, which is the most an account can hold. Delete one to save another.`
              : <Link href="/plan" className="inline-flex min-h-11 items-center font-semibold text-primary underline underline-offset-4">Plan another trip</Link>}
          </p>
        </>
      )}
    </>
  );
}
