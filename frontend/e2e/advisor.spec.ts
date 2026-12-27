import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test, type Page, type Route } from "@playwright/test";

/** The card advisor, answered with responses recorded from the real backend (see src/mocks/areas/advisor.ts). */
const recorded = JSON.parse(readFileSync(path.join(__dirname, "../src/mocks/areas/advisor-fixture.json"), "utf8"));
const WALLET = { card_ids: ["axis-atlas", "hdfc-infinia"], points_balances: { "axis-atlas": 40000, "hdfc-infinia": 100000 } };
const EMPTY = { card_ids: [], points_balances: {} };
const OPTIONS = {
  origin_airports: [], destinations: [], points_programs: [],
  cards: [
    { card_id: "axis-atlas", display_name: "Atlas", issuer: "Axis Bank" },
    { card_id: "hdfc-infinia", display_name: "Infinia Metal", issuer: "HDFC Bank" },
  ],
};

test.use({ serviceWorkers: "block" });

type Asked = { question: string; wallet_cards: string[]; points_balances: Record<string, number> };

async function stub(page: Page, { signedIn = true, wallet = WALLET as typeof EMPTY | typeof WALLET, ask }: { signedIn?: boolean; wallet?: object; ask?: (route: Route) => Promise<void> } = {}) {
  const asked: Asked[] = [];
  await page.route("**/auth/me", (route) => (signedIn ? route.fulfill({ json: { id: "u1", email: "student@example.com", status: "active" } }) : route.fulfill({ status: 401, json: {} })));
  await page.route("**/account/wallet/projection", (route) => route.fulfill({ json: wallet }));
  await page.route("**/planning/options", (route) => route.fulfill({ json: OPTIONS }));
  await page.route("**/advisor/ask", async (route) => {
    const body = route.request().postDataJSON() as Asked;
    asked.push(body);
    if (ask) return ask(route);
    await route.fulfill({ json: /DEL to LHR/.test(body.question) ? recorded.roadmap : recorded.audit });
  });
  await page.route("**/advisor/deals", (route) => route.fulfill({ json: recorded.business }));
  return asked;
}

async function noAxeViolations(page: Page) {
  const AxeBuilder = (await import("@axe-core/playwright")).default;
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
}

