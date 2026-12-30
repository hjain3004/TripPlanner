import { z } from "zod";
import type { AdvisorAskResponse } from "@/lib/api";
import { routeIn, type Route } from "@/lib/advisor/airports";

/** `/advisor/ask` types its result as a bare object, so the parts a screen shows are checked here. */
const amount = z.number().int().nullish();

export const transferAnswer = z.object({
  target_program_id: z.string(),
  target_points: amount,
  options: z.array(z.object({
    source_program_id: z.string(),
    route_found: z.boolean(),
    bonus_bp: z.number().int().default(0),
    source_points_needed: amount,
    source_points_available: amount,
    shortfall: amount,
    source_points_moved: amount,
    points_received: amount,
    note: z.string().nullish(),
  })),
  several_nights: z.boolean().default(false),
  hotel_price_missing: z.boolean().default(false),
});
export type TransferAnswer = z.infer<typeof transferAnswer>;

export const walletCheck = z.object({
  evaluations: z.array(z.object({
    card_id: z.string(),
    target_program_id: z.string(),
    path_program_ids: z.array(z.string()),
    effective_value_micro_per_source_pt: z.number().int(),
    card_hurdle_micro: z.number().int(),
    classification: z.enum(["VALUE_GAIN", "NEAR_PARITY", "VALUE_DESTROYING"]),
    hard_expiry_warning: z.string().nullish(),
  })),
  hold_flexible_points_recommended: z.boolean(),
});
export type WalletCheck = z.infer<typeof walletCheck>;
export type PartnerValue = WalletCheck["evaluations"][number];

const flightHints = z.object({ cabin: z.enum(["economy", "premium", "business", "first"]), travel_date: z.string() });
export type Cabin = z.infer<typeof flightHints>["cabin"];

export const HOTELS = [
  { id: "marriott-bonvoy", word: "Marriott" },
  { id: "hilton-honors", word: "Hilton" },
  { id: "world-of-hyatt", word: "Hyatt" },
  { id: "ihg-one-rewards", word: "IHG" },
  { id: "accor-all", word: "Accor" },
] as const;
export type HotelId = (typeof HOTELS)[number]["id"];

export type Reading =
  | { kind: "transfer"; answer: TransferAnswer }
  | { kind: "wallet"; check: WalletCheck }
  | { kind: "needs-cards" }
  | { kind: "flight"; route: Route; cabin: Cabin; date: string }
  | { kind: "hotel"; hotel: HotelId }
  | { kind: "unclear" };

/**
 * What the visitor's question turned out to be about. The server always answers with something: a
 * question it cannot read comes back as a New York to London flight, which may not be shown as this
 * visitor's answer. A hotel question opens the hotel form, which asks for the prices it needs.
 */
export function readAnswer(question: string, response: AdvisorAskResponse, hasCards: boolean): Reading {
  const result = response.computed_result;
  switch (response.intent_kind) {
    case "points_transfer": {
      const parsed = transferAnswer.safeParse(result);
      return parsed.success && parsed.data.options.length > 0 ? { kind: "transfer", answer: parsed.data } : { kind: "unclear" };
    }
    case "wallet_audit": {
      if (!hasCards) return { kind: "needs-cards" };
      const parsed = walletCheck.safeParse(result);
      return parsed.success ? { kind: "wallet", check: parsed.data } : { kind: "unclear" };
    }
    case "hotel_arbitrage": {
      const named = HOTELS.find(({ word }) => question.toLowerCase().includes(word.toLowerCase()));
      return { kind: "hotel", hotel: named?.id ?? "marriott-bonvoy" };
    }
    case "award_roadmap":
    case "find_deals": {
      const route = routeIn(question);
      const hints = flightHints.safeParse(result);
      return route && hints.success ? { kind: "flight", route, cabin: hints.data.cabin, date: hints.data.travel_date } : { kind: "unclear" };
    }
    default:
      return { kind: "unclear" };
  }
}

export const unverified = (warnings: readonly string[] | undefined): boolean => (warnings ?? []).some((warning) => warning.endsWith("needs_verification"));

/** Months from a note such as "HARD_EXPIRY (36m): ...". */
export function expiryMonths(note: string | null | undefined): string | null {
  return /\((\d+)m\)/.exec(note ?? "")?.[1] ?? null;
}
