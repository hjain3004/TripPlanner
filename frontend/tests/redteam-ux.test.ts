import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { balanceSummary } from "../src/components/product/wallet/wallet-policy";
import { keepAnswers, answerProblem, travelersGiven } from "../src/components/product/conversational/kept-answers";
import { needsInterpretation } from "../src/components/product/conversational/answer-payload";
import { opensCalendar } from "../src/lib/plan/calendar-keys";
import { wholeMoney } from "../src/lib/plan/money";
import { pressedTwice, singleFlight } from "../src/lib/ui/double-press";
import { ApiError } from "../src/lib/api/failure";

const css = readFileSync(resolve(__dirname, "../src/themes/base.css"), "utf8");
const source = (path: string) => readFileSync(resolve(__dirname, "../src", path), "utf8");

describe("double presses", () => {
  it("lets one start through until it is released", () => {
    const start = singleFlight();
    expect(start.take()).toBe(true);
    expect(start.take()).toBe(false);
    start.release();
    expect(start.take()).toBe(true);
  });
  it("takes a second press right after the first as the same press", () => {
    expect(pressedTwice(1000, 1200)).toBe(true);
    expect(pressedTwice(1000, 1700)).toBe(false);
    expect(pressedTwice(null, 1200)).toBe(false);
  });
});

describe("the guided questions", () => {
  const first = { trip_essentials: { payload: { travelers: 2 } }, purpose_and_party: { payload: { adults: 2 } } };
  it("keeps an answer the server let go of on the way back", () => {
    expect(keepAnswers(first, { trip_essentials: first.trip_essentials })).toEqual(first);
  });
  it("prefers what the server holds now", () => {
    const now = { trip_essentials: { payload: { travelers: 3 } } };
    expect(keepAnswers(first, now)).toEqual({ ...first, ...now });
  });
  it("says what is wrong with the number of travelers", () => {
    const words = "Your trip is for 2 travelers, but you have 3 people here. Change one of the two.";
    const failure = new ApiError({ code: "PARTY_MISMATCH", message: words, status: 422 });
    expect(answerProblem(failure, "fallback")).toBe(words);
  });
  it("does not show the server's own wording for anything else", () => {
    expect(answerProblem(new ApiError({ code: "INVALID_ANSWER", message: "question_id mismatch", status: 422 }), "fallback")).toBe("fallback");
    expect(answerProblem(new Error("x"), "fallback")).toBe("fallback");
  });
  it("starts the party from the travelers already given", () => {
    expect(travelersGiven({ travelers: 2 })).toBe(2);
    expect(travelersGiven(null)).toBeUndefined();
  });
  it("offers no second box under a question that is itself a box", () => {
    expect(needsInterpretation("children_needs", "text")).toBe(false);
    expect(needsInterpretation("daily_rhythm", "single-select")).toBe(true);
    expect(needsInterpretation("trip_essentials", "trip-essentials")).toBe(false);
  });
  it("calls points by the program's name on the last check", () => {
    expect(source("components/product/conversational/review-trip-brief.tsx")).toContain("balanceSummary(wallet.points_balances ?? {}, programName)");
    expect(balanceSummary({ "axis-atlas": 35000 }, (id) => (id === "axis-atlas" ? "Axis Atlas" : id))).toBe("35,000 Axis Atlas");
  });
});

describe("money", () => {
  it("drops the paise in the headline, as the sentences do", () => {
    expect(wholeMoney(13238384, "INR")).toBe("₹1,32,383");
    expect(wholeMoney(-150, "INR")).toBe("-₹1");
    expect(wholeMoney(4100000, "INR")).toBe("₹41,000");
  });
});

describe("offers", () => {
  it("shows an offer to the paisa, like the lines beside it", () => {
    expect(source("components/product/payment-strategy-card.tsx")).not.toContain("toFixed(0)");
  });
});

describe("the date box", () => {
  it("opens on Enter and Space", () => {
    expect(opensCalendar("Enter", null)).toBe(true);
    expect(opensCalendar(" ", null)).toBe(true);
    expect(opensCalendar("ArrowDown", null)).toBe(true);
    expect(opensCalendar("a", null)).toBe(false);
  });
  it("leaves the keys alone while a day is being typed", () => {
    expect(opensCalendar(" ", { text: "1", made: "" })).toBe(false);
    expect(opensCalendar("Enter", { text: "1 Aug 2027", made: "2027-08-01" })).toBe(false);
    expect(opensCalendar("Enter", { text: "soon", made: "" })).toBe(true);
    expect(opensCalendar(" ", { text: "", made: "" })).toBe(true);
  });
});

describe("reduced motion", () => {
  const quiet = css.slice(css.lastIndexOf("@media (prefers-reduced-motion: reduce)"));
  it("stops every animation, not only transitions", () => {
    expect(quiet).toMatch(/\*, ::before, ::after \{[^}]*animation-duration: 0\.01ms !important;[^}]*animation-iteration-count: 1 !important;/);
  });
  it("covers the page change too, which the star selector cannot reach", () => {
    expect(css).toMatch(/::view-transition-group\(\*\), ::view-transition-old\(\*\), ::view-transition-new\(\*\) \{ animation-duration: 0\.01ms !important;/);
  });
});

describe("page changes", () => {
  it("lets the old page go before the new one is shown", () => {
    expect(css).toMatch(/::view-transition-old\(\.page\)[^{]*\{ animation: page-out var\(--dur-leave\)/);
    expect(css).toMatch(/::view-transition-new\(\.page\) \{ animation: page-in var\(--dur-turn\) var\(--ease-brand\) var\(--dur-leave\) both/);
  });
});

describe("names for lists", () => {
  it("ties the card and cabin lists to their labels", () => {
    expect(source("components/product/wallet/wallet-panel.tsx")).toContain('aria-labelledby="wallet-card-product-label wallet-card-product"');
    expect(source("components/product/advisor/flight-check.tsx")).toContain('aria-labelledby="flight-cabin-label flight-cabin"');
  });
});

describe("the top of a screen", () => {
  it("never cuts the large city name while it arrives", () => {
    const letters = css.slice(css.indexOf("@utility letters"), css.indexOf("@utility slide-bar"));
    expect(letters).not.toMatch(/clip-path|overflow/);
  });
  it("starts every step at the top, with the menu in view", () => {
    for (const path of ["components/product/plan/plan-screen.tsx", "components/product/plan/quick-form.tsx", "components/product/conversational/interview-panel.tsx"]) {
      expect(source(path)).toContain("arriveAt(headingRef.current)");
    }
  });
  it("shows the menu button before the menu would have to wrap", () => {
    const header = source("components/product/site-header.tsx");
    expect(header).not.toMatch(/96[01]px/);
    expect(header.match(/max-\[1119px\]:hidden/g)).toHaveLength(2);
    expect(header).toContain("min-[1120px]:hidden");
  });
});

describe("the plan told by scrolling", () => {
  it("lets the words go before the next picture slides over them", () => {
    const story = source("components/product/plan-story.tsx");
    expect(story.match(/<Part at=\{\d+\} next=\{\d+\}/g)).toHaveLength(3);
    expect(source("themes/story.module.css")).toMatch(/\.words \{ animation: leave linear both;[^}]*var\(--next\) - 2%/);
  });
});