test("saved cards are checked at once, and a question gets a real answer", async ({ page }) => {
  const asked = await stub(page);
  await page.goto("/advisor");
  await expect(page.getByTestId("saved-cards")).toContainText("Axis Atlas");
  const values = page.getByTestId("wallet-values");
  await expect(values).toContainText("₹3.60");
  await expect(values.getByText("Not verified")).toBeVisible();
  expect(asked[0]?.wallet_cards).toEqual(WALLET.card_ids);

  await page.getByLabel("Ask about your cards").fill("Can I fly Delhi to London in business on points?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  const answer = page.getByTestId("advisor-answer");
  await expect(answer.getByRole("heading", { level: 2 })).toBeFocused();
  await expect(answer.getByTestId("flight-option").first()).toContainText("Move 45,000 HDFC Infinia points");
  await expect(answer).toContainText("We have not checked that seats are free");
  expect(asked.at(-1)?.points_balances).toEqual(WALLET.points_balances);

  // Neither codes nor the server's own made-up fare may reach the page.
  await expect(page.locator("main")).not.toContainText(/needs_verification|axis-atlas|hdfc-infinia|ba-avios|_TRAP|\bYQ\b/);
  await noAxeViolations(page);
});

test("a dearer points booking is never shown as a saving", async ({ page }) => {
  await stub(page);
  const dear = structuredClone(recorded.business);
  for (const deal of dear.deal_result.deals) deal.net_savings_vs_cash_minor = -1250000;
  await page.route("**/advisor/deals", (route) => route.fulfill({ json: dear }));
  await page.goto("/advisor");
  await page.getByRole("tab", { name: /Fly on points/ }).click();
  await page.getByRole("button", { name: "Show my options" }).click();
  await expect(page.getByLabel("Flying to")).toBeFocused();
  await page.getByLabel("Flying to").fill("LHR");
  await page.getByRole("option", { name: /Heathrow/ }).click();
  await page.locator("#flight-date").fill("2027-04-08");
  await page.getByLabel(/Cash price/).fill("30,000");
  await page.getByRole("button", { name: "Show my options" }).click();
  await expect(page.getByText("Pay cash for this one.")).toBeVisible();
  await expect(page.getByTestId("flight-option").first()).toContainText("₹12,500.00 more than paying cash");
  await expect(page.locator("main")).not.toContainText("less than paying cash");
  await noAxeViolations(page);
});

test("a hotel stay is compared at several point values and matched to the cards", async ({ page }) => {
  await stub(page, { ask: (route) => {
    const { question } = route.request().postDataJSON() as Asked;
    if (!question.includes("Marriott")) return route.fulfill({ json: recorded.audit });
    const option = { route_found: true, bonus_bp: 0, source_points_moved: null, points_received: null, note: null };
    return route.fulfill({ json: { ...recorded.audit, intent_kind: "points_transfer", computed_result: {
      target_program_id: "marriott-bonvoy", target_points: 120000, several_nights: false, hotel_price_missing: false,
      options: [{ ...option, source_program_id: "axis-atlas", source_points_needed: 60000, source_points_available: 40000, shortfall: 20000 }, { ...option, source_program_id: "hdfc-infinia", route_found: false }],
    } } });
  } });
  await page.route("**/advisor/hotel-arbitrage", (route) => {
    const body = route.request().postDataJSON() as { hotel_point_value_micro_major: number; nightly_cash_rates_minor: number[] };
    expect(body.nightly_cash_rates_minor).toEqual(Array(5).fill(1800000));
    const worth = (120000 * body.hotel_point_value_micro_major) / 10000;
    const cash = { option_kind: "cash", cash_outlay_minor: 9000000, points_spent: 0, net_effective_cost_minor: 9000000, free_nights_waived: 0 };
    const points = { option_kind: "points", cash_outlay_minor: 0, points_spent: 120000, net_effective_cost_minor: worth, free_nights_waived: 1 };
    return route.fulfill({ json: { kind: "luxury_stay", luxury_stay: { best_option_kind: worth < 9000000 ? "points" : "cash", options: [cash, points], provenance_warnings: ["award_stay_rule:marriott-bonvoy:needs_verification"] } } });
  });
  await page.goto("/advisor");
  await page.getByRole("tab", { name: /Cash or points/ }).click();
  await page.getByLabel("Nights").fill("5");
  await page.getByLabel(/Price per night/).fill("18,000");
  await page.getByLabel("Points per night").fill("30,000");
  await page.getByRole("button", { name: "Compare cash and points" }).click();
  const result = page.getByTestId("hotel-result");
  await expect(result.getByRole("heading", { level: 3 })).toHaveText("Use points if one is worth ₹0.50 or less to you");
  await expect(result.getByTestId("hotel-case")).toHaveCount(4);
  await expect(result).toContainText("You have 40,000, so you are 20,000 short.");
  await expect(result).toContainText("We have no rate on file for moving HDFC Infinia points");
  await noAxeViolations(page);
});

for (const [who, setup] of [["a signed-out visitor", { signedIn: false }], ["an empty wallet", { wallet: EMPTY }]] as const) {
  test(`${who} can pick cards for this visit`, async ({ page }) => {
    const asked = await stub(page, setup);
    await page.goto("/advisor");
    await expect(page.getByRole("heading", { name: "Pick your cards" })).toBeVisible();
    await expect(page.getByRole("link", { name: who === "an empty wallet" ? "Save cards in your wallet" : "Sign in to use your saved cards" })).toBeVisible();
    expect(asked).toEqual([]);
    await noAxeViolations(page);

    await page.getByRole("checkbox", { name: "Axis Atlas" }).check();
    await page.getByLabel("Axis Atlas points").fill("40,000");
    await expect(page.getByTestId("wallet-values")).toBeVisible();
    expect(asked[0]?.wallet_cards).toEqual(["axis-atlas"]);
  });
}

test("too many questions, a failure and a needed sign-in each say what to do", async ({ page }) => {
  let status = 429;
  await stub(page, { ask: (route) => (status === 200 ? route.fulfill({ json: recorded.audit }) : route.fulfill({ status, json: { detail: { code: "X_CODE", message: "Server words" } } })) });
  await page.goto("/advisor");
  const alert = page.locator("main").getByRole("alert");
  await expect(alert).toContainText("Wait a few minutes");
  await noAxeViolations(page);

  status = 500;
  await alert.getByRole("button", { name: "Try again" }).click();
  await expect(alert).toContainText("couldn’t work this out");
  await expect(page.locator("main")).not.toContainText(/X_CODE|Server words/);

  status = 401;
  await alert.getByRole("button", { name: "Try again" }).click();
  await expect(alert.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", /next=/);
});

test("a question it cannot read is not answered with someone else's flight", async ({ page }) => {
  await stub(page, { ask: (route) => route.fulfill({ json: recorded.roadmap }) });
  await page.goto("/advisor");
  await page.getByLabel("Ask about your cards").fill("Which card is best for dinner?");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("advisor-answer")).toContainText("We can’t answer that one yet");
  await expect(page.getByTestId("flight-option")).toHaveCount(0);
});
