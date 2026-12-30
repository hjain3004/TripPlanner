import { test, expect } from "@playwright/test";
import { makePlan } from "./quick-form";

test("a plan for someone with no card says how to pay in plain words", async ({ page }) => {
  await page.addInitScript(() => {
    // The mock plan always picks a card, so its answer is changed to one with none.
    const read = Response.prototype.text;
    Response.prototype.text = async function text() {
      return (await read.call(this)).replaceAll('"card_id":"hdfc-infinia"', '"card_id":"cash_only"').replaceAll('"card_id":"axis-atlas"', '"card_id":"cash_only"');
    };
  });
  await page.goto("/plan?quick=1");
  await makePlan(page);
  await expect(page.getByTestId("results-view")).toBeVisible({ timeout: 15000 });
  const guidance = page.getByTestId("attached-payment-guidance").first();
  await expect(guidance.getByTestId("card-badge")).toHaveText("Pay with cash or any card");
  await expect(guidance.getByRole("button", { name: /^Why pay with cash or any card for / })).toHaveText("Why?");
  await expect(page.getByRole("heading", { name: "Cash or any card", exact: true }).first()).toBeVisible();
  await expect(page.getByText(/cash_only/i)).toHaveCount(0);
});
