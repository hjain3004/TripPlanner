import {
  flightSelectionOptionsPlanningSessionsSessionIdFlightSelectionGet,
  hotelSelectionOptionsPlanningSessionsSessionIdHotelSelectionGet,
  previewFlightSelectionPlanningSessionsSessionIdFlightSelectionPreviewPost,
  previewHotelSelectionPlanningSessionsSessionIdHotelSelectionPreviewPost,
  readSessionPlanningSessionsSessionIdGet,
  type FinalReport,
  type FlightPriceObservation,
  type FlightSelectionPreviewOut,
  type HotelSelectionPreviewOut,
  type InventoryQuoteSummary,
  type PaymentStrategyRow,
  type TripSpec,
} from "@/lib/api";
import { apiClient, csrfHeaders } from "@/lib/api/client-config";
import { ApiError, failureFrom, unwrap } from "@/lib/api/failure";
import { decideChange, openWorkspace, readWorkspace } from "@/lib/plan/plan-chat-workspace";
import { formatDay } from "@/lib/plan/dates";
import { planState } from "@/lib/trips/plan-state";

export type PriceDomain = "hotel" | "flight";

const refuse = (code: string, message: string, status: number | null = 409) => new ApiError({ code, message, status });
const at = (sessionId: string) => ({ client: apiClient, path: { session_id: sessionId } });

export type Options = {
  selected: InventoryQuoteSummary | null;
  others: InventoryQuoteSummary[];
  /** Prices seen for the route that are not whole offers, so nothing can be worked out from them. */
  observations: FlightPriceObservation[];
};

/** The prices kept for this plan. Looking changes nothing, so no workspace is made for it. */
export async function readOptions(sessionId: string, report: FinalReport, domain: PriceDomain): Promise<Options> {
  try {
    if (domain === "hotel") {
      const { selected, alternatives } = unwrap(await hotelSelectionOptionsPlanningSessionsSessionIdHotelSelectionGet(at(sessionId)));
      return { selected, others: alternatives, observations: [] };
    }
    const { selected, alternatives, observations } = unwrap(await flightSelectionOptionsPlanningSessionsSessionIdFlightSelectionGet(at(sessionId)));
    return { selected, others: alternatives, observations };
  } catch (error) {
    if (failureFrom(error).code !== "WORKSPACE_NOT_INITIALIZED") throw error;
    const kept = report.travel_inventory;
    return {
      selected: kept?.[domain] ?? null,
      others: (kept?.alternatives ?? []).filter((quote) => quote.domain === domain),
      observations: domain === "flight" ? kept?.flight_observations ?? [] : [],
    };
  }
}

export const isExpired = (quote: Pick<InventoryQuoteSummary, "status" | "expires_at">, now: number) =>
  quote.status === "stale" || (quote.expires_at != null && now >= Date.parse(quote.expires_at));

/** Why this price cannot be chosen, or null when it can. The server checks again before anything changes. */
export function whyNot(quote: InventoryQuoteSummary, tripReturns: boolean, now: number): string | null {
  const { basis, scope_verified } = quote.price_scope;
  if (isExpired(quote, now)) return "This price has expired, so it can’t be chosen.";
  if (basis === "party_total" && !scope_verified) return "We can’t confirm that this price covers everyone on your trip, so it can’t be chosen.";
  if (!basis.startsWith("sample_") && basis !== "party_total") return "We don’t know what this price covers, so it can’t be chosen.";
  const legs = quote.flight_segments ?? [];
  if (quote.domain === "flight" && tripReturns && legs.length > 0 && legs.at(-1)?.destination !== legs[0]?.origin) return "This covers one way only, so it can’t be chosen for a return trip.";
  return null;
}

