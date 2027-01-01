import type { PlanOptionsOut } from "@/lib/api";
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

/** What still stops this trip from being planned, in words the visitor can act on. */
export function basicsErrors(trip: TripBasics, limits: Limits, today: string): BasicsErrors {
  const errors: BasicsErrors = {};
  const origin = limits.origins.find((place) => place.code === trip.origin);
  const destination = limits.destinations.find((place) => place.code === trip.destination);

  if (!origin) errors.origin = "Choose a town in India, the United Arab Emirates or the United States to leave from.";
  if (!destination) errors.destination = "Choose where you are going. Type any town or city in the world.";
  else if (!destination.available) {
    errors.destination = `We can't plan a trip to ${destination.name} right now. Try another place.`;
  } else if (origin && origin.code === destination.code) {
    errors.destination = "Choose a destination that is different from where you leave.";
  }

  if (!trip.startDate) errors.startDate = "Choose the day you leave.";
  else if (trip.startDate < today) errors.startDate = "That day has passed. Choose a later one.";

  const nights = nightsBetween(trip.startDate, trip.endDate);
  if (!trip.endDate) errors.endDate = "Choose the day you come back.";
  else if (nights !== null && nights <= 0) errors.endDate = "You need to come back after you leave.";
  else if (nights !== null && nights < limits.min_nights) {
    errors.endDate = `A trip needs at least ${limits.min_nights} nights. This one is ${nights}.`;
  } else if (nights !== null && nights > limits.max_nights) {
    errors.endDate = `A trip can be at most ${limits.max_nights} nights. This one is ${nights}.`;
  }

  if (trip.travelers === null || !Number.isInteger(trip.travelers) || trip.travelers < 1) {
    errors.travelers = "Enter at least 1 traveler.";
  } else if (trip.travelers > limits.max_travelers) {
    errors.travelers = `We can plan for up to ${limits.max_travelers} travelers.`;
  }
  return errors;
}
