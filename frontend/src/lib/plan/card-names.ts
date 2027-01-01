import { programName } from "@/lib/advisor/names";

/** What a plan names in place of a card when none could be picked. */
const NO_CARD = "cash_only";

const CARD_NAMES: Record<string, string> = {
  [NO_CARD]: "Cash or any card",
  "hdfc-infinia": "HDFC Infinia",
  "amex-plat-travel": "Amex Platinum Travel",
  "axis-atlas": "Axis Atlas",
  "icici-emeralde-pvt": "ICICI Emeralde Private",
  "sbi-cashback": "SBI Cashback",
  "axis-magnus": "Axis Magnus",
  "hsbc-travel": "HSBC Travel",
  "standard-chartered-ultimate": "Standard Chartered Ultimate",
  "axis-flipkart-axisbank": "Flipkart Axis Bank",
  "bofa-air-france-klm": "Bank of America Air France KLM",
  "bofa-royal-one": "Bank of America Royal ONE",
  "bofa-royal-one-plus": "Bank of America Royal ONE Plus",
  "capital-one-quicksilverone": "Capital One QuicksilverOne",
  "capital-one-ventureone": "Capital One VentureOne",
  "citi-aadvantage-mileup": "Citi AAdvantage MileUp",
  "citi-att-points-plus": "Citi AT&T Points Plus",
  "amex-us-platinum": "Amex Platinum (US)",
  "amex-us-gold": "Amex Gold (US)",
  "amex-us-green": "Amex Green (US)",
  "amex-platinum-travel-in": "Amex Platinum Travel (India)",
  "kotak-air-plus": "Kotak Air+",
};

/** The card's name when we know it, otherwise its id written as words: cards are added without a code change. */
export function cardLabel(cardId: string): string {
  return CARD_NAMES[cardId] ?? programName(cardId.replace(/^sc-/, "standard-chartered-").replace(/^hsbc-ae-/, "hsbc-")).replace(/^Amex Us /, "Amex ").replace(/^Indusind /, "IndusInd ").replace(/^Enbd /, "Emirates NBD ").replace(/^Bofa /, "Bank of America ").replace(/^Citi Aadvantage /, "Citi AAdvantage ").replace(/^Discover It /, "Discover it ");
}

/** What to do at the till for one thing in the plan. */
export function payWith(cardId: string): string {
  return cardId === NO_CARD ? "Pay with cash or any card" : `Use ${cardLabel(cardId)} here`;
}

/** The button that opens the reason, and its full name for a screen reader. */
export function whyPayWith(cardId: string, name: string): { text: string; label: string } {
  return cardId === NO_CARD
    ? { text: "Why?", label: `Why pay with cash or any card for ${name}` }
    : { text: "Why this card?", label: `Why use ${cardLabel(cardId)} for ${name}` };
}
