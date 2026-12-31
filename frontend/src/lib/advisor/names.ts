import type { PlanOptionsOut } from "@/lib/api";
import { formatMoney } from "@/lib/plan/money";

/** What people call the programs the advisor knows. The API sends most of them as codes. */
const PROGRAMS: Record<string, string> = {
  "aa-aadvantage": "American AAdvantage", "accor-all": "Accor ALL", "adcb-touchpoints": "ADCB TouchPoints", "aer-lingus-avios": "Aer Lingus Avios", aeroplan: "Air Canada Aeroplan",
  "alaska-mileage-plan": "Alaska Atmos Rewards", "amex-mr-in": "Amex Membership Rewards (India)", "amex-mr-us": "Amex Membership Rewards (US)",
  "ana-mileage-club": "ANA Mileage Club", "avianca-lifemiles": "Avianca LifeMiles", "axis-atlas": "Axis Atlas", "axis-magnus": "Axis Magnus",
  "ba-avios": "British Airways Avios", "bilt-rewards": "Bilt Rewards", "capital-one-miles": "Capital One Miles", "cathay-asia-miles": "Cathay Asia Miles",
  "chase-ur": "Chase Ultimate Rewards", "citi-typ": "Citi ThankYou Points", "club-itc": "Club ITC", "emirates-nbd": "Emirates NBD Points",
  "emirates-skywards": "Emirates Skywards", "etihad-guest": "Etihad Guest", "fab-rewards": "FAB Rewards", "finnair-avios": "Finnair Avios",
  "flying-blue": "Air France-KLM Flying Blue", "hdfc-infinia": "HDFC Infinia",
  "hdfc-regalia-gold": "HDFC Regalia Gold", "hilton-honors": "Hilton Honors", "iberia-avios": "Iberia Avios", "icici-emeralde": "ICICI Emeralde",
  "ihg-one-rewards": "IHG One Rewards", "jal-mileage-bank": "JAL Mileage Bank", "jetblue-trueblue": "JetBlue TrueBlue", krisflyer: "Singapore Airlines KrisFlyer",
  "maharaja-club": "Air India Maharaja Club", "marriott-bonvoy": "Marriott Bonvoy", "qantas-ff": "Qantas Frequent Flyer", "qatar-avios": "Qatar Airways Avios",
  "sbi-cashback": "SBI Cashback", "taj-innercircle": "Taj InnerCircle", "turkish-miles-and-smiles": "Turkish Miles&Smiles",
  "turkish-miles-smiles": "Turkish Miles&Smiles", "united-mileageplus": "United MileagePlus", "virgin-atlantic": "Virgin Atlantic Flying Club",
  "world-of-hyatt": "World of Hyatt",
};

/** Points someone can hold without a card we list. Other saved balances mean nothing to the advisor. */
export const BANK_POINTS = new Set(["adcb-touchpoints", "amex-mr-in", "amex-mr-us", "axis-magnus", "bilt-rewards", "capital-one-miles", "chase-ur", "citi-typ", "emirates-nbd", "fab-rewards"]);

export function programName(id: string): string {
  return PROGRAMS[id] ?? id.replaceAll("-", " ").replace(/\b(?:adcb|hdfc|icici|sbi|idfc|rbl|hsbc|bobcard|ace|irctc|lic|nri|wow|fab|gems|au|hpcl|tvs|dmi|upi|sfb|psb|bom|icsi|xl|6e|cs)\b|\b\w/g, (part) => part.toUpperCase());
}

export function sourceName(id: string, options?: PlanOptionsOut): string {
  const card = options?.cards.find((item) => item.card_id === id);
  if (!card || PROGRAMS[id]) return programName(id);
  const bank = card.issuer.replace(/ (Bank|Card)$/, "");
  return card.display_name.startsWith(bank) ? card.display_name : `${bank} ${card.display_name}`;
}

const CODES = Object.keys(PROGRAMS).sort((a, b) => b.length - a.length).filter((id) => id.includes("-"));

/** Notes come from the server with codes and trade words in them. This changes the words, never the facts or numbers. */
export function plainNote(note: string): string {
  let text = note
    .replace(/^(?:CLARIFICATION_NEEDED|[A-Z0-9]+(?:_[A-Z0-9]+)+)(?:\s*\([^)]*\))?:\s*/g, "")
    .replace(/(\d+) ([A-Z]{3}) minor(?: units)?/g, (_, amount: string, currency: string) => formatMoney(Number(amount), currency))
    .replace(/^Hard expiry: (\d+) months from earn\/transfer\.$/, "Miles expire $1 months after you earn or move them.")
    .replace(/^Transfer lag: ~(\d+)h settlement for \w+ cards; hold space first\.$/, "Points usually take about $1 hours to arrive, so ask the airline to hold the seat first.")
    .replace(/^\d+-month hard expiry from credit date even with ongoing account activity\.$/, "Using the account does not extend that date.")
    .replace(/^Indian card transfers typically settle in (\d+)-(\d+)h\.$/, "From Indian cards, points can take $1 to $2 hours to arrive.")
    .replace(/^(?:Supports instant 1:1 Avios bridge between Finnair Plus, BA, and Qatar|Bridges 1:1 to British Airways and Qatar Airways Privilege Club)\.$/, "Avios move one for one between Finnair, British Airways and Qatar Airways.")
    .replace(/^Confirm Qsuites equipment on exact flight number \(aircraft swaps remain possible\)\.$/, "If you want a Qsuite seat, check that your flight has it. The airline can still change the plane.")
    .replace(/^Qatar Privilege Club My List restricts Burgundy\/Silver nominees to self, Family & Friends \(including children\), and up to (\d+) adult \((\d+)\+\) nominees \((\d+)-month lock, >=(\d+)d account age\); peak dates frequently price at higher Flexi tiers\.$/, "Qatar Airways limits who you can book for: yourself, family and friends, and up to $1 adults aged $2 or over. Your account must be at least $4 days old, and names stay fixed for $3 months. Busy dates often cost more Avios.")
    .replace(/^High carrier YQ surcharges typical for (\S+)\.$/, "$1 often adds high airline fees.")
    .replace(/\bUK Air Passenger Duty \(APD\) \+ heavy YQ/g, "UK departure tax and high airline fees")
    .replace(/\bYQ\/APD\b/g, "in fees and tax")
    .replace(/\bYQ\b/g, "airline fees")
    .replace(/\bT-(\d+)d?\b/g, "$1 days before")
    .replace(/(\d)h\b/g, "$1 hours");
  for (const id of CODES) text = text.replace(new RegExp(`(?<![\\w-])${id}(?![\\w-])`, "g"), PROGRAMS[id] ?? id);
  return text;
}
