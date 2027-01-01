"use client";

import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import { PlusIcon } from "lucide-react";
import { CoverImage } from "@/components/product/city-cover";
import { CitySheet } from "@/components/product/plan/city-sheet";
import { CardCarousel } from "@/components/ui/card-carousel";
import { Skeleton } from "@/components/ui/skeleton";
import { coverFor } from "@/lib/scenes/scenes";
import { placeCountry } from "@/lib/plan/places";
import { useSuggestions } from "@/lib/plan/use-plan-options";
import { cn } from "@/lib/utils";

/** A few cities to start from, as a row of cards. Any other place can be typed. Each opens over the whole window. */
export function Destinations() {
  const { data: options, isPending } = useSuggestions();
  const [open, setOpen] = useState<string | null>(null);
  const list = useRef<HTMLUListElement>(null);
  const last = useRef<string | null>(null);
  if (isPending) return <div role="status" aria-label="Loading cities"><Skeleton className="h-[460px] w-full" /></div>;
  if (!options || options.destinations.length === 0) return null;
  // The places that can be planned come first.
  const places = [...options.destinations].sort((a, b) => Number(b.prices_available) - Number(a.prices_available) || Number(b.available) - Number(a.available));

  const cardOf = (code: string | null) => list.current?.querySelector<HTMLElement>(`[data-city="${code}"]`);

  /** The card itself grows into the full screen, and shrinks back into its place. `city-open` is the name they share. */
  const show = (next: string | null) => {
    const card = cardOf(next ?? open);
    if (next) last.current = next;
    if (!card || !document.startViewTransition) return setOpen(next);
    if (next) card.style.viewTransitionName = "city-open";
    const change = document.startViewTransition(() => {
      flushSync(() => setOpen(next));
      card.style.viewTransitionName = next ? "" : "city-open";
    });
    // Opening another card part-way cuts this one short, which is fine.
    change.ready.catch(() => {});
    void change.finished.finally(() => { card.style.viewTransitionName = ""; });
  };

  return (
    <section aria-labelledby="cities-heading">
      <CardCarousel
        listRef={list}
        label="city"
        heading={<h2 id="cities-heading" className="text-h2 font-semibold tracking-[-0.02em] text-text">Need an idea?</h2>}
        intro={<p className="mt-1.5 max-w-[60ch] text-[16px] text-text-muted">Open one of these, or type any place in the world above.</p>}
      >
        {places.map((place) => (
          <li key={place.code} className="card-slide w-[76vw] max-w-[360px] shrink-0 snap-start">
            <button type="button" aria-haspopup="dialog" onClick={() => show(place.code)} data-city={place.code} className="cover on-deep relative isolate flex h-[440px] w-full cursor-pointer flex-col justify-end overflow-hidden rounded-[28px] bg-deep p-6 text-left text-on-deep transition-shadow hover:shadow-3 sm:h-[520px] sm:p-7">
              <span aria-hidden="true" className="card-pan absolute inset-0 -z-20"><CoverImage view={coverFor(place.code)} sizes="(min-width: 640px) 760px, 160vw" className="cover-zoom" /></span>
              <span aria-hidden="true" className="cover-shade-foot absolute inset-0 -z-10" />
              <span className="block text-[34px] font-medium leading-[1.02] tracking-[-0.035em]">{place.name}</span>
              {placeCountry(place) ? <span className="mt-1.5 block text-[16px]">{placeCountry(place)}</span> : null}
              <span className={cn("block text-[16px]", place.available ? "mt-0.5" : "mt-2.5 w-fit rounded-full bg-surface px-3 py-0.5 text-[15px] text-text")}>{!place.available ? "Not ready yet" : place.prices_available ? "Day plan and prices" : "Day plan, no prices yet"}</span>
              <span aria-hidden="true" className="absolute right-5 top-5 grid size-10 place-items-center rounded-full bg-surface text-text shadow-1"><PlusIcon className="size-5" /></span>
            </button>
          </li>
        ))}
      </CardCarousel>
      <CitySheet city={places.find((place) => place.code === open)} options={options} onClose={() => show(null)} onClosed={() => cardOf(last.current)?.focus({ preventScroll: true })} />
    </section>
  );
}
