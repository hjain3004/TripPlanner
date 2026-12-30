import type { PlanOptionsOut } from "@/lib/api";

type CardOption = PlanOptionsOut["cards"][number];
type CardGroup = { key: string; bank: string; cards: CardOption[] };

/** With this many cards or fewer, the whole list fits on a screen and needs no search box. */
export const SEARCH_ABOVE = 12;

/** In the order they are listed, after the country the trip starts from. */
const COUNTRIES: Record<CardOption["country"], string> = { IN: "India", AE: "UAE", US: "United States" };
const ORDER = Object.keys(COUNTRIES);

/**
 * The cards by bank, in name order. Every word typed must be in the bank's, the card's or the
 * country's name. The country is shown only when there is more than one, and it keeps a bank that
 * works in two countries apart.
 */
export function groupCards(cards: readonly CardOption[], search = "", home?: string | null): CardGroup[] {
  const place = (country: string) => (country === home ? -1 : ORDER.indexOf(country));
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  const abroad = new Set(cards.map((card) => card.country)).size > 1;
  const groups = new Map<string, CardGroup & { country: CardOption["country"] }>();
  for (const card of cards) {
    const country = COUNTRIES[card.country];
    const text = `${card.issuer} ${card.display_name} ${abroad ? country : ""}`.toLowerCase();
    if (!words.every((word) => text.includes(word))) continue;
    const key = `${card.country}:${card.issuer}`;
    const bank = abroad ? `${card.issuer}, ${country}` : card.issuer;
    const group = groups.get(key) ?? { key, bank, country: card.country, cards: [] };
    group.cards.push(card);
    groups.set(key, group);
  }
  return [...groups.values()]
    .sort((a, b) => place(a.country) - place(b.country) || a.bank.localeCompare(b.bank))
    .map(({ key, bank, cards: held }) => ({ key, bank, cards: held.sort((a, b) => a.display_name.localeCompare(b.display_name)) }));
}
