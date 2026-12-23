import { test, expect } from "@playwright/test";
import { makePlan } from "./quick-form";

const BASE = "http://127.0.0.1:3000";

test.describe("I6 A11y & Map Parity", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto(BASE + "/plan?quick=1");

    await makePlan(page);

    await expect(page.getByTestId("results-view")).toBeVisible({ timeout: 15000 });
  });

  test("the interactive map is hidden from screen readers", async ({ page }) => {
    await expect(page.getByTestId("map-container")).toHaveAttribute("aria-hidden", "true");
  });

  test("itinerary map markers map exactly to the textual ordered list", async ({ page }) => {
    // Wait for markers to appear
    await page.locator(".maplibregl-marker").first().waitFor({ state: 'visible', timeout: 5000 }).catch(() => {});
    const markers = await page.locator(".maplibregl-marker").count();
    const listItems = await page.locator("ol.itinerary-list > li").count();
    expect(markers).toBe(listItems);
  });
});
