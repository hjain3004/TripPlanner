import { z } from "zod";
import type { PlanJobStatus } from "./generated/types.gen";

const stageEnum = z.enum([
  "intake",
  "itinerary",
  "costing",
  "optimizing",
  "transfer",
  "critic",
  "explaining",
]);

const sectionStateEnum = z.enum(["fresh", "stale", "recomputed"]);

export const sectionFreshnessSchema = z.object({
  budget: sectionStateEnum.optional(),
  payment_strategy: sectionStateEnum.optional(),
  itinerary: sectionStateEnum.optional(),
  prose: sectionStateEnum.optional(),
  critic_verdict: sectionStateEnum.optional(),
  edit_count: z.number().int().optional(),
});

const jobErrorSchema = z.object({
  code: z.string(),
  message: z.string(),
  trace_id: z.string(),
});

const regionCapabilitySchema = z.object({
  region: z.string(),
  catalog_status: z.enum(["active", "absent", "provisioning", "stale"]),
  place_count: z.number().int(),
  budget_supported: z.boolean(),
  known_gaps: z.array(z.string()),
});

const priceScopeSchema = z.object({
  basis: z.enum(["sample_per_traveler_trip", "sample_nightly_stay", "party_total", "unknown"]),
  scope_verified: z.boolean(),
  travelers: z.number().int().positive().optional().nullable(),
  rooms: z.number().int().positive().optional().nullable(),
});

// The hotel chain's own points program. Nobody has checked it, so a verified one is refused.
const hotelLoyaltySchema = z.object({
  program_id: z.string(), program_name: z.string(), matched_brand: z.string(),
  direct_points: z.number().int().nonnegative().optional().nullable(),
  message: z.string(),
  source_url: z.string().url().startsWith("https://").optional().nullable(),
  last_verified: z.string(), confidence: z.number(),
  needs_verification: z.literal(true).optional(),
});

const inventoryQuoteSchema = z.object({
  domain: z.enum(["flight", "hotel"]),
  quote_id: z.string(),
  provider_id: z.string(),
  provider_quote_id: z.string().optional().nullable(),
  property_name: z.string().optional().nullable(),
  room_name: z.string().optional().nullable(),
  flight_segments: z.array(z.object({
    origin: z.string(), destination: z.string(), departure_at: z.string(), arrival_at: z.string(),
    marketing_airline: z.string(), operating_airline: z.string().optional().nullable(),
    flight_number: z.string(), cabin: z.string(), duration_min: z.number().int().positive(),
  })).optional(),
  status: z.enum(["live", "cached", "estimated", "stale", "verify_required"]),
  needs_verification: z.boolean(),
  source_url: z.string().url().optional().nullable(),
  deep_link_url: z.string().url().optional().nullable(),
  attribution: z.string().optional().nullable(),
  retrieved_at: z.string(),
  expires_at: z.string().optional().nullable(),
  completeness: z.enum(["complete", "taxes_uncertain", "fees_uncertain", "partial"]),
  source_amount_minor: z.number().int().nonnegative(),
  source_currency: z.string().length(3),
  converted_amount_minor: z.number().int().nonnegative().optional().nullable(),
  price_scope: priceScopeSchema,
  selected: z.boolean(),
  alternative: z.boolean(),
  limitations: z.array(z.string()),
  hotel_loyalty: hotelLoyaltySchema.optional().nullable(),
}).superRefine((quote, ctx) => {
  if (quote.provider_id.startsWith("sample_") && quote.status === "live") {
    ctx.addIssue({ code: z.ZodIssueCode.custom, message: "Sample evidence cannot claim live status" });
  }
});

const flightObservationSchema = z.object({
  id: z.string(), origin: z.string(), destination: z.string(),
  depart_date: z.string(), return_date: z.string().optional().nullable(),
  cabin: z.enum(["economy", "premium", "business", "first"]).optional().nullable(),
  stops: z.number().int().nonnegative().optional().nullable(),
  observed_total_minor: z.number().int().nonnegative(), currency: z.string().length(3),
  observed_at: z.string(), itinerary_detail: z.enum(["route_only", "partial"]),
  is_bookable: z.literal(false),
  carrier_name: z.string().optional().nullable(),
  outbound_departure_local: z.string().optional().nullable(),
  outbound_arrival_local: z.string().optional().nullable(),
  price_scope: z.enum(["one_way_total", "round_trip_total", "unknown"]),
  return_itinerary_confirmed: z.boolean(),
  evidence: z.object({
    provider_id: z.string(), provider_quote_id: z.string().optional().nullable(),
    source_url: z.string().url().optional().nullable(),
    deep_link_url: z.string().url().optional().nullable(),
    retrieved_at: z.string(), expires_at: z.string().optional().nullable(),
    status: z.enum(["cached", "estimated", "stale", "verify_required"]),
    cache_age_seconds: z.number().int().nonnegative().optional().nullable(),
    terms_version: z.string(), attribution: z.string().optional().nullable(),
    completeness: z.enum(["complete", "taxes_uncertain", "fees_uncertain", "partial"]),
    needs_verification: z.boolean(), notes: z.array(z.string()),
  }),
});

