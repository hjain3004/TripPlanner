"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { CoverImage, coverFor } from "@/components/product/city-cover";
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
      <div role="status" aria-label="Loading your trips" className="grid gap-6 md:grid-cols-2">
        <Skeleton className="h-80 w-full" />
        <Skeleton className="h-80 w-full" />
      </div>
    );
  }
  if (trips.isError) return <TripsProblem error={trips.error} what="Your saved trips" next="/trips" onRetry={() => void trips.refetch()} />;

  const places = allPlaces(options);
  return (
    <>
      <p ref={statusRef} tabIndex={-1} role="status" className={deleted ? "mb-6 rounded-lg bg-accent-2 px-5 py-3 text-[15px] text-text outline-none" : "sr-only"}>
        {deleted ? `${deleted} was deleted.` : ""}
      </p>
      {trips.data.length === 0 ? (
        <section data-testid="trips-empty" className="max-w-[640px]">
          <h2 className="text-h2 font-semibold tracking-[-0.02em] text-text">No saved trips yet</h2>
          <p className="mt-2 max-w-[52ch] text-[17px] leading-[1.6] text-text-muted">
            Answer a few questions to get a plan, then save it. It will be kept here exactly as you saw it.
          </p>
          <Button asChild size="lg" className="mt-7"><Link href="/plan">Plan a trip</Link></Button>
        </section>
      ) : (
        <>
          <ul data-testid="trip-list" className="grid gap-6 md:grid-cols-2">
            {trips.data.map((trip) => {
              const name = tripName(trip, places);
              const href = `/trips/${encodeURIComponent(trip.id)}`;
              return (
                <li key={trip.id} data-testid="trip-card" className="group flex flex-col overflow-hidden rounded-lg border border-border bg-surface transition-shadow hover:shadow-2">
                  <Link href={href} className="cover on-deep relative isolate flex h-52 flex-col justify-end overflow-hidden bg-deep p-5 text-on-deep sm:p-6">
                    <CoverImage view={coverFor(trip.destination_city)} sizes="(min-width: 768px) 600px, 100vw" className="cover-zoom -z-20" />
                    <span aria-hidden="true" className="cover-shade-foot absolute inset-0 -z-10" />
                    <h2 className="text-[24px] font-semibold leading-[1.15] tracking-[-0.02em] text-balance">{name}</h2>
                    <p className="mt-1 text-[15px] tabular-nums">{formatDay(trip.start_date)} to {formatDay(trip.end_date, true)}</p>
                  </Link>
                  <div className="flex flex-1 flex-col px-5 py-5 sm:px-6">
                    {trip.latest_cost ? (
                      <>
                        <p className="text-[24px] font-semibold tracking-[-0.02em] text-text"><MoneyText minor={trip.latest_cost.effective_cost_minor} currency={trip.latest_cost.currency} /></p>
                        <p className="text-[14px] text-text-muted">Estimated cost after card rewards, when saved</p>
                      </>
                    ) : (
                      <p className="text-[16px] text-text-muted">No prices for this trip yet</p>
                    )}
                    <div className="mt-auto flex flex-wrap items-center gap-3 pt-5">
                      <Button asChild><Link href={href} aria-label={`Open ${name}`}>Open</Link></Button>
                      <DeleteTripDialog tripId={trip.id} name={name} versions={trip.revision_count} onDeleted={() => {
                        setDeleted(name);
                        void queryClient.invalidateQueries({ queryKey: tripKeys.list });
                        statusRef.current?.focus();
                      }} />
                      <p className="text-[14px] text-text-muted sm:ml-auto">
                        {trip.revision_count === 1 ? "Saved" : `${trip.revision_count} versions, latest saved`} {savedDay(trip.latest_computed_at)}
                      </p>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
          <p className="mt-8 text-[15px] text-text-muted">
            {trips.data.length >= MOST_TRIPS
              ? `You have ${trips.data.length} saved trips, which is the most an account can hold. Delete one to save another.`
              : <Link href="/plan" className="inline-flex min-h-11 items-center font-semibold text-primary underline underline-offset-4">Plan another trip</Link>}
          </p>
        </>
      )}
    </>
  );
}