/** Who or what a price is for, claiming no more than was confirmed. */
export function priceCovers({ price_scope: { basis, scope_verified, travelers: guests, rooms } }: Pick<InventoryQuoteSummary, "price_scope">, travelers: number): string {
  if (basis === "sample_per_traveler_trip") return "for each traveler, sample estimate";
  if (basis === "sample_nightly_stay") return "for the stay, sample estimate";
  if (basis === "party_total" && scope_verified && guests && rooms) return `for ${guests} ${guests === 1 ? "traveler" : "travelers"} in ${rooms} ${rooms === 1 ? "room" : "rooms"}`;
  if (basis === "party_total" && scope_verified) return travelers === 1 ? "in total" : "for your whole group";
  return "what it covers isn’t confirmed";
}

type Leg = NonNullable<InventoryQuoteSummary["flight_segments"]>[number];

/** The leg that ends the way there. A return is known by coming back to where it began, after the longest stay on the ground. */
function arrival(legs: readonly Leg[]): Leg | undefined {
  const last = legs.at(-1);
  if (!last || legs[0]?.origin !== last.destination) return last;
  const ground = (index: number) => Date.parse(legs[index + 1]?.departure_at ?? "") - Date.parse(legs[index]?.arrival_at ?? "");
  return legs.slice(0, -1).reduce<{ leg: Leg | undefined; wait: number }>((most, leg, index) => (ground(index) > most.wait ? { leg, wait: ground(index) } : most), { leg: last, wait: 0 }).leg;
}

/** A flight that gets in after the plan has already started, so its first stops would be missed. */
export function landsLate(quote: InventoryQuoteSummary, trip: Pick<TripSpec, "start_date">): string | null {
  const landing = arrival(quote.flight_segments ?? [])?.arrival_at.slice(0, 10);
  if (!landing || landing <= trip.start_date) return null;
  return `This flight lands on ${formatDay(landing)}, but your plan starts on ${formatDay(trip.start_date)}. You would need to move what you planned before you land.`;
}

/** The booking terms come among the notes on a price, worded by the server. */
export function termsOf(quote: InventoryQuoteSummary): { terms: string[]; notes: string[] } {
  const all = quote.limitations ?? [];
  const isTerm = (note: string) => /^(Cancellation|Baggage|Booking offer)\b/.test(note);
  return { terms: all.filter(isTerm), notes: all.filter((note) => !isTerm(note)) };
}

type Side = { price: number; currency: string; trip: number; rewards: number; forex: number; effective: number; pay: PaymentStrategyRow[] };
/** `decisionId` is sent with the visitor's answer, so pressing again after a lost connection repeats it, not the change. */
export type Preview = { proposalId: string; decisionId: string; before: Side; after: Side; notes: string[] };

function side(from: HotelSelectionPreviewOut["after"] | FlightSelectionPreviewOut["after"]): Side {
  const [price, currency] = "hotel_amount_minor" in from ? [from.hotel_amount_minor, from.hotel_currency] : [from.flight_amount_minor, from.flight_currency];
  return { price, currency, trip: from.trip_cost_minor, rewards: from.rewards_value_minor, forex: from.forex_fees_minor, effective: from.effective_cost_minor, pay: from.payment_strategy };
}

/**
 * What choosing this price would do to the plan. The plan stays as it is until `applyChoice`, which
 * the server refuses if the plan was changed after this was worked out.
 */
export async function previewChoice(sessionId: string, shown: FinalReport, domain: PriceDomain, quoteId: string): Promise<Preview> {
  const held = await openWorkspace(sessionId);
  if (planState(held.report) !== planState(shown)) throw refuse("STALE_WORKSPACE", "The plan changed; reload and retry.");
  const session = unwrap(await readSessionPlanningSessionsSessionIdGet(at(sessionId)));
  const to = { ...at(sessionId), headers: csrfHeaders() };
  const body = { client_event_id: crypto.randomUUID(), expected_session_version: session.version, expected_workspace_version: held.version };
  const proposal = unwrap(domain === "hotel"
    ? await previewHotelSelectionPlanningSessionsSessionIdHotelSelectionPreviewPost({ ...to, body: { ...body, selection: { kind: "hotel_selection", source: "inventory_quote", quote_id: quoteId } } })
    : await previewFlightSelectionPlanningSessionsSessionIdFlightSelectionPreviewPost({ ...to, body: { ...body, selection: { kind: "flight_selection", source: "inventory_quote", quote_id: quoteId } } }));
  if (!proposal.preview) throw refuse("PREVIEW_MISSING", "The server sent no comparison.");
  const { before, after } = proposal.preview;
  return { proposalId: proposal.proposal_id, decisionId: crypto.randomUUID(), before: side(before), after: side(after), notes: after.limitations };
}

