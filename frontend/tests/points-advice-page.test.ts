import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { BookingChecklist } from "../src/components/product/booking-checklist";
import { TransferPlanPanel } from "../src/components/product/transfer-plan-panel";
import type { PlanOptionsOut, TransferAdvice } from "../src/lib/api";
import { balanceText, programsShown } from "../src/lib/plan/points-programs";
import { createCheckTaxesReport } from "../src/mocks/handlers";

const wordsOf = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/&#x27;/g, "'").replace(/\s+/g, " ");
const SITE = "https://www.singaporeair.com/en_UK/ppsclub-krisflyer/";
const VERIFY = `VERIFY (blocking): Confirm economy award space for 1 traveler from DEL to SIN for your selected dates at ${SITE}. Do NOT transfer until you can see the seats. Transfers are irreversible.`;

const taxes = createCheckTaxesReport().transfer_advice!;
const withFirstStep: TransferAdvice = {
  ...taxes,
  plans: taxes.plans.map((plan) => ({ ...plan, checklist_steps: [VERIFY, ...plan.checklist_steps.slice(1)] })),
  infeasible: [{ award_id: "a", best_path: [], shortfall_points: 1, shortfall_currency: "krisflyer", note: "Need 1 more point." }],
};
const payCash: TransferAdvice = {
  ...withFirstStep,
  recommendation: { ...taxes.recommendation, kind: "PAY_CASH", reason: "Your points are worth more kept.", max_taxes_minor: null },
};
const panel = (advice: TransferAdvice) => renderToStaticMarkup(createElement(TransferPlanPanel, { advice, currency: "INR" }));

describe("when the advice is to pay cash", () => {
  it("gives the reason and never says how to move the points", () => {
    const text = wordsOf(panel(payCash));
    expect(text).toContain("Your points are worth more kept.");
    for (const part of ["Before you transfer", "Transfer path", "Verify award availability", "Savings vs cash", "Do NOT transfer"]) expect(text).not.toContain(part);
  });
  it("still offers the comparison behind it", () => {
    expect(wordsOf(panel(payCash))).toContain("See the points option we compared");
    expect(panel({ ...payCash, plans: [] })).not.toContain("we compared");
  });
});

describe("the check to make before moving points", () => {
  it("is in plain words, with the airline's site as a short link", () => {
    const html = panel(withFirstStep);
    expect(html).not.toContain("VERIFY (blocking)");
    expect(wordsOf(html)).toContain("Check this first: Confirm economy award space");
    expect(html).toContain(`href="${SITE}"`);
    expect(wordsOf(html)).not.toContain(SITE);
    expect(wordsOf(html)).toMatch(/at singaporeair\.com ?\. Do NOT transfer until you can see the seats\./);
  });
  it("keeps the link outside the tick button in the checklist", () => {
    const html = renderToStaticMarkup(createElement(BookingChecklist, { steps: [VERIFY] }));
    expect(html.match(/<button[\s\S]*?<\/button>/)?.[0]).not.toContain("<a ");
    expect(html).toContain(`href="${SITE}"`);
    expect(wordsOf(html)).not.toContain(SITE);
    expect(html).not.toContain("VERIFY (blocking)");
  });
  it("never turns another kind of address into a link", () => {
    expect(renderToStaticMarkup(createElement(BookingChecklist, { steps: ["See javascript:alert(1) or http://example.com/x"] }))).not.toContain("<a ");
  });
  it("names options that fell short in plain words", () => {
    expect(wordsOf(panel(withFirstStep))).not.toContain("Infeasible");
    expect(wordsOf(panel(withFirstStep))).toContain("Need 1 more point.");
  });
});

describe("choosing which points to fill in", () => {
  const program = (program_id: string, display_name: string) => ({ program_id, display_name, needs_verification: true });
  const programs = [
    program("axis-atlas", "Axis Bank EDGE Miles (Atlas)"), program("axis-magnus", "Axis Bank EDGE Rewards (Magnus / Reserve)"), program("chase-ur", "Chase Ultimate Rewards"),
    program("hdfc-infinia", "HDFC Bank Infinia / Diners Club Black Points"), program("krisflyer", "Singapore Airlines KrisFlyer"),
    ...Array.from({ length: 12 }, (_, n) => program(`other-${n}`, `Other ${n}`)),
  ];
  const card = (card_id: string, issuer: string): PlanOptionsOut["cards"][number] => ({ card_id, display_name: card_id, issuer, country: "IN", is_eligible: true });
  const cards = [card("axis-atlas", "Axis Bank"), card("hdfc-infinia", "HDFC Bank"), card("chase-sapphire", "Chase"), card("au-altura", "AU Small Finance Bank")];
  const ids = (chosen: string[], kept: string[] = [], search = "") => programsShown(programs, { cards, chosen, kept, search }).map((p) => p.program_id);

  it("shows the points of the chosen cards, and nothing for a card without any", () => {
    expect(ids(["hdfc-infinia"])).toEqual(["hdfc-infinia"]);
    expect(ids(["axis-atlas"])).toEqual(["axis-atlas"]);
    expect(ids(["chase-sapphire"])).toEqual(["chase-ur"]);
    expect(ids(["au-altura"])).toEqual([]);
    expect(ids([])).toEqual([]);
  });
  it("keeps boxes already filled in, and finds the rest by name", () => {
    expect(ids(["hdfc-infinia"], ["krisflyer"])).toEqual(["hdfc-infinia", "krisflyer"]);
    expect(ids(["hdfc-infinia"], [], "singapore kris")).toEqual(["krisflyer"]);
    expect(ids([], [], "nothing")).toEqual([]);
  });
  it("shows every box when there are only a few", () => {
    expect(programsShown(programs.slice(0, 5), { cards, chosen: [], kept: [], search: "" })).toHaveLength(5);
  });
  it("does not say points twice", () => {
    expect(balanceText(90000, "HDFC Bank Infinia / Diners Club Black Points")).toBe("90,000 HDFC Bank Infinia / Diners Club Black Points");
    expect(balanceText(100000, "Axis Bank EDGE Miles (Atlas)")).toBe("1,00,000 Axis Bank EDGE Miles (Atlas)");
    expect(balanceText(500, "Singapore Airlines KrisFlyer")).toBe("500 Singapore Airlines KrisFlyer points");
  });
});

// The compiler Next uses drops the space at the start of text that runs over a line end and has
// an entity such as &rsquo; in it, so "<Link>Sign in</Link> before" reads "Sign inbefore".
it("no text loses the space after a link or a value", () => {
  const root = join(process.cwd(), "src");
  const lost = readdirSync(root, { recursive: true, encoding: "utf8" }).filter((file) => file.endsWith(".tsx")).flatMap((file) =>
    [...readFileSync(join(root, file), "utf8").matchAll(/(?:<\/[\w.]+>|\/>|\})( [^<{}]*)(?=[<{])/g)]
      .filter(([, text]) => text?.includes("\n") && /&#?\w+;/.test(text)).map(([, text]) => `${file}: ${text?.trim().slice(0, 60)}`));
  expect(lost).toEqual([]);
});
