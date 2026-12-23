"use client";

import Link from "next/link";
import type { RefObject } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowRightIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { AppFrame } from "@/components/product/app-frame";
import { CoverImage, PageCover, coverFor } from "@/components/product/city-cover";
import { listSessionsPlanningSessionsGet, type SessionSummaryOut } from "@/lib/api";
import { apiClient } from "@/lib/api/client-config";
import { unwrap } from "@/lib/api/failure";
import { formatDay } from "@/lib/plan/dates";
import { placeName } from "@/lib/plan/places";
import { usePlanOptions } from "@/lib/plan/use-plan-options";
import { cn } from "@/lib/utils";

const LINKS: Record<SessionSummaryOut["status"], { note: string; action: string; plan: boolean } | null> = {
  interviewing: { note: "Questions not finished", action: "Continue", plan: false },
  awaiting_assistant: { note: "Questions not finished", action: "Continue", plan: false },
  reviewing: { note: "Ready for you to check", action: "Review", plan: false },
  confirmed: { note: "Being planned", action: "See progress", plan: true },
  planning: { note: "Planned or being planned", action: "Open", plan: true },
  complete: { note: "Plan ready", action: "Open", plan: true },
  failed: { note: "Planning stopped", action: "Fix and try again", plan: false },
  abandoned: null,
};

function StartedTrips() {
  const { data: options } = usePlanOptions();
  const sessions = useQuery({
    queryKey: ["workspace", "sessions"],
    queryFn: async () => unwrap(await listSessionsPlanningSessionsGet({ client: apiClient })),
  });
  if (sessions.isPending) return <div role="status" aria-label="Looking for trips you started"><Skeleton className="h-20 w-full" /></div>;
  if (sessions.isError) {
    return (
      <div role="alert" className="rounded-lg border border-warning/50 bg-warning/10 px-5 py-4 text-[15px]">
        <p>We couldn&rsquo;t check for trips you already started.</p>
        <Button variant="outline" className="mt-3 min-h-11" onClick={() => void sessions.refetch()}>Try again</Button>
      </div>
    );
  }
  const started = sessions.data.filter((session) => LINKS[session.status] && !session.saved_trip_id).slice(0, 5);
  if (started.length === 0) return null;
  const places = [...(options?.destinations ?? []), ...(options?.origins ?? [])];
  return (
    <section aria-labelledby="started-heading">
      <h2 id="started-heading" className="text-h2 font-semibold tracking-[-0.02em] text-text">Pick up where you left off</h2>
      <ul className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {started.map((session) => {
          const link = LINKS[session.status];
          if (!link) return null;
          const trip = session.destination ? `${placeName(places, session.origin)} to ${placeName(places, session.destination)}` : "Trip without a destination yet";
          return (
            <li key={session.id}>
              <Link href={`${link.plan ? "/plan" : "/plan/conversation"}?session=${encodeURIComponent(session.id)}`} className="group flex h-full items-stretch overflow-hidden rounded-lg border border-border bg-surface transition-[border-color,box-shadow] hover:border-primary hover:shadow-2">
                <span className="cover relative w-24 shrink-0 overflow-hidden bg-deep"><CoverImage view={coverFor(session.destination)} sizes="96px" className="cover-zoom" /></span>
                <span className="flex min-w-0 flex-1 flex-col px-4 py-4">
                  <span className="block text-[16px] font-semibold leading-snug text-text">{trip}</span>
                  <span className="mt-1 block text-[14px] text-text-muted">{session.start_date && session.end_date ? `${formatDay(session.start_date)} to ${formatDay(session.end_date, true)}. ` : ""}{link.note}</span>
                  <span className="mt-auto inline-flex items-center gap-1.5 pt-3 text-[14px] font-semibold text-primary">{link.action}<ArrowRightIcon aria-hidden="true" className="size-4 transition-transform group-hover:translate-x-0.5" /></span>
                </span>
              </Link>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** Every city the planner knows, straight from the server, with what it can and cannot do there. */
function Destinations() {
  const { data: options, isPending } = usePlanOptions();
  if (isPending) return <div role="status" aria-label="Loading cities"><Skeleton className="h-64 w-full" /></div>;
  if (!options || options.destinations.length === 0) return null;
  return (
    <section aria-labelledby="cities-heading">
      <h2 id="cities-heading" className="text-h2 font-semibold tracking-[-0.02em] text-text">Pick a city</h2>
      <p className="mt-1.5 max-w-[60ch] text-[16px] text-text-muted">Opens the quick form with the city filled in. Plans made there can&rsquo;t be saved.</p>
      <ul className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {options.destinations.map((place) => {
          const note = !place.available ? "Not ready yet" : place.prices_available ? "Day plan and prices" : "Day plan, no prices yet";
          const face = (
            <span className={cn("cover on-deep relative isolate flex h-52 flex-col justify-end overflow-hidden rounded-lg bg-deep p-5 text-on-deep")}>
              <CoverImage view={coverFor(place.code)} sizes="(min-width: 1024px) 400px, 50vw" className={cn("-z-20", place.available ? "cover-zoom" : "opacity-60 grayscale")} />
              <span aria-hidden="true" className="cover-shade-foot absolute inset-0 -z-10" />
              <span className="block text-[22px] font-semibold leading-tight tracking-[-0.02em]">{place.name}</span>
              <span className="mt-0.5 block text-[14px] text-on-deep">{note}</span>
            </span>
          );
          return (
            <li key={place.code}>
              {place.available ? <Link href={`/plan?quick=1&to=${encodeURIComponent(place.code)}`} className="block rounded-lg transition-shadow hover:shadow-2">{face}</Link> : face}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** Where a signed-in visitor begins. Only plans made from the questions can be edited and saved. */
export function PlanStart({ headingRef }: { headingRef: RefObject<HTMLHeadingElement | null> }) {
  return (
    <div data-testid="plan-start">
      <AppFrame
        className="space-y-14"
        cover={
          <PageCover tall place="SIN" headingRef={headingRef} title="Plan a trip" intro="Answer a few questions and get a day-by-day plan, what it costs, and which of your cards to use.">
            <div className="mt-7 flex flex-wrap items-center gap-x-6 gap-y-3">
              <Button asChild size="lg" variant="cover"><Link href="/plan/conversation">Start planning</Link></Button>
              <Link href="/plan?quick=1" className="inline-flex min-h-11 items-center text-[15px] font-semibold text-on-deep underline decoration-on-deep/50 underline-offset-4 transition-colors hover:decoration-on-deep">Use the quick form</Link>
            </div>
            <p className="mt-4 max-w-[56ch] text-[15px] text-on-deep-muted">About 5 minutes. Uses the cards in your wallet, saves your answers as you go, and lets you change and save the plan afterwards.</p>
          </PageCover>
        }
      >
        <StartedTrips />
        <Destinations />
      </AppFrame>
    </div>
  );
}
