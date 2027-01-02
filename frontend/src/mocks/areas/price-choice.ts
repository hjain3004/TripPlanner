import { http, HttpResponse, type HttpHandler } from "msw";
import type { FinalReport, InventoryQuoteSummary, SaveTripIn } from "@/lib/api";
import { planState } from "@/lib/trips/plan-state";
import { mswSessionReport } from "./workspace";

/**
 * Choosing another flight or hotel for a plan made under mocks. The plan's workspace is the one in
 * workspace.ts; this adds the prices to compare, their previews, and what applying one does.
 * Every price here is invented and marked as a sample.
 */
type Domain = "hotel" | "flight";
/** `before`: the plan each preview was worked out from. */
const offered = new Map<string, { domain: Domain; quoteId: string; before: string }>();
const PREFIX = "msw-plan-";

const problem = (status: number, code: string, message: string) => HttpResponse.json({ detail: { code, message } }, { status });
const stale = () => problem(409, "STALE_WORKSPACE", "The plan changed; reload and retry.");
const heldReport = (id: string) => mswSessionReport(id) as unknown as FinalReport;
/** The workspace as workspace.ts answers for it: refused while there is none. */
const workspace = (request: Request, id: string) => fetch(request.url.replace(/\/(planning|account)\/.*$/, `/planning/sessions/${id}/workspace`));

const sampleHotel = (id: string, name: string, minor: number, extra: Partial<InventoryQuoteSummary> = {}): InventoryQuoteSummary => ({
  domain: "hotel", quote_id: id, provider_id: "sample_travel_adapter", provider_quote_id: id, property_name: name, room_name: null, flight_segments: [],
  status: "estimated", needs_verification: true, source_url: null, deep_link_url: null, attribution: "Cardinerary sample fixture data (not real inventory)",
  retrieved_at: "2026-08-01T00:00:00Z", expires_at: null, completeness: "taxes_uncertain", source_amount_minor: minor, source_currency: "INR", converted_amount_minor: null,
  price_scope: { basis: "sample_nightly_stay", scope_verified: true, travelers: 2, rooms: 1 }, selected: false, alternative: true,
  limitations: ["Cancellation: terms not supplied; check before booking."], ...extra,
});

/** Gives a mock plan a hotel and others to compare it with. */
export function withPriceOptions(report: FinalReport): FinalReport {
  if (!report.travel_inventory || report.travel_inventory.hotel) return report;
  return {
    ...report,
    travel_inventory: {
      ...report.travel_inventory,
      hotel: sampleHotel("sample-hotel-001", "Sample Harbour Hotel", 4800000, { selected: true, alternative: false, converted_amount_minor: 4800000 }),
      alternatives: [
        sampleHotel("sample-hotel-002", "Sample Garden Hotel", 3600000),
        sampleHotel("sample-hotel-003", "Sample Expired Hotel", 3000000, { status: "stale", expires_at: "2026-08-01T00:15:00Z" }),
      ],
    },
  };
}

const mine = (id: unknown): id is string => typeof id === "string" && id.startsWith(PREFIX);
const computed = (domain: "hotel" | "flight", report: FinalReport, amount: number) => ({
  [`${domain}_amount_minor`]: amount, [`${domain}_currency`]: "INR", trip_cost_minor: report.budget_totals.gross_minor, rewards_value_minor: report.budget_totals.rewards_value_minor,
  forex_fees_minor: report.budget_totals.forex_fees_minor, effective_cost_minor: report.budget_totals.effective_cost_minor, payment_strategy: report.payment_strategy ?? [], assumptions: [], limitations: [],
});

