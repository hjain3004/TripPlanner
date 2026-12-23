import { expect, test } from "@playwright/test";

// Only a production build shows this: the dev server never prefetches.
test("the header takes you from an open quick form back to the start of planning", async ({ page }) => {
  await page.goto("/plan?quick=1");
  await expect(page.locator("h1")).toContainText("Where are you going?");
  await page.waitForLoadState("networkidle");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Plan a trip" }).click();
  await expect(page).toHaveURL(/\/plan$/);
  await expect(page.locator("h1")).toContainText("Plan a trip");
});

test("sign in and create account switch in place", async ({ page }) => {
  await page.route("**/auth/me", (route) => route.fulfill({ status: 401, json: { detail: "Not signed in" } }));
  await page.goto("/sign-in?mode=register");
  await expect(page.locator("h1")).toContainText("Create your account");
  await page.waitForLoadState("networkidle");
  await page.locator("main").getByRole("link", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/sign-in$/);
  await expect(page.locator("h1")).toHaveText("Sign in");
});
