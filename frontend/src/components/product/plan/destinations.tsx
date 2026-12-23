"use client";

import Link from "next/link";
import { CoverImage, coverFor } from "@/components/product/city-cover";
import { Skeleton } from "@/components/ui/skeleton";
import { usePlanOptions } from "@/lib/plan/use-plan-options";
import { cn } from "@/lib/utils";

/** Every city the planner knows, straight from the server, with what it can and cannot do there. */
export function Destinations() {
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