/** Applies a previewed price and returns the plan with it in. */
export async function applyChoice(sessionId: string, { proposalId, decisionId }: Preview): Promise<FinalReport> {
  await decideChange(sessionId, proposalId, true, decisionId);
  const held = await readWorkspace(sessionId).catch(() => null);
  if (!held) throw refuse("CHANGED_NOT_SHOWN", "The change was made, but the new plan could not be loaded.", null);
  return held.report;
}

/** Turns the previewed price down. The plan was never changed, so there is nothing to undo. */
export const keepCurrent = (sessionId: string, { proposalId, decisionId }: Preview): Promise<void> => decideChange(sessionId, proposalId, false, `keep-${decisionId}`);

export type ChoiceProblem = { message: string; way: "again" | "sign-in" | "reload-plan" | null };

export function choiceProblem(error: unknown, domain: PriceDomain): ChoiceProblem {
  const { code, message, status } = failureFrom(error);
  if (code === "CHANGED_NOT_SHOWN") return { message: "Your choice was applied, but we couldn’t load the new plan. Load it to see the change.", way: "reload-plan" };
  if (status === 401) return { message: "Your sign-in has expired, so the plan was not changed. Sign in again and come back to it.", way: "sign-in" };
  if (status === 404 || status === 410) return { message: "This plan is no longer here, so it can’t be changed. Make it again to get a fresh one.", way: null };
  if (code === "STALE_WORKSPACE" || code === "PROPOSAL_NOT_PENDING") return { message: "This plan was changed somewhere else, such as another tab. Load the latest version, then choose again.", way: "reload-plan" };
  if (code === "OPERATION_IN_PROGRESS") return { message: "Another change to this plan is still being made. Wait a moment and try again.", way: "again" };
  if (code === "POST_PLAN_QUOTA_EXCEEDED") return { message: "This plan has had as many changes as it can take. It stays as it is now.", way: null };
  if (code === "RATE_LIMITED" || status === 429) return { message: "Too many requests just now. Wait a minute and try again.", way: "again" };
  if (/_INVENTORY_UNAVAILABLE$/.test(code)) return { message: "The prices compared for this plan were not kept, so there is nothing else to choose from. Make the plan again to compare fresh ones.", way: null };
  if (/^STALE_.*_INVENTORY$|_EVIDENCE_STALE$/.test(code)) return { message: "These prices have expired or are for an earlier version of your trip. Make the plan again to get fresh ones.", way: null };
  if (/_IDENTITY_MISMATCH$/.test(code)) return { message: `This ${domain} doesn’t match your trip’s dates, route or travelers, so it can’t be chosen.`, way: null };
  if (/_(PRICE_NOT_ADMISSIBLE|CANDIDATE_NOT_FOUND|PAYMENT_CHANNEL_UNKNOWN|FX_UNAVAILABLE)$/.test(code)) return { message: `We can’t work out your plan’s cost with this ${domain}, so it can’t be chosen.`, way: null };
  if (status === null) return { message: "We lost the connection. Try again: a change is never made twice.", way: "again" };
  return { message: status >= 500 ? "That isn’t working right now, and the plan was not changed. Try again in a moment." : `The plan was not changed. ${message}`, way: "again" };
}
