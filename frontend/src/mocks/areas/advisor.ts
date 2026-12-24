import { http, HttpResponse, type HttpHandler } from "msw";
import type { AdvisorAskRequest, AdvisorAskResponse, AdvisorDealsRequest, AdvisorDealsResponse, LuxuryHotelStayRequest } from "@/lib/api";
import recorded from "./advisor-fixture.json";

/**
 * Mock endpoints owned by the advisor screens. These win over src/mocks/handlers.ts.
 *
 * advisor-fixture.json holds answers recorded from the real backend for a wallet of 40,000 Atlas and
 * 100,000 Infinia points. The handlers only cut them down to the cards and points in the request.
 */
const audit = recorded.audit as AdvisorAskResponse;
const roadmap = recorded.roadmap as AdvisorAskResponse;
const business = recorded.business as unknown as AdvisorDealsResponse;
const economy = recorded.economy as unknown as AdvisorDealsResponse;

const HOTEL_PROGRAMS = [["marriott", "marriott-bonvoy", "Marriott Bonvoy"], ["accor", "accor-all", "ALL - Accor Live Limitless"], ["hilton", "hilton-honors", "Hilton Honors"], ["ihg", "ihg-one-rewards", "IHG One Rewards"], ["hyatt", "world-of-hyatt", "World of Hyatt"]] as const;
/** Points in, points out: the rates the real catalog has for these cards. */
const RATES: Record<string, [number, number]> = {
  "axis-atlas>marriott-bonvoy": [1, 2], "axis-atlas>accor-all": [1, 2], "hdfc-infinia>accor-all": [2, 1],
};

function transfer(body: AdvisorAskRequest, question: string): AdvisorAskResponse | null {
  const program = HOTEL_PROGRAMS.find(([word]) => question.includes(word));
  const target = Number(/([\d,]{4,})/.exec(question)?.[1]?.replaceAll(",", ""));
  if (!program || !target || !/need|transfer/.test(question)) return null;
  const named = question.includes("atlas") ? ["axis-atlas"] : question.includes("infinia") ? ["hdfc-infinia"] : body.wallet_cards ?? [];
  const options = named.map((id) => {
    const rate = RATES[`${id}>${program[1]}`];
    const needed = rate ? Math.ceil(target / rate[1]) * rate[0] : null;
    const available = body.points_balances?.[id] ?? null;
    return {
      source_program_id: id, source_name: id, route_found: rate !== undefined, ratio_from: rate?.[0] ?? null, ratio_to: rate?.[1] ?? null, bonus_bp: 0,
      source_points_needed: needed, source_points_available: available,
      shortfall: needed !== null && available !== null ? Math.max(0, needed - available) : null,
      source_points_moved: null, points_received: null, note: null,
    };
  });
  return {
    intent_kind: "points_transfer", card_bank_active: false, groundedness_ok: true, summary_markdown: "",
    computed_result: { target_program_id: program[1], target_name: program[2], target_points: target, options, several_nights: false, hotel_price_missing: false },
    provenance_warnings: options.some((option) => option.route_found) ? [`transfer_edge:${program[1]}:needs_verification`] : [],
  };
}

export const advisorHandlers: HttpHandler[] = [
  http.post<never, AdvisorAskRequest>("*/advisor/ask", async ({ request }) => {
    const body = await request.json();
    const question = body.question.toLowerCase();
    const moved = transfer(body, question);
    if (moved) return HttpResponse.json(moved);
    if (/transfer partner|worth|wallet/.test(question)) {
      const evaluations = (audit.computed_result.evaluations as { card_id: string }[]).filter((item) => body.wallet_cards?.includes(item.card_id));
      return HttpResponse.json({ ...audit, computed_result: { ...audit.computed_result, evaluations } });
    }
    if (/hotel|marriott|hilton|hyatt/.test(question)) return HttpResponse.json({ ...roadmap, intent_kind: "hotel_arbitrage", computed_result: {} });
    const [origin = "JFK", destination = "LHR"] = body.question.match(/\b[A-Z]{3}\b/g) ?? [];
    const cabin = /business|first|premium/.exec(question)?.[0] ?? "economy";
    return HttpResponse.json({ ...roadmap, computed_result: { ...roadmap.computed_result, origin, destination, cabin } });
  }),

  http.post<never, AdvisorDealsRequest>("*/advisor/deals", async ({ request }) => {
    const body = await request.json();
    const route = `${body.origin_or_region}-${body.destination_or_region}-${body.cabin}`;
    const answer = route === "DEL-LHR-business" ? business : economy;
    const known = route === "DEL-LHR-business" || route === "DEL-SIN-economy";
    const travelers = body.travelers ?? 1;
    const deals = (known ? answer.deal_result.deals : [])
      .map((deal) => {
        const used = Object.fromEntries(Object.entries(deal.source_points_used).map(([id, points]) => [id, points * travelers]));
        const total = deal.true_effective_cost_minor * travelers;
        return {
          ...deal, travelers, source_points_used: used, miles_required: deal.miles_required * travelers, taxes_yq_minor: deal.taxes_yq_minor * travelers,
          true_effective_cost_minor: total, cash_benchmark_minor: body.cash_benchmark_minor ?? null,
          net_savings_vs_cash_minor: body.cash_benchmark_minor == null ? null : body.cash_benchmark_minor - total,
        };
      })
      .filter((deal) => Object.entries(deal.source_points_used).every(([id, points]) => (body.wallet_balances?.[id] ?? 0) >= points))
      .map((deal, index) => ({ ...deal, rank: index + 1 }));
    return HttpResponse.json({ ...answer, deal_result: { ...answer.deal_result, deals } });
  }),

  http.post<never, LuxuryHotelStayRequest>("*/advisor/hotel-arbitrage", async ({ request }) => {
    const body = await request.json();
    const rates = body.nightly_cash_rates_minor ?? [];
    const prices = body.nightly_points ?? [];
    const program = body.program_id ?? "marriott-bonvoy";
    const every = ({ "marriott-bonvoy": 5, "hilton-honors": 5, "ihg-one-rewards": 4 } as Record<string, number>)[program] ?? 0;
    const free = every && body.user_has_award_eligibility ? Math.floor(prices.length / every) : 0;
    const fees = (body.resort_fee_per_night_minor ?? 0) * rates.length;
    const cash = rates.reduce((sum, rate) => sum + rate, 0) + fees;
    const points = prices.slice(free).reduce((sum, price) => sum + price, 0);
    // Marriott charges its resort fee on points stays too; Hilton and Hyatt do not.
    const pointsFees = program === "hilton-honors" || program === "world-of-hyatt" ? 0 : fees;
    const worth = Math.round((points * (body.hotel_point_value_micro_major ?? 0)) / 10_000);
    const option = (kind: string, outlay: number, spent: number, value: number, waived: number) => ({
      option_kind: kind, cash_outlay_minor: outlay, points_spent: spent, points_opportunity_cost_minor: value, net_effective_cost_minor: outlay + value, free_nights_waived: waived,
    });
    const options = [option("cash", cash, 0, 0, 0), option("points", pointsFees, points, worth, free)]
      .sort((a, b) => a.net_effective_cost_minor - b.net_effective_cost_minor);
    return HttpResponse.json({
      kind: "luxury_stay", certificate: null,
      luxury_stay: { program_id: program, nights: rates.length, currency: "INR", best_option_kind: options[0]?.option_kind, options, provenance_warnings: [`award_stay_rule:${program}:needs_verification`] },
    });
  }),
];
