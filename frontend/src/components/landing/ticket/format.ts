/**
 * Presentation-only helpers for the stop ticket.
 *
 * Rule 1 of CLAUDE.md: the frontend renders computed fields and never does money math.
 * Nothing in this folder may use an arithmetic operator; money is formatted by slicing the
 * decimal string of the integer minor-unit amount the report already supplies.
 */

const MONTHS: Record<string, string> = {
  "01": "Jan", "02": "Feb", "03": "Mar", "04": "Apr", "05": "May", "06": "Jun",
  "07": "Jul", "08": "Aug", "09": "Sep", "10": "Oct", "11": "Nov", "12": "Dec",
};

/** The report names cards by id only; these are display names for the two sample wallet cards. */
const CARD_LABELS: Record<string, string> = {
  "hdfc-infinia": "HDFC Infinia",
  "axis-atlas": "Axis Atlas",
  cash_only: "Cash",
};

const CHANNEL_LABELS: Record<string, string> = {
  bank_portal: "bank portal",
  direct_hotel: "direct hotel",
  direct_airline: "direct airline",
  pos_abroad: "POS abroad",
};

const EVIDENCE_KIND_LABELS: Record<string, string> = {
  sample_price: "Price assumption",
  card: "Card terms",
  earning_rule: "Earn rule",
  valuation: "Point value",
  forex: "Forex terms",
  offer: "Offer terms",
};

const grouping = new Intl.NumberFormat("en-IN");

export function currencySymbol(currency: string): string {
  const part = new Intl.NumberFormat("en-IN", { style: "currency", currency })
    .formatToParts(0)
    .find(p => p.type === "currency");
  return part?.value ?? currency;
}

/** 492000 INR minor units -> "₹4,920"; 6860 -> "₹68.60"; negatives keep a real minus sign. */
export function formatMinor(minor: number, currency: string): string {
  const digits = String(minor).replace("-", "").padStart(3, "0");
  const whole = grouping.format(BigInt(digits.slice(0, -2)));
  const fraction = digits.slice(-2);
  const sign = minor < 0 ? "−" : "";
  const body = fraction === "00" ? whole : `${whole}.${fraction}`;
  return `${sign}${currencySymbol(currency)}${body}`;
}

export function formatPoints(points: number): string {
  return grouping.format(points);
}

export function dateParts(iso: string): { day: string; month: string; year: string } {
  const [year = "", month = "", day = ""] = iso.split("-");
  return { day: String(Number(day)), month: MONTHS[month] ?? month, year };
}

export function shortDate(iso: string): string {
  const { day, month, year } = dateParts(iso);
  return `${day} ${month} ${year}`;
}

export function cardLabel(cardId: string): string {
  return CARD_LABELS[cardId] ?? cardId;
}

export function channelLabel(channel: string): string {
  return CHANNEL_LABELS[channel] ?? channel.replace(/_/g, " ");
}

export function evidenceKindLabel(kind: string): string {
  return EVIDENCE_KIND_LABELS[kind] ?? kind.replace(/_/g, " ");
}
