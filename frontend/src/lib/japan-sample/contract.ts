/**
 * The shape of the Japan sample's extra block. It lives here and not in the API contract because only this offline
 * sample has it: the backend never sends it.
 */
import { z } from "zod";

const japanFactEvidenceSchema = z.object({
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

const japanSampleStopSchema = z.object({
  stop_id: z.string().min(1),
  date: z.string(),
  title: z.string(),
  place: z.string(),
  itinerary_poi_id: z.string().min(1),
  payment_line_id: z.string().nullable().optional(),
  payment_state: z.enum(["payable", "included", "free", "cash_only", "guidance_unavailable"]),
  evidence: z.array(japanFactEvidenceSchema).optional(),
});

export const japanSampleContextSchema = z.object({
  label: z.string(),
  wallet_card_ids: z.array(z.string()),
  optimization_objective: z.string(),
  currency: z.string(),
  stops: z.array(japanSampleStopSchema),
});

export type JapanSampleStop = z.infer<typeof japanSampleStopSchema>;
export type JapanSampleContext = z.infer<typeof japanSampleContextSchema>;