// Award seats seen earlier: reference only, so a "live" or verified row is refused.
const pointRouteSchema = z.object({
  source_id: z.string(), source_name: z.string(),
  points_needed: z.number().int().positive(),
  balance: z.number().int().nonnegative().optional().nullable(),
  enough: z.boolean().optional().nullable(),
  already_there: z.number().int().nonnegative().optional(),
  via_name: z.string().optional().nullable(),
  rate_last_day: z.string().optional().nullable(),
  provenance: z.array(z.object({
    source_url: z.string().optional().nullable(), source_type: z.string(), last_verified: z.string(),
    verified_by: z.string(), needs_verification: z.boolean(), confidence: z.number(), notes: z.string().optional().nullable(),
  })).optional(),
});

const awardSightingSchema = z.object({
  sighting_id: z.string(), provider_id: z.string(),
  program_id: z.string(), program_name: z.string(),
  origin: z.string(), destination: z.string(), depart_date: z.string(),
  cabin: z.enum(["economy", "premium", "business", "first"]),
  travelers: z.number().int().positive(),
  seats_seen: z.number().int().nonnegative().optional().nullable(),
  points_total: z.number().int().positive(),
  fees_minor: z.number().int().nonnegative().optional().nullable(),
  fees_currency: z.string().length(3).optional().nullable(),
  stops: z.number().int().nonnegative().optional().nullable(),
  flight_numbers: z.string().optional().nullable(),
  departs_local: z.string().optional().nullable(),
  arrives_local: z.string().optional().nullable(),
  total_minutes: z.number().int().positive().optional().nullable(),
  long_layover_airport: z.string().optional().nullable(),
  long_layover_minutes: z.number().int().positive().optional().nullable(),
  point_routes: z.array(pointRouteSchema).optional().nullable(),
  last_seen_at: z.string(), retrieved_at: z.string(),
  status: z.enum(["cached", "stale"]),
  needs_verification: z.literal(true),
  source_url: z.string().url().startsWith("https://").optional().nullable(),
  attribution: z.string().optional().nullable(),
});

const travelInventorySchema = z.object({
  // Which state of the plan this is: an edit must name the one it was made on.
  inventory_revision: z.number().int().positive().optional(),
  flight: inventoryQuoteSchema.optional().nullable(),
  hotel: inventoryQuoteSchema.optional().nullable(),
  alternatives: z.array(inventoryQuoteSchema).optional(),
  flight_observations: z.array(flightObservationSchema).optional(),
  rental_discoveries: z.array(z.object({
    provider_id: z.literal("openbnb"), listing_id: z.string().nullable().optional(),
    title: z.string().nullable().optional(), reason: z.string(),
    advertised_nightly_minor: z.number().int().positive().nullable().optional(),
    currency: z.string().nullable().optional(), source_url: z.string().url().nullable().optional(),
    check_in: z.string(), check_out: z.string(),
    travelers: z.object({ adults: z.number().int().nonnegative(), children: z.number().int().nonnegative(), infants: z.number().int().nonnegative() }),
    retrieved_at: z.string(), origin: z.enum(["synthetic_fixture", "openbnb_stdio_live", "openbnb_hosted_live"]),
    limitations: z.array(z.string()),
  })).optional(),
  award_sightings: z.array(awardSightingSchema).optional(),
  limitations: z.array(z.string()).optional(),
  diagnostics: z.array(z.object({ code: z.string(), domain: z.enum(["flight", "hotel", "general"]), message: z.string(), provider_id: z.string().optional().nullable() })).optional(),
  reference_only_awards: z.boolean().optional(),
});

const finalReportSchema = z.object({
  trace_id: z.string(),
  summary: z.string().optional(),
  itinerary_overview: z.string().optional(),
  payment_overview: z.string().optional(),
  footer: z.string().optional(),
  caveats: z.array(z.string()).optional(),
  assumptions: z.array(z.string()).optional(),
  provenance_warnings: z.array(z.string()).optional(),
  booking_checklist: z.array(z.string()).optional(),
  confidence: z.number(),
  over_budget: z.boolean().optional(),
  status: z.enum(["needs_clarification", "ok", "error"]).optional(),
  region_capability: regionCapabilitySchema.nullable().optional(),
  freshness: sectionFreshnessSchema.optional(),
  travel_inventory: travelInventorySchema.optional().nullable(),
}).passthrough();

export const planJobStatusSchema = z.object({
  job_id: z.string(),
  status: z.enum([
    "queued",
    "running",
    "needs_clarification",
    "complete",
    "failed",
  ]),
  stage: stageEnum.nullable().optional(),
  stage_index: z.number().int().nullable().optional(),
  stages_total: z.number().int().optional(),
  unresolved: z.array(z.string()).nullable().optional(),
  destination_ideas: z.array(z.object({ code: z.string(), name: z.string(), why: z.string().optional() })).nullable().optional(),
  queue_position: z.number().int().positive().nullable().optional(),
  report: finalReportSchema.nullable().optional(),
  error: jobErrorSchema.nullable().optional(),
}).refine(
  (data) => {
    if (data.status === "complete") return data.report != null;
    return true;
  },
  { message: "complete status requires report" }
).refine(
  (data) => {
    if (data.status === "needs_clarification") {
      return data.unresolved != null && data.unresolved.length > 0;
    }
    return true;
  },
  { message: "needs_clarification requires unresolved" }
);

export function parsePlanJobStatus(raw: unknown): PlanJobStatus {
  return planJobStatusSchema.parse(raw) as PlanJobStatus;
}
