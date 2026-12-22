import type { PlaceOption, PlanOptionsOut, TripSummaryOut } from "@/lib/api";
import { placeName } from "@/lib/plan/places";

type NamedTrip = Pick<TripSummaryOut, "title" | "origin_city" | "destination_city" | "start_date">;

export function allPlaces(options: PlanOptionsOut | undefined): PlaceOption[] {
  return [...(options?.destinations ?? []), ...(options?.origins ?? [])];
}

/** The visitor's own title, or the two cities by name when the server made the title up from codes. */
export function tripName(trip: NamedTrip, places: PlaceOption[]): string {
  const automatic = `${trip.origin_city} → ${trip.destination_city} · ${trip.start_date}`;
  if (trip.title !== automatic) return trip.title;
  return `${placeName(places, trip.origin_city)} to ${placeName(places, trip.destination_city)}`;
}

/** A moment the server recorded, as the visitor's own calendar day: "14 Dec 2026". */
export function savedDay(iso: string, timeZone?: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "an unknown date";
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone }).format(date);
}

const DAY_MS = 86_400_000;

/** How old a saved plan is, in words. */
export function ageInWords(iso: string, now: Date): string {
  const days = Math.floor((now.getTime() - new Date(iso).getTime()) / DAY_MS);
  if (!Number.isFinite(days) || days < 1) return "today";
  if (days === 1) return "yesterday";
  if (days < 60) return `${days} days ago`;
  return `${Math.floor(days / 30)} months ago`;
}
