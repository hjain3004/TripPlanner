import type { FlightPreferencesPayload } from "@/lib/api";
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

type Linked = Partial<Pick<WizardData, "cabin" | "interests" | "budgetStyle">>;

/**
 * What a link into the quick form has answered already, next to `to=`: `seat=premium` from the plane
 * seats, `likes=food,nature` and `spend=luxury` from the train. Anything unknown is ignored.
 */
export function linkedAnswers(params: { get: (name: string) => string | null }): Linked {
  const seat = params.get("seat") ?? "", spend = STYLES.find((style) => style === params.get("spend"));
  const likes = INTERESTS.filter((interest) => (params.get("likes") ?? "").split(",").includes(interest));
  return {
    ...(Object.hasOwn(CABINS, seat) && { cabin: seat as Cabin }),
    ...(likes.length > 0 && { interests: likes }),
    ...(spend && { budgetStyle: spend }),
  };
}

/** The way back to the form, for somebody who signs in first. */
export function quickAddress({ destination, cabin, interests, budgetStyle }: WizardData): string {
  const known = INTERESTS.filter((interest) => interests.includes(interest));
  return ["/plan?quick=1", destination && `to=${destination}`, cabin && `seat=${cabin}`, known.length > 0 && `likes=${known.join(",")}`, budgetStyle !== "balanced" && `spend=${budgetStyle}`].filter(Boolean).join("&");
}

/** A planner link that takes the chosen seat along. Links to other pages stay as they are. */
export const withSeat = (href: string, seat: string): string => (seat && href.startsWith("/plan?") ? `${href}&seat=${seat}` : href);
