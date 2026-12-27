import { describe, expect, it } from "vitest";
import { getJapanTicket, readJapanSample } from "../src/lib/japan-sample";

describe("Japan sample report handoff", () => {
  it("links the real stay assignment, comparison and source records", () => {
    const report = readJapanSample();
    const ticket = getJapanTicket(report, "tokyo-stay");
    expect(report.optimizer_result.rewards_value_minor).toBe(1_526_500);
    expect(ticket.assignment?.line.id).toBe("japan:stay");
    expect(ticket.assignment?.card_id).toBe("hdfc-infinia");
    expect(ticket.assignment?.channel).toBe("bank_portal");
    expect(ticket.payment?.line_id).toBe(ticket.assignment?.line.id);
    expect(ticket.comparison).toBe("card");
    expect(ticket.stop.evidence?.map(e => e.fact_id)).toContain("infinia-portal");
    expect(ticket.stop.evidence?.every(e => e.provenance.needs_verification)).toBe(true);
  });

  it("keeps free stops separate and rejects orphaned or repeated payments", () => {
    const report = readJapanSample();
    const free = getJapanTicket(report, "kawaguchiko-lakeshore");
    expect(free.stop.payment_state).toBe("free");
    expect(free.assignment).toBeNull();
    expect(free.stop.evidence?.[0]?.provenance.needs_verification).toBe(true);
    const returned = getJapanTicket(report, "japan-return");
    expect(returned.stop.payment_state).toBe("included");
    expect(returned.assignment?.line.id).toBe("japan:flight");
    const broken = structuredClone(report);
    broken.japan_sample.stops[0]!.payment_line_id = "japan:stay";
    expect(() => readJapanSample(broken)).toThrow("Invalid payment link");
    const missing = structuredClone(report);
    missing.japan_sample.stops.pop();
    expect(() => readJapanSample(missing)).toThrow("Unlinked or unordered itinerary stop");
  });

  it("distinguishes unavailable guidance from a free stop", () => {
    const report = structuredClone(readJapanSample());
    const stop = report.japan_sample.stops.find(s => s.stop_id === "tokyo-dining")!;
    stop.payment_state = "guidance_unavailable";
    report.optimizer_result.assignments = report.optimizer_result.assignments.filter(
      a => a.line.id !== stop.payment_line_id,
    );
    report.payment_strategy = report.payment_strategy.filter(p => p.line_id !== stop.payment_line_id);
    const ticket = getJapanTicket(readJapanSample(report), "tokyo-dining");
    expect(ticket.stop.payment_state).toBe("guidance_unavailable");
    expect(ticket.assignment).toBeNull();
    expect(ticket.stop.payment_line_id).toBe("japan:dining-tokyo");
  });

  it("keeps cash-only payment distinct from a free stop", () => {
    const report = structuredClone(readJapanSample());
    const stop = report.japan_sample.stops.find(s => s.stop_id === "tokyo-dining")!;
    const assignment = report.optimizer_result.assignments.find(a => a.line.id === stop.payment_line_id)!;
    const payment = report.payment_strategy.find(p => p.line_id === stop.payment_line_id)!;
    stop.payment_state = "cash_only";
    stop.evidence = stop.evidence?.filter(e => e.kind === "sample_price");
    assignment.card_id = "cash_only";
    assignment.points_earned = 0;
    assignment.points_value_minor = 0;
    payment.card_id = "cash_only";
    const ticket = getJapanTicket(readJapanSample(report), "tokyo-dining");
    expect(ticket.stop.payment_state).toBe("cash_only");
    expect(ticket.assignment?.card_id).toBe("cash_only");
  });

  it("labels a same-card runner-up as a channel comparison", () => {
    const report = structuredClone(readJapanSample());
    const assignment = report.optimizer_result.assignments.find(a => a.line.id === "japan:stay")!;
    assignment.runner_up = { card_id: assignment.card_id, channel: "direct_hotel", benefit_minor: 0,
      delta_minor: 0, summary: "Synthetic comparison for the handoff test" };
    expect(getJapanTicket(report, "tokyo-stay").comparison).toBe("channel");
    assignment.runner_up.channel = assignment.channel;
    expect(getJapanTicket(report, "tokyo-stay").comparison).toBe("option");
    assignment.runner_up = null;
    expect(getJapanTicket(report, "tokyo-stay").comparison).toBe("none");
  });
});
