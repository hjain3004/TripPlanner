import { programName } from "@/lib/advisor/names";

const CARD_NAMES: Record<string, string> = {
  "hdfc-infinia": "HDFC Infinia",
  "amex-plat-travel": "Amex Platinum Travel",
  "axis-atlas": "Axis Atlas",
  "icici-emeralde-pvt": "ICICI Emeralde Private",
  "sbi-cashback": "SBI Cashback",
  "axis-magnus": "Axis Magnus",
  "hsbc-travel": "HSBC Travel",
  "standard-chartered-ultimate": "Standard Chartered Ultimate",
  "axis-flipkart-axisbank": "Flipkart Axis Bank",
};

/** The card's name when we know it, otherwise its id written as words: cards are added without a code change. */
export function cardLabel(cardId: string): string {
  return CARD_NAMES[cardId] ?? programName(cardId.replace(/^sc-/, "standard-chartered-"));
}
