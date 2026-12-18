import React, { isValidElement, type ReactElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { getJapanTicket, readJapanSample } from "@/lib/japan-sample";
import { LandingSections, LandingSectionsContent } from "./LandingSections";
import { buildLandingSectionsViewModel, formatPointsCount } from "./sample-view-model";

function collectElements(
  node: ReactNode,
  predicate: (el: ReactElement<Record<string, unknown>>) => boolean,
  out: Array<ReactElement<Record<string, unknown>>> = []
): Array<ReactElement<Record<string, unknown>>> {
  if (Array.isArray(node)) {
    for (const child of node) {
      collectElements(child, predicate, out);
    }
    return out;
  }
  if (!isValidElement(node)) {
    return out;
  }
  const el = node as ReactElement<Record<string, unknown>>;
  if (predicate(el)) {
    out.push(el);
  }
  if (el.props && "children" in el.props) {
    collectElements(el.props.children as ReactNode, predicate, out);
  }
  return out;
}

describe("LandingSections field parity with readJapanSample()", () => {
  const report = readJapanSample();
  const vm = buildLandingSectionsViewModel(report);

  it("groups all 8 stops by day in exact itinerary order with exact optimizer rewards", () => {
    expect(vm.days).toHaveLength(report.itinerary.days.length);
    const flattened = vm.days.flatMap((d) => d.stops);
    expect(flattened).toHaveLength(8);
    expect(flattened.map((s) => s.stopId)).toEqual(
      report.japan_sample.stops.map((s) => s.stop_id)
    );
    expect(flattened.map((s) => s.poiId)).toEqual(
      report.japan_sample.stops.map((s) => s.itinerary_poi_id)
    );

    expect(vm.currency).toBe(report.japan_sample.currency);
    expect(vm.rewardsValueMinor).toBe(report.optimizer_result.rewards_value_minor);
    expect(vm.cashOutlayNowMinor).toBe(report.optimizer_result.cash_outlay_now_minor);
    expect(vm.discountsMinor).toBe(report.optimizer_result.discounts_minor);
    expect(vm.forexFeesMinor).toBe(report.optimizer_result.forex_fees_minor);
    expect(vm.deferredValueMinor).toBe(report.optimizer_result.deferred_value_minor);
    expect(vm.hasUnverifiedTerms).toBe(true);

    for (const row of flattened) {
      const ticket = getJapanTicket(report, row.stopId);
      if (row.paymentState === "payable") {
        expect(ticket.assignment).not.toBeNull();
        expect(row.pointsEarned).toBe(ticket.assignment!.points_earned);
        expect(row.pointsValueMinor).toBe(ticket.assignment!.points_value_minor);
      } else if (row.paymentState === "free") {
        expect(row.paymentLabel).toBe("No payment needed");
        expect(row.pointsEarned).toBeNull();
        expect(row.pointsValueMinor).toBeNull();
      } else if (row.paymentState === "included") {
        // Must never double-count the outbound round-trip flight reward.
        expect(row.pointsEarned).toBeNull();
        expect(row.pointsValueMinor).toBeNull();
        expect(row.rewardFallback).toBe("Included above");
      }
    }
  });

  it("exposes all report assumptions, provenance warnings, payment strategy, and source statuses", () => {
    expect(vm.assumptions).toEqual(report.assumptions);
    expect(vm.provenanceWarnings).toEqual(report.provenance_warnings);
    expect(vm.paymentStrategy.map((p) => p.actionSentence)).toEqual(
      report.payment_strategy.map((p) => p.action_sentence)
    );

    const expectedFactIds = new Set(
      report.japan_sample.stops.flatMap((s) => (s.evidence ?? []).map((e) => e.fact_id))
    );
    const renderedFactIds = new Set(vm.sources.map((s) => s.factId));
    expect(renderedFactIds).toEqual(expectedFactIds);

    for (const src of vm.sources) {
      expect(src.verifiedBy).toBe("UNVERIFIED");
      expect(src.needsVerification).toBe(true);
      if (src.kind === "sample_price") {
        expect(src.dateLabel).toBe("Fixture prepared");
      }
    }
  });

  it("renders all three sections in exact order with sample totals, stops, sources, and /plan CTA", () => {
    const html = renderToStaticMarkup(React.createElement(LandingSections));
    const textHtml = html
      .replaceAll("&amp;", "&")
      .replaceAll("&#x27;", "'")
      .replaceAll("&quot;", '"');

    const idxWholeTrip = textHtml.indexOf("The whole trip");
    const idxHowChose = textHtml.indexOf("How TripWise chose");
    const idxPlanOwn = textHtml.indexOf("Plan your own trip");
    expect(idxWholeTrip).toBeGreaterThan(-1);
    expect(idxHowChose).toBeGreaterThan(idxWholeTrip);
    expect(idxPlanOwn).toBeGreaterThan(idxHowChose);

    // Total estimated rewards value and unverified label
    expect(textHtml).toContain("15,265.00");
    expect(textHtml).toContain("INR");
    expect(textHtml).toContain("UNVERIFIED");
    expect(textHtml).toContain("Illustrative sample");

    // Every stop title, See it button, and payable reward appears
    for (const stop of report.japan_sample.stops) {
      expect(textHtml).toContain(stop.title);
      expect(html).toContain(`data-testid="landing-see-stop-${stop.itinerary_poi_id}"`);
      const ticket = getJapanTicket(report, stop.stop_id);
      if (stop.payment_state === "payable" && ticket.assignment) {
        expect(textHtml).toContain(formatPointsCount(ticket.assignment.points_earned));
      }
    }

    // Free walks render exact "No payment needed" copy
    const noPaymentMatches = textHtml.match(/No payment needed/g) ?? [];
    expect(noPaymentMatches).toHaveLength(2);

    // Payment strategy, assumptions, warnings, and source fact_ids appear
    for (const row of report.payment_strategy) {
      expect(textHtml).toContain(row.action_sentence);
    }
    for (const assumption of report.assumptions ?? []) {
      expect(textHtml).toContain(assumption);
    }
    for (const warning of report.provenance_warnings ?? []) {
      expect(textHtml).toContain(warning);
    }
    for (const src of vm.sources) {
      expect(textHtml).toContain(src.factId);
    }

    // Single primary action links to /plan
    expect(html).toContain('href="/plan"');
  });

  it("wires every See it button to call onOpenStop with the stop poiId", () => {
    const onOpenStop = vi.fn();
    const tree = LandingSectionsContent({ vm, onOpenStop });
    const seeButtons = collectElements(
      tree,
      (el) =>
        el.type === "button" &&
        typeof el.props["data-testid"] === "string" &&
        (el.props["data-testid"] as string).startsWith("landing-see-stop-")
    );

    expect(seeButtons).toHaveLength(8);
    for (const btn of seeButtons) {
      const onClick = btn.props.onClick as (() => void) | undefined;
      expect(typeof onClick).toBe("function");
      onClick?.();
    }

    expect(onOpenStop.mock.calls.map(([poiId]) => poiId)).toEqual(
      report.japan_sample.stops.map((s) => s.itinerary_poi_id)
    );
  });
});
