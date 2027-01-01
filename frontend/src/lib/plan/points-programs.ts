import type { PlanOptionsOut } from "@/lib/api";
import { SEARCH_ABOVE } from "@/lib/plan/card-groups";

type Program = PlanOptionsOut["points_programs"][number];

/** The points a card earns: its own program, or else the ones named after its bank. */
function earnedBy(card: PlanOptionsOut["cards"][number], programs: readonly Program[]): Program[] {
  const own = programs.filter((program) => program.program_id === card.card_id);
  if (own.length > 0) return own;
  const bank = `${card.issuer.replace(/ Bank$/, "")} `.toLowerCase();
  return programs.filter((program) => program.display_name.toLowerCase().startsWith(bank));
}

/**
 * Which points boxes to show. A short list is shown whole. In a long one, a search shows what it
 * finds; without a search, only the chosen cards' points and the boxes already used (`kept`).
 */
export function programsShown(programs: readonly Program[], { cards, chosen, kept, search }: {
  cards: PlanOptionsOut["cards"]; chosen: readonly string[]; kept: readonly string[]; search: string;
}): Program[] {
  if (programs.length <= SEARCH_ABOVE) return [...programs];
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  if (words.length > 0) return programs.filter((program) => words.every((word) => program.display_name.toLowerCase().includes(word)));
  const wanted = new Set([...kept, ...cards.filter((card) => chosen.includes(card.card_id)).flatMap((card) => earnedBy(card, programs).map((program) => program.program_id))]);
  return programs.filter((program) => wanted.has(program.program_id));
}

/** "500 KrisFlyer points", without repeating the word when the name already has it. */
export function balanceText(balance: number, name: string): string {
  return `${balance.toLocaleString("en-IN")} ${name}${/\b(?:points|miles)\b/i.test(name) ? "" : " points"}`;
}
