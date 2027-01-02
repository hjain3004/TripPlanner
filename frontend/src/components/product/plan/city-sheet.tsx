"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { XIcon } from "lucide-react";
import { Dialog as DialogPrimitive } from "radix-ui";
import { CoverImage } from "@/components/product/city-cover";
import { TrustChip } from "@/components/product/trust-chip";
import { Button } from "@/components/ui/button";
import { searchPlacesPlacesSearchPost, type PlanOptionsOut } from "@/lib/api";
import { apiClient } from "@/lib/api/client-config";
import { unwrap } from "@/lib/api/failure";
import { carryPicture } from "@/lib/motion/carry-picture";
import { placeCountry } from "@/lib/plan/places";
import { coverFor } from "@/lib/scenes/scenes";

type City = PlanOptionsOut["destinations"][number];

/** One city over the whole window: its picture, what the planner knows there, and the way into the form. */
export function CitySheet({ city, options, onClose, onClosed }: { city: City | undefined; options: PlanOptionsOut; onClose: () => void; /** Puts the keyboard back on the card that was opened. */ onClosed: () => void }) {
  return (
    <DialogPrimitive.Root open={city !== undefined} onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogPrimitive.Portal>
        {city ? (
          <DialogPrimitive.Content aria-describedby={undefined} onCloseAutoFocus={(event) => { event.preventDefault(); onClosed(); }} data-carries="" data-testid="city-sheet" className="city-open on-deep fixed inset-0 z-50 overflow-y-auto bg-deep text-on-deep outline-none">
            <div className="relative isolate flex min-h-full">
              <CoverImage view={coverFor(city.code)} eager className="-z-20" />
              <div aria-hidden="true" className="cover-shade absolute inset-0 -z-10" />
              <div className="mx-auto grid w-full max-w-[1240px] content-end items-end gap-x-16 gap-y-8 px-5 pb-8 pt-28 sm:px-8 sm:pb-14 lg:grid-cols-[minmax(0,1fr)_minmax(0,440px)]">
                <div className="sheet-rise">
                  <DialogPrimitive.Title className="font-display display-hero text-[56px] leading-[0.98] sm:text-[88px]">{city.name}</DialogPrimitive.Title>
                  {placeCountry(city) ? <p className="mt-2 text-[21px] font-medium">{placeCountry(city)}</p> : null}
                  {city.available ? (
                    <>
                      <p className="mt-4 max-w-[40ch] text-[18px] leading-[1.5] sm:text-[21px]">{city.prices_available ? "Get a day plan with prices" : "Get a day plan, without prices for now"}, for {options.min_nights} to {options.max_nights} nights.</p>
                      <Button asChild size="lg" variant="cover" className="mt-7"><Link href={`/plan?quick=1&to=${encodeURIComponent(city.code)}`} onClick={carryPicture} transitionTypes={["carry"]}>Plan a trip to {city.name}</Link></Button>
                    </>
                  ) : (
                    <>
                      <p className="mt-4 max-w-[40ch] text-[18px] leading-[1.5] sm:text-[21px]">Not ready yet. Cardinerary can&rsquo;t plan a trip here for now.</p>
                      <Button size="lg" variant="cover" className="mt-7" onClick={onClose}>Back to the cities</Button>
                    </>
                  )}
                </div>
                {city.available ? <Places city={city} /> : null}
              </div>
            </div>
            <DialogPrimitive.Close asChild>
              <Button variant="outline" size="icon-lg" aria-label="Close" className="fixed right-5 top-5 rounded-full border-transparent shadow-2 sm:right-8"><XIcon /></Button>
            </DialogPrimitive.Close>
          </DialogPrimitive.Content>
        ) : null}
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

/** A few places from the planner's own list. Without them the sheet simply says less. */
function Places({ city }: { city: City }) {
  const { data } = useQuery({
    queryKey: ["workspace", "city-places", city.code],
    staleTime: 5 * 60_000,
    queryFn: async () => unwrap(await searchPlacesPlacesSearchPost({ client: apiClient, body: { destination: city.code, limit: 4 } })),
  });
  if (!data || data.results.length === 0) return null;
  return (
    <section aria-labelledby="city-places" className="sheet-rise rounded-xl bg-surface p-6 text-text shadow-3 [--rise-wait:var(--dur-leave)] sm:p-7">
      <h3 id="city-places" className="text-[20px] font-semibold tracking-[-0.018em]">Places a plan can include</h3>
      <ul className="mt-3 divide-y divide-border">
        {data.results.map((place) => (
          <li key={place.poi_id} className="py-3">
            <p className="text-[17px] font-semibold leading-snug">{place.name}</p>
            <p className="text-[15px] text-text-muted">{[KINDS[place.category] ?? place.category, areaName(place.area)].filter(Boolean).join(", ")}</p>
          </li>
        ))}
      </ul>
      {data.results.some((place) => place.evidence.needs_verification) ? <div className="mt-3"><TrustChip variant="needs-verification" label="Place details not verified" /></div> : null}
    </section>
  );
}

const KINDS: Partial<Record<string, string>> = { food: "Food", landmark: "Landmark", nature: "Nature", culture: "Culture", kids: "Good with children", attractions: "Attraction", attraction: "Sight", museum: "Museum", park: "Park", restaurant: "Restaurant", cafe: "Café", food_court: "Food hall" };

/** "marina_bay" as a person would write it. An area we cannot name says nothing, so it is left out. */
function areaName(area: string): string | null {
  if (area.includes(":") || area === "Unknown" || area.startsWith("Elsewhere in ")) return null;
  return area.split("_").map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(" ");
}