/** The plan with one of its other sample prices in it. The rest of the figures are left as they were. */
function swapped(report: FinalReport, domain: "hotel" | "flight", quoteId: string): FinalReport {
  const kept = report.travel_inventory!;
  const chosen = kept.alternatives!.find((quote) => quote.quote_id === quoteId)!;
  const previous = kept[domain];
  return {
    ...report,
    [`${domain}_selection`]: { source: "inventory_quote", quote_id: quoteId },
    freshness: { ...report.freshness, edit_count: (report.freshness?.edit_count ?? 0) + 1, prose: "stale" },
    travel_inventory: {
      ...kept,
      [domain]: { ...chosen, selected: true, alternative: false, converted_amount_minor: chosen.source_amount_minor },
      alternatives: [...(previous ? [{ ...previous, selected: false, alternative: true }] : []), ...kept.alternatives!.filter((quote) => quote !== chosen)],
    },
  } as FinalReport;
}

const options = (domain: Domain) => http.get(`*/planning/sessions/:sessionId/${domain}-selection`, async ({ params, request }) => {
  if (!mine(params.sessionId)) return undefined;
  const held = await workspace(request, params.sessionId);
  if (!held.ok) return held;
  const kept = heldReport(params.sessionId).travel_inventory;
  return HttpResponse.json({ request: {}, selected: kept?.[domain] ?? null, alternatives: (kept?.alternatives ?? []).filter((quote) => quote.domain === domain), ...(domain === "flight" ? { observations: kept?.flight_observations ?? [] } : {}), limitations: [] });
});

const previews = (domain: Domain) => http.post(`*/planning/sessions/:sessionId/${domain}-selection/preview`, async ({ params, request }) => {
  if (!mine(params.sessionId)) return undefined;
  const { selection, ...body } = (await request.json()) as { selection: { quote_id: string } };
  const report = heldReport(params.sessionId);
  const quote = report?.travel_inventory?.alternatives?.find((item) => item.quote_id === selection.quote_id);
  if (!quote) return problem(422, `${domain.toUpperCase()}_CANDIDATE_NOT_FOUND`, "That is not in the retained inventory.");
  const made = await fetch(request.url.replace(/[^/]+\/preview$/, "actions"), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...body, action: selection }) });
  if (!made.ok) return made;
  const proposal = (await made.json()) as { proposal_id: string };
  offered.set(proposal.proposal_id, { domain, quoteId: quote.quote_id, before: planState(report) });
  const now = report.travel_inventory?.[domain]?.converted_amount_minor ?? 0;
  const limitations = ["Demo data: only the price itself changes here. The trip totals are not worked out again."];
  return HttpResponse.json({ ...proposal, preview: { before: computed(domain, report, now), after: { ...computed(domain, report, quote.source_amount_minor), limitations }, selection } });
});

/** Swaps the price in, then lets workspace.ts record the approval as it does any other. */
const applying = http.post("*/planning/sessions/:sessionId/actions/:proposalId/approve", ({ params }) => {
  const choice = offered.get(String(params.proposalId));
  if (!mine(params.sessionId) || !choice) return undefined;
  const report = heldReport(params.sessionId);
  if (planState(report) !== choice.before) return stale();
  Object.assign(report, swapped(report, choice.domain, choice.quoteId));
  offered.delete(String(params.proposalId));
  return undefined;
});

/** As on the server, a plan held by a workspace is saved only by naming the version of it on screen. */
const saving = (path: string) => http.post(path, async ({ request }) => {
  const body = (await request.clone().json()) as SaveTripIn;
  if (!mine(body.session_id)) return undefined;
  const answer = await workspace(request, body.session_id);
  if (!answer.ok) return undefined;
  const held = (await answer.json()) as { version: number; current_result_id: string };
  if (!body.source_result_id) return problem(409, "WORKSPACE_REVIEW_REQUIRED", "Select the accepted post-plan result before saving.");
  return body.source_result_id === held.current_result_id && body.expected_workspace_version === held.version ? undefined : stale();
});

/** Mock endpoints for comparing and choosing prices. These come before workspace.ts and handlers.ts. */
export const priceChoiceHandlers: HttpHandler[] = [
  options("hotel"), options("flight"), previews("hotel"), previews("flight"), applying,
  saving("*/account/trips"), saving("*/account/trips/:tripId/revisions"),
];
