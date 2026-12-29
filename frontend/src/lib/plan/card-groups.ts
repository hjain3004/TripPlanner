import type { PlanOptionsOut } from "@/lib/api";

type CardOption = PlanOptionsOut["cards"][number];

/** With this many cards or fewer, the whole list fits on a screen and needs no search box. */
export const SEARCH_ABOVE = 12;

/** The cards by bank, in name order. Every word typed must be in the bank's or the card's name. */
export function groupCards(cards: readonly CardOption[], search = ""): { bank: string; cards: CardOption[] }[] {
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  const banks = new Map<string, CardOption[]>();
  for (const card of cards) {
    const text = `${card.issuer} ${card.display_name}`.toLowerCase();
    if (words.every((word) => text.includes(word))) banks.set(card.issuer, [...(banks.get(card.issuer) ?? []), card]);
  }
  return [...banks]
    .map(([bank, held]) => ({ bank, cards: held.sort((a, b) => a.display_name.localeCompare(b.display_name)) }))
    .sort((a, b) => a.bank.localeCompare(b.bank));
}
