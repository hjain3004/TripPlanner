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

export const japanFactEvidenceSchema = z.object({
  kind: z.enum(["sample_price", "card", "earning_rule", "valuation", "offer", "forex"]),
  fact_id: z.string().min(1),
  description: z.string(),
  provenance: z.object({
    source_url: z.string().nullable().optional(),
    source_type: z.enum(["official_page", "tnc_pdf", "manual_curation", "crawl_draft"]),
    last_verified: z.string(),
    verified_by: z.string(),
    needs_verification: z.boolean(),
    confidence: z.number(),
    notes: z.string().nullable().optional(),
  }),
});

export const japanSampleContextSchema = z.object({
  label: z.string(),
  wallet_card_ids: z.array(z.string()),
  optimization_objective: z.string(),
  currency: z.string(),
  stops: z.array(z.object({
    stop_id: z.string().min(1),
    date: z.string(),
    title: z.string(),
    place: z.string(),
    itinerary_poi_id: z.string().min(1),
    payment_line_id: z.string().nullable().optional(),
    payment_state: z.enum(["payable", "included", "free", "cash_only", "guidance_unavailable"]),
    evidence: z.array(japanFactEvidenceSchema).optional(),
  })),
});

const finalReportSchema = z.object({
  trace_id: z.string(),
  japan_sample: japanSampleContextSchema.nullable().optional(),
  summary: z.string().optional(),
  itinerary_overview: z.string().optional(),
  payment_overview: z.string().optional(),
  footer: z.string().optional(),
  caveats: z.array(z.string()).optional(),
  assumptions: z.array(z.string()).optional(),
  provenance_warnings: z.array(z.string()).optional(),
  booking_checklist: z.array(z.string()).optional(),
  confidence: z.number(),
  status: z.enum(["needs_clarification", "ok", "error"]).optional(),
  region_capability: regionCapabilitySchema.nullable().optional(),
  freshness: sectionFreshnessSchema.optional(),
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
