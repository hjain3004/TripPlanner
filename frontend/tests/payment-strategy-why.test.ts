import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { LineAssignment } from "../src/lib/api";
import { PaymentStrategyCard } from "../src/components/product/payment-strategy-card";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const assignment: LineAssignment = {
  line: {
    id: "poi:sg-gardens-by-the-bay",
    label: "Gardens by the Bay",
    category: "attractions",
    amount_minor: 450000,
    currency: "INR",
    available_channels: ["pos_abroad"],
  },
  card_id: "bobcard-eterna",
  channel: "pos_abroad",
  points_earned: 750,
  points_value_minor: 75000,
  forex_fee_minor: 9000,
  benefit_minor: 66000,
  assumed_redemption: "cashback",
  explanation: ["Base earn rate applied."],
  provenance_flags: ["card:bobcard-eterna:needs_verification"],
};

describe("PaymentStrategyCard why text", () => {
  it("shows the reason between the item line and Benefit, outside See the working", () => {
    const why = "Use BOBCARD Eterna at your destination. It gives back about ₹660.";
    const html = renderToStaticMarkup(createElement(PaymentStrategyCard, { assignment, why }));
    const itemPos = html.indexOf("Gardens by the Bay");
    const whyPos = html.indexOf(why);
    const benefitPos = html.indexOf("Benefit");
    const foldPos = html.indexOf("See the working");
    expect(whyPos).toBeGreaterThan(itemPos);
    expect(benefitPos).toBeGreaterThan(whyPos);
    expect(foldPos).toBeGreaterThan(whyPos);
    expect(html).toContain("not checked by a person");
  });

  it("renders nothing extra when why is empty or missing", () => {
    const withoutWhy = renderToStaticMarkup(createElement(PaymentStrategyCard, { assignment }));
    const emptyWhy = renderToStaticMarkup(
      createElement(PaymentStrategyCard, { assignment, why: "" }),
    );
    expect(emptyWhy).toBe(withoutWhy);
  });

  it("passes the matching payment_strategy row's why from PlanBody", () => {
    const planBody = readFileSync(
      resolve(__dirname, "../src/components/product/plan/plan-body.tsx"),
      "utf8",
    );
    expect(planBody).toContain("whyByLine");
    expect(planBody).toContain("PaymentStrategyCard");
  });

  it("shows negative benefit as Extra cost without a minus sign or green savings color", () => {
    const extraCost: LineAssignment = {
      ...assignment,
      points_value_minor: 5000,
      forex_fee_minor: 9200,
      benefit_minor: -4200,
    };
    const html = renderToStaticMarkup(createElement(PaymentStrategyCard, { assignment: extraCost }));
    expect(html).toContain("Extra cost");
    expect(html).not.toContain(">Benefit<");
    expect(html).not.toContain("-₹42");
    expect(html).toContain("₹42");
    expect(html).not.toContain("text-savings-text");
  });
});
