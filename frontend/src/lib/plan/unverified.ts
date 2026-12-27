import { cardLabel } from "@/lib/plan/card-names";

/** What the server calls the facts behind a plan, in words. */
const KINDS: Record<string, string> = {
  card: "Card details", rule: "Reward rate", valuation: "Point value", offer: "Offer", flight: "Flight price", hotel: "Hotel price",
  award: "Award price", award_stay_rule: "Award night price", transfer: "Transfer rate", transfer_edge: "Transfer rate", fx: "Exchange rate", poi: "Place details",
};

/** An id such as "klook-visa-offer" the way a person would write it. */
export const idWords = (id: string) => id.replace(/-val$/, "").replace(/[-_]+/g, " ").replace(/\b(hdfc|sbi|icici|del|bom|sin|sg|fx)\b/g, (part) => part.toUpperCase()).replace(/^\w/, (letter) => letter.toUpperCase());

/**
 * "card axis-atlas needs_verification" as what it is about and which one. Only the wording changes: every
 * unchecked fact keeps its own line, and a flag we cannot read is shown exactly as it came.
 */
export function unverifiedFact(flag: string): { kind: string; which: string } | null {
  const match = /^([a-z_]+)[\s:]+(.+?)[\s:]+needs_verification$/.exec(flag.trim());
  const kind = match?.[1] ? KINDS[match[1]] : undefined;
  return kind && match?.[2] ? { kind, which: match[1] === "card" && cardLabel(match[2]) !== match[2] ? cardLabel(match[2]) : idWords(match[2]) } : null;
}

const CHANNELS: Record<string, string> = {
  direct_airline: "on the airline's website", direct_hotel: "on the hotel's website", direct_car_rental: "on the car company's website",
  ota_generic: "on a travel booking site", bank_portal: "on the bank's travel site", pos_abroad: "paid at your destination", pos_domestic: "paid at home",
};

/** Where to pay, as it follows the name of the thing being paid for. */
export const payWhere = (channel: string) => CHANNELS[channel] ?? channel.replaceAll("_", " ");
