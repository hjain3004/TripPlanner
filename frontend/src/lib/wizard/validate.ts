import type { PlaceOption, PlanOptionsOut } from "@/lib/api";
import { nightsBetween } from "@/lib/plan/dates";

export interface TripBasics {
  origin: string;
  destination: string;
  startDate: string;
  endDate: string;
  travelers: number | null;
}

export type BasicsErrors = Partial<Record<keyof TripBasics, string>>;

type Limits = Pick<PlanOptionsOut, "origins" | "destinations" | "min_nights" | "max_nights" | "max_travelers">;

const names = (places: PlaceOption[]) =>
  new Intl.ListFormat("en-GB", { type: "disjunction" }).format(places.map((place) => place.name));

/** What still stops this trip from being planned, in words the visitor can act on. */
export function basicsErrors(trip: TripBasics, limits: Limits, today: string): BasicsErrors {
  const errors: BasicsErrors = {};
  const origin = limits.origins.find((place) => place.code === trip.origin);
  const destination = limits.destinations.find((place) => place.code === trip.destination);
  const open = limits.destinations.filter((place) => place.available);

  if (!origin) errors.origin = `Choose where you leave from: ${names(limits.origins)}.`;
  if (!destination) errors.destination = `Choose where you are going: ${names(open)}.`;
  else if (!destination.available) {
    errors.destination = `We don't have places for ${destination.name} yet. You can plan ${names(open)}.`;
  } else if (origin && origin.code === destination.code) {
    errors.destination = "Choose a destination that is different from where you leave.";
  }

  if (!trip.startDate) errors.startDate = "Choose the day you leave.";
  else if (trip.startDate < today) errors.startDate = "That day has passed. Choose a later one.";

  const nights = nightsBetween(trip.startDate, trip.endDate);
  if (!trip.endDate) errors.endDate = "Choose the day you come back.";
  else if (nights !== null && nights <= 0) errors.endDate = "You need to come back after you leave.";
  else if (nights !== null && (nights < limits.min_nights || nights > limits.max_nights)) {
    errors.endDate = `We plan trips of ${limits.min_nights} to ${limits.max_nights} nights. This one is ${nights}.`;
  }

  if (trip.travelers === null || !Number.isInteger(trip.travelers) || trip.travelers < 1) {
    errors.travelers = "Enter at least 1 traveler.";
  } else if (trip.travelers > limits.max_travelers) {
    errors.travelers = `We can plan for up to ${limits.max_travelers} travelers.`;
  }
  return errors;
}
