import type { FlightPreferencesPayload, PlanOptionsOut } from "@/lib/api";
import { exactPlace, linkedDestination } from "@/lib/plan/places";
import type { WizardData } from "@/lib/wizard/types";

export type Cabin = Exclude<WizardData["cabin"], "">;

/** The three seats of the seat page, and what the planner calls their cabins. */
export const CABINS: Record<Cabin, { name: string; asked: FlightPreferencesPayload["cabin"] }> = {
  economy: { name: "Economy", asked: "economy" },
  premium: { name: "Premium economy", asked: "premium_economy" },
  business: { name: "Business", asked: "business" },
};
const INTERESTS = ["food", "culture", "nature", "landmark"];
const STYLES = ["budget", "balanced", "luxury"] as const;

type Linked = Partial<Pick<WizardData, "origin" | "cabin" | "interests" | "budgetStyle">>;

/**
 * What a link into the quick form has answered already, next to `to=`: `leaving=DEL` for the origin,
 * `seat=premium` from the plane seats, `likes=food,nature` and `spend=luxury` from the train.
 * Anything unknown is ignored. `from=` is taken: it names the film whose last picture stays behind the form.
 */
export function linkedAnswers(params: { get: (name: string) => string | null }): Linked {
  const leaving = params.get("leaving")?.trim() ?? "";
  const seat = params.get("seat") ?? "", spend = STYLES.find((style) => style === params.get("spend"));
  const likes = INTERESTS.filter((interest) => (params.get("likes") ?? "").split(",").includes(interest));
  return {
    ...(leaving && { origin: leaving }),
    ...(Object.hasOwn(CABINS, seat) && { cabin: seat as Cabin }),
    ...(likes.length > 0 && { interests: likes }),
    ...(spend && { budgetStyle: spend }),
  };
}

/** The address with the departure city in it, so that a refresh keeps it. Everything else stays as it was. */
export function withLeaving(search: string, origin: string): string {
  const params = new URLSearchParams(search);
  if (origin) params.set("leaving", origin);
  else params.delete("leaving");
  return params.toString();
}

/** Which link this is. The form writes the departure city into the address itself, and that is not a new link. */
export const linkIdentity = (search: string) => withLeaving(search, "");

/** The form as a link fills it in, or null when the link changes nothing. `first` is false for a link followed while the form is open. */
export function answersFromLink(wizard: WizardData, params: URLSearchParams, options: Pick<PlanOptionsOut, "origins" | "destinations">, first: boolean): WizardData | null {
  if (first && wizard.destination) return null; // back at a form that was filled in before
  const { origin: leaving, ...answers } = linkedAnswers(params);
  const origin = wizard.origin ? "" : exactPlace(options.origins, leaving ?? "")?.code ?? "";
  const destination = linkedDestination(options.destinations, params.get("to"));
  if (!origin && !destination && Object.keys(answers).length === 0) return null;
  return { ...wizard, ...answers, ...(origin && { origin }), ...(destination && { destination }) };
}

/** The way back to the form, for somebody who signs in first. */
export function quickAddress({ origin, destination, cabin, interests, budgetStyle }: WizardData): string {
  const known = INTERESTS.filter((interest) => interests.includes(interest));
  return ["/plan?quick=1", origin && `leaving=${origin}`, destination && `to=${destination}`, cabin && `seat=${cabin}`, known.length > 0 && `likes=${known.join(",")}`, budgetStyle !== "balanced" && `spend=${budgetStyle}`].filter(Boolean).join("&");
}

/** A planner link that takes the chosen seat along. Links to other pages stay as they are. */
export const withSeat = (href: string, seat: string): string => (seat && href.startsWith("/plan?") ? `${href}&seat=${seat}` : href);
