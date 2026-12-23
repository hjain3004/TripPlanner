/** Typed, offline handoff for the illustrative Japan investor walkthrough. */
import { z } from "zod";
import type { FinalReport, LineAssignment, PaymentStrategyRow } from "../api";
import { parsePlanJobStatus } from "../api/schemas";
import { japanSampleContextSchema, type JapanSampleContext, type JapanSampleStop } from "./contract";
import artifact from "./report.json";

const assignmentShape = z.object({
  line: z.object({ id: z.string(), amount_minor: z.number().int(), currency: z.string() }).passthrough(),
  card_id: z.string(), channel: z.string(), points_earned: z.number().int(),
  points_value_minor: z.number().int(), benefit_minor: z.number().int(),
  forex_fee_minor: z.number().int(),
  runner_up: z.object({ card_id: z.string(), channel: z.string(), delta_minor: z.number().int(),
    benefit_minor: z.number().int(), summary: z.string() }).nullable().optional(),
}).passthrough();

const sampleReportShape = z.object({
  japan_sample: japanSampleContextSchema,
  itinerary: z.object({ days: z.array(z.object({
    date: z.string(), items: z.array(z.object({ poi_id: z.string() }).passthrough()),
  }).passthrough()) }).passthrough(),
  costed_trip: z.object({ home_currency: z.string(), lines: z.array(z.object({
    id: z.string(), amount_minor: z.number().int(), currency: z.string(),
  }).passthrough()) }).passthrough(),
  optimizer_result: z.object({ assignments: z.array(assignmentShape),
    rewards_value_minor: z.number().int(), cash_outlay_now_minor: z.number().int(),
    discounts_minor: z.number().int(), forex_fees_minor: z.number().int(),
    deferred_value_minor: z.number().int() }).passthrough(),
  payment_strategy: z.array(z.object({ line_id: z.string(), card_id: z.string(), channel: z.string() }).passthrough()),
}).passthrough();

export type JapanSampleReport = FinalReport & { japan_sample: JapanSampleContext };
export type JapanTicket = {
  stop: JapanSampleStop;
  assignment: LineAssignment | null;
  payment: PaymentStrategyRow | null;
  comparison: "card" | "channel" | "option" | "none";
};

/** Validate the public artifact and every stop/payment join; never calculate rewards here. */
export function readJapanSample(raw: unknown = artifact): JapanSampleReport {
  const sample = sampleReportShape.parse(raw);
  const status = parsePlanJobStatus({ job_id: "japan-sample", status: "complete", report: raw });
  const report = { ...status.report, japan_sample: sample.japan_sample } as JapanSampleReport;
  if (sample.japan_sample.currency !== sample.costed_trip.home_currency) throw new Error("Sample currency mismatch");
  const stopIds = new Set<string>();
  const poiIds = new Set<string>();
  const lineIds = new Set<string>();
  const unguidedIds = new Set<string>();
  const costedIds = new Set(sample.costed_trip.lines.map(line => line.id));
  if (costedIds.size !== sample.costed_trip.lines.length) throw new Error("Duplicate costed line");
  const itineraryIds = sample.itinerary.days.flatMap(day => day.items.map(item => item.poi_id));
  const assignmentIds = new Set(sample.optimizer_result.assignments.map(a => a.line.id));
  if (assignmentIds.size !== sample.optimizer_result.assignments.length) throw new Error("Duplicate assignment");
  for (const stop of sample.japan_sample.stops) {
    if (stopIds.has(stop.stop_id) || poiIds.has(stop.itinerary_poi_id)) throw new Error("Duplicate stop");
    stopIds.add(stop.stop_id); poiIds.add(stop.itinerary_poi_id);
    const matches = sample.itinerary.days.flatMap(day => day.items.filter(item =>
      item.poi_id === stop.itinerary_poi_id && day.date === stop.date));
    if (matches.length !== 1) throw new Error("Stop has no unique itinerary match");
    const id = stop.payment_line_id;
    if (stop.payment_state === "free" && id != null) throw new Error("Free stop has a payment");
    if (stop.payment_state === "guidance_unavailable") {
      if (id != null) {
        if (!costedIds.has(id) || assignmentIds.has(id) || unguidedIds.has(id))
          throw new Error("Invalid unavailable guidance link");
        unguidedIds.add(id);
      }
      continue;
    }
    if (stop.payment_state !== "free") {
      if (id == null || !assignmentIds.has(id) ||
        (stop.payment_state === "included" ? !lineIds.has(id) : lineIds.has(id)))
        throw new Error("Invalid payment link");
      const assignment = sample.optimizer_result.assignments.find(a => a.line.id === id)!;
      const rows = sample.payment_strategy.filter(row => row.line_id === id);
      if (rows.length !== 1 || rows[0]?.card_id !== assignment.card_id || rows[0]?.channel !== assignment.channel)
        throw new Error("Payment strategy disagrees with optimizer");
      if ((stop.payment_state === "cash_only" && assignment.card_id !== "cash_only") ||
        (stop.payment_state === "payable" && assignment.card_id === "cash_only"))
        throw new Error("Payment state disagrees with optimizer");
      const costed = sample.costed_trip.lines.filter(line => line.id === id);
      if (costed.length !== 1 || costed[0]?.amount_minor !== assignment.line.amount_minor ||
        costed[0]?.currency !== assignment.line.currency) throw new Error("Costed line mismatch");
      const evidence = stop.evidence ?? [];
      if (!evidence.some(e => e.kind === "sample_price")) throw new Error("Missing price evidence");
      if (assignment.points_earned > 0 && !evidence.some(e => e.kind === "earning_rule"))
        throw new Error("Missing earning evidence");
      if (assignment.points_value_minor > 0 && !evidence.some(e => e.kind === "valuation"))
        throw new Error("Missing valuation evidence");
      if (stop.payment_state !== "included") lineIds.add(id);
    }
  }
  if (lineIds.size !== assignmentIds.size) throw new Error("Unlinked optimizer assignment");
  if (lineIds.size + unguidedIds.size !== costedIds.size) throw new Error("Unlinked costed line");
  if (itineraryIds.length !== stopIds.size || itineraryIds.some((id, index) =>
    sample.japan_sample.stops[index]?.itinerary_poi_id !== id)) throw new Error("Unlinked or unordered itinerary stop");
  return report;
}

/** Retrieve the actual report assignment, payment action and supporting evidence for a stop. */
export function getJapanTicket(report: JapanSampleReport, stopId: string): JapanTicket {
  const stop = report.japan_sample.stops.find(item => item.stop_id === stopId);
  if (!stop) throw new Error(`Unknown Japan stop: ${stopId}`);
  const assignment = report.optimizer_result.assignments.find(item => item.line.id === stop.payment_line_id) ?? null;
  const payment = report.payment_strategy.find(item => item.line_id === stop.payment_line_id) ?? null;
  const alternative = assignment?.runner_up;
  const comparison = !alternative ? "none"
    : alternative.card_id !== assignment.card_id ? "card"
    : alternative.channel !== assignment.channel ? "channel" : "option";
  return { stop, assignment, payment, comparison };
}
