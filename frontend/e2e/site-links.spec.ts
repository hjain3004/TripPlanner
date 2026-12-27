import { expect, test } from "@playwright/test";

// Only a production build shows this: the dev server never prefetches.
test("the header takes you from an open quick form back to the start of planning", async ({ page }) => {
  await page.goto("/plan?quick=1");
  await expect(page.locator("h1")).toContainText("Where are you going?");
  await page.waitForLoadState("networkidle");
  const menu = page.getByRole("button", { name: "Open menu" });
  if (await menu.isVisible()) await menu.click();
  await page.getByRole("link", { name: "Plan a trip" }).filter({ visible: true }).click();
  await expect(page).toHaveURL(/\/plan$/);
  await expect(page.locator("h1")).toContainText("Plan a trip");
});

test("every header link opens a page that exists", async ({ page }) => {
  await page.goto("/how-it-works");
  const links = await page.locator("header nav a").evaluateAll((all) => all.map((link) => (link as HTMLAnchorElement).pathname));
  expect(links.length).toBeGreaterThan(0);
  for (const link of new Set(links)) expect((await page.request.get(link)).status(), link).toBe(200);
});

test("an unknown address gets a page with a way on", async ({ page }) => {
  await page.goto("/no-such-page");
  await expect(page.locator("h1")).toHaveText("This page isn\u2019t here");
  await expect(page.getByRole("main").getByRole("link", { name: "Plan a trip" })).toBeVisible();
});
