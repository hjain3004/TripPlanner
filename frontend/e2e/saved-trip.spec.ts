import { expect, test, type Page } from "@playwright/test";

/** Saves one trip in the mock account, then reaches it the way a visitor does: from the list. */
async function openSavedTrip(page: Page) {
  await page.goto("/wallet");
  await expect(page.getByRole("heading", { name: "Your wallet", level: 1 })).toBeVisible();
  await expect(page.getByTestId("wallet-card-product")).toBeVisible();
  const status = await page.evaluate(async () => {
    const wallet = performance.getEntriesByType("resource").map((entry) => entry.name).find((name) => name.endsWith("/account/wallet"));
    if (!wallet) return 0;
    const answer = await fetch(wallet.replace("/account/wallet", "/account/trips"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: "e2e-session", client_event_id: "e2e-save" }),
    });
    return answer.status;
  });
  expect(status).toBe(201);
  // On a phone the links sit behind the menu; the address change is the same either way.
  await page.evaluate(() => (window as unknown as { next: { router: { push: (to: string) => void } } }).next.router.push("/trips"));
  await page.getByRole("link", { name: /^Open / }).click();
  await expect(page.getByTestId("saved-plan")).toBeVisible();
}

test("a saved trip opens to read, takes an update and keeps its older version", async ({ page }) => {
  await openSavedTrip(page);

  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Delhi to Singapore");
  await expect(page.getByTestId("version-age")).toContainText("This is version 1");
  await expect(page.getByRole("heading", { name: "Itinerary" })).toBeVisible();
  // A saved version is a record: nothing in it can be changed.
  await expect(page.getByRole("button", { name: /^(Drag handle|Move|Remove|Replace|Add activity)/ })).toHaveCount(0);

  await page.getByRole("button", { name: "Update with current rules" }).click();
  await expect(page.getByTestId("update-done")).toContainText("Version 2 is ready and shown below.", { timeout: 15_000 });
  await expect(page.getByTestId("version-age")).toContainText("This is version 2");

  await page.getByTestId("version-list").getByRole("link", { name: /^Version 1,/ }).click();
  await expect(page.getByTestId("version-age")).toContainText("This is version 1");
  await expect(page.getByTestId("update-done")).toContainText("Version 2 is ready.");
  await page.getByRole("link", { name: "open version 2" }).click();
  await expect(page.getByTestId("version-age")).toContainText("This is version 2");
});

test("deleting a saved trip goes back to the list without it", async ({ page }) => {
  await openSavedTrip(page);
  await page.getByRole("button", { name: "Delete Delhi to Singapore" }).click();
  await page.getByRole("button", { name: "Delete trip" }).click();
  await expect(page.getByTestId("trips-empty")).toBeVisible();
});

test("a trip that is not there says so and points back to the list", async ({ page }) => {
  await page.goto("/trips/no-such-trip");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("This trip isn’t here");
  await expect(page.getByRole("link", { name: "See your trips" })).toHaveAttribute("href", "/trips");
});
