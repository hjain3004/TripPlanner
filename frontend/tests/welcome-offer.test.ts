import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { WelcomeAnswer } from "@/components/product/wallet/welcome-offer-answer";
import type { WelcomeWindowReport } from "@/lib/api";
import { spentToMinor, webLink, welcomeProblem } from "@/lib/wallet/welcome";

const limit = (code: WelcomeWindowReport["limitations"][number]["code"]) => ({ code, message: "server text" });

/** The answer the shipped, empty offer list gives. */
const NONE: WelcomeWindowReport = {
  card_id: "hdfc-infinia", card_name: "HDFC Infinia", wallet_entry_id: "w1", as_of: "2026-12-27", status: "unknown",
  limitations: [limit("NO_APPROVED_OFFER"), limit("PRIOR_SPEND_UNKNOWN")],
  opened_on: "2026-12-01", window_closes_on: null, days_remaining: null, offer: null, ineligible_offer_count: 0,
  min_spend_minor: null, currency: null, qualifying_spend_to_date_minor: null, shortfall_minor: null,
  trip: { trip_id: "t1", revision: 1, revision_computed_at: "2026-12-20T00:00:00Z", trip_start_date: "2027-02-10", trip_end_date: "2027-02-14", plan_booking_date: "2026-12-20", currency: "INR" },
  trip_assigned_spend_minor: 4_500_000, trip_counted_spend_minor: 4_200_000, conditional_trip_spend_minor: 0,
  shortfall_after_conditional_trip_minor: null, trip_alone_clears_minimum_if_conditions_hold: null, omitted_zero_amount_lines: 0,
  lines: [], bonus: null, assumptions: [],
};

/** Made-up terms, marked as a sample the way the server marks them. */
const SAMPLE: WelcomeWindowReport = {
  ...NONE, status: "active", limitations: [], window_closes_on: "2027-03-01", days_remaining: 64, currency: "INR",
  min_spend_minor: 10_000_000, qualifying_spend_to_date_minor: 2_500_050, shortfall_minor: 7_499_950,
  conditional_trip_spend_minor: 4_200_000, shortfall_after_conditional_trip_minor: 3_299_950, trip_alone_clears_minimum_if_conditions_hold: false,
  offer: {
    id: "o1", title: "Sample offer", bonus_points: 10_000, bonus_currency_id: null, bonus_flat_minor: null, min_spend_minor: 10_000_000,
    spend_window_days: 90, currency: "INR", valid_to: "2027-01-31", eligibility_exclusions: [],
    provenance: { source_url: "javascript:alert(1)", source_type: "manual", last_verified: "2026-12-01", verified_by: "SYNTHETIC", needs_verification: true, confidence: 0, notes: null, verification_status: "synthetic_fixture" },
  },
};
const page = (report: WelcomeWindowReport) => renderToStaticMarkup(createElement(WelcomeAnswer, { report }));

describe("what someone has already spent", () => {
  it("becomes exact whole paise", () => {
    expect(spentToMinor("₹25,000")).toBe(2_500_000);
    // 1.15 * 100 and 8.2 * 100 are not whole numbers in floating point.
    expect(spentToMinor("1.15")).toBe(115);
    expect(spentToMinor("8.2")).toBe(820);
    expect(spentToMinor("999999999.99")).toBe(99_999_999_999);
  });

  it("keeps blank, zero and unreadable apart", () => {
    expect(spentToMinor("  ")).toBeNull();
    expect(spentToMinor("0")).toBe(0);
    expect(spentToMinor("0.00")).toBe(0);
    for (const text of ["-5", "1.234", "1e5", "abc", "."]) expect(spentToMinor(text)).toBeUndefined();
  });
});

describe("the answer", () => {
  it("says plainly that there are no checked terms, and what to do", () => {
    const html = page(NONE);
    expect(html).toContain("We don’t have checked welcome-offer terms for this card yet");
    expect(html).toContain("42,000.00");
    expect(html).toContain("To check it yourself");
    expect(html).not.toMatch(/still to spend|server text|NO_APPROVED/i);
  });

  it("does not put a trip’s spending on one of two copies of a card", () => {
    const html = page({ ...NONE, limitations: [...NONE.limitations, limit("DUPLICATE_CARD_ENTRIES")] });
    expect(html).not.toContain("42,000.00");
    expect(html).toContain("more than once");
  });

  it("shows the server’s figures, labels the typed one, and promises nothing", () => {
    const html = page(SAMPLE);
    expect(html).toContain("You have until Mon 1 Mar 2027");
    for (const text of ["25,000.50", "74,999.50", "42,000.00", "32,999.50", "Your figure, not checked", "Sample, not a real offer", "Your bank decides who gets the bonus"]) expect(html).toContain(text);
    expect(html).not.toContain("javascript:");
  });

  it("stops counting down once the time is over", () => {
    const html = page({ ...SAMPLE, status: "expired", days_remaining: 0, conditional_trip_spend_minor: 0 });
    expect(html).toContain("The time for this offer ended on Mon 1 Mar 2027");
    expect(html).not.toMatch(/Still to spend|This trip could add|Left after this trip/);
  });

  it("asks for the opening date when terms exist but the date is missing", () => {
    const html = page({ ...SAMPLE, status: "unknown", opened_on: null, window_closes_on: null, days_remaining: null, limitations: [limit("OPENED_ON_UNKNOWN")] });
    expect(html).toContain("Add the day you opened this card");
    expect(html).not.toContain("Still to spend");
  });
});

describe("when it can’t be answered", () => {
  it("gives each problem its own way out", () => {
    const way = (status: number | null, code: string) => welcomeProblem({ status, code, message: "x" }).way;
    expect(way(401, "unknown")).toBe("sign-in");
    expect(way(404, "WALLET_ENTRY_NOT_FOUND")).toBe("reload-wallet");
    expect(way(409, "wallet_version_conflict")).toBe("reload-wallet");
    expect(way(404, "TRIP_NOT_FOUND")).toBe("reload-trips");
    expect(way(409, "REVISION_NOT_READABLE")).toBe("open-trip");
    expect(way(503, "WELCOME_STATUS_UNAVAILABLE")).toBe("retry");
  });

  it("only links to web addresses", () => {
    expect(webLink("https://bank.example/terms")).toBe("https://bank.example/terms");
    expect(webLink("javascript:alert(1)")).toBeNull();
    for (const bad of ["http://bank.example/", "https://@bank.example/", "https://user:pass@bank.example/", "https://bank.example\\@evil.test/", "https://bank.exam\u200bple/", "https://bank.example/\u202egpj", "https://", "//bank.example/"]) {
      expect(webLink(bad), JSON.stringify(bad)).toBeNull();
    }
  });
});
