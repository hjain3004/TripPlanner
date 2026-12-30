import type { FlightPreferencesPayload } from "@/lib/api";
import { ROOMS, type Room } from "@/components/journey/inside/rooms";
import type { WizardData } from "@/lib/wizard/types";

export type Cabin = Exclude<WizardData["cabin"], "">;

/** The three seats of the seat page, and what the planner calls their cabins. */
export const CABINS: Record<Cabin, { name: string; asked: FlightPreferencesPayload["cabin"] }> = {
  economy: { name: "Economy", asked: "economy" },
  premium: { name: "Premium economy", asked: "premium_economy" },
  business: { name: "Business", asked: "business" },
};
/** The cities of the flights that planning knows, by the code it uses. */
const CODES: Record<string, string> = { singapore: "SIN", london: "LON" };
const INTERESTS = ["food", "culture", "nature", "landmark"];
const STYLES = ["budget", "balanced", "luxury"] as const;

type Linked = Partial<Pick<WizardData, "cabin" | "interests" | "budgetStyle" | "rooms">>;

/**
 * What a link into the quick form has answered already, next to `to=`: `seat=premium` from the plane
 * seats, `likes=food,nature` and `spend=luxury` from the train, `rooms=club,pool` from inside the hotels and
 * sights. Anything unknown is ignored.
 */
export function linkedAnswers(params: { get: (name: string) => string | null }): Linked {
  const seat = params.get("seat") ?? "", spend = STYLES.find((style) => style === params.get("spend"));
  const likes = INTERESTS.filter((interest) => (params.get("likes") ?? "").split(",").includes(interest));
  const asked = (params.get("rooms") ?? "").split(","), rooms = ROOMS.filter(({ id }) => asked.includes(id)).map(({ id }) => id);
  return {
    ...(Object.hasOwn(CABINS, seat) && { cabin: seat as Cabin }),
    ...(likes.length > 0 && { interests: likes }),
    ...(spend && { budgetStyle: spend }),
    ...(rooms.length > 0 && { rooms }),
  };
}

/** The way back to the form, for somebody who signs in first. */
export function quickAddress({ destination, cabin, interests, budgetStyle, rooms }: WizardData): string {
  const known = INTERESTS.filter((interest) => interests.includes(interest));
  return ["/plan?quick=1", destination && `to=${destination}`, cabin && `seat=${cabin}`, known.length > 0 && `likes=${known.join(",")}`, budgetStyle !== "balanced" && `spend=${budgetStyle}`, rooms.length > 0 && `rooms=${rooms.join(",")}`].filter(Boolean).join("&");
}

/** A planner link that takes the chosen seat along. Links to other pages stay as they are. */
export const withSeat = (href: string, seat: string): string => (seat && href.startsWith("/plan?") ? `${href}&seat=${seat}` : href);

/** A planner link that takes along the rooms and places the visitor chose, and what they say about the visitor's likes. */
export function withRooms(href: string, rooms: readonly Room[]): string {
  if (!rooms.length || !href.startsWith("/plan?")) return href;
  const likes = INTERESTS.filter((interest) => rooms.some((room) => room.likes === interest));
  return `${href}${likes.length > 0 ? `&likes=${likes.join(",")}` : ""}&rooms=${rooms.map(({ id }) => id).join(",")}`;
}

/** The chosen rooms that belong to this destination. The others wait, in case the visitor changes the city back. */
export const roomsFor = (rooms: readonly string[], destination: string): readonly Room[] => ROOMS.filter(({ id, city }) => rooms.includes(id) && CODES[city] === destination);
