import { test, expect } from "@playwright/test";
import { fillTrip, makePlan, nextStep } from "./quick-form";

const PLAN_URL = "http://localhost:3000/plan?quick=1";

test.describe("Quick form", () => {
  test("goes from a city name to a finished plan with its own address", async ({ page }) => {
    await page.goto(PLAN_URL);
    await expect(page.locator("h1")).toContainText("Where are you going?");
    await fillTrip(page);
    await nextStep(page);
    await expect(page.locator("h1:focus")).toHaveText("Your cards and points");
    await nextStep(page);
    await expect(page.locator("h1")).toContainText("Trip preferences");
    await page.getByText("Nature", { exact: true }).click();
    await nextStep(page);
    await expect(page.locator("h1")).toContainText("Review your trip");
    await expect(page.getByText("Delhi to Singapore")).toBeVisible();
    // The planner may not assume this one, so the form asks before it goes on.
    await page.getByRole("button", { name: "Make my plan" }).click();
    await expect(page.getByText("Choose one so we know what to plan around.")).toBeVisible();
    await page.getByRole("radio", { name: /^No, nothing/ }).check();
    await page.getByRole("button", { name: "Make my plan" }).click();
    await expect(page.getByTestId("results-view")).toBeVisible({ timeout: 15000 });
    await expect(page).toHaveURL(/\/plan\?session=/);
    // The mock forgets its plans on reload, exactly as the server does once one has expired.
    await page.reload();
    await expect(page.getByText("This plan is no longer here")).toBeVisible({ timeout: 15000 });
    await page.getByRole("link", { name: "Plan it again" }).click();
    await expect(page.locator("h1")).toContainText("Plan a trip");
  });

  test("says what is wrong with a trip it cannot plan, and moves to the first problem", async ({ page }) => {
    await page.goto(PLAN_URL);
    await page.fill("#origin", "del");
    await page.fill("#destination", "Xyzzyqq");
    await page.fill("#start-date", "2020-01-01");
    await page.fill("#end-date", "2020-01-02");
    await page.fill("#travelers", "40");
    await nextStep(page);
    await expect(page.locator("#destination")).toBeFocused();
    await expect(page.getByText("Choose where you are going. Type any town or city in the world.")).toBeVisible();
    await expect(page.getByText("That day has passed. Choose a later one.")).toBeVisible();
    await expect(page.getByText("We plan trips of 3 to 7 nights. This one is 1.")).toBeVisible();
    await expect(page.getByText("We can plan for up to 20 travelers.")).toBeVisible();
    await page.fill("#destination", "Timbuktu");
    await page.locator("#origin").focus();
    await expect(page.locator("#destination")).toHaveValue("Timbuktu, Mali");
    await expect(page.getByText("Choose where you are going.")).toBeHidden();
  });

  test("a link can fill in the destination, which stays the visitor's to change", async ({ page }) => {
    await page.goto(`${PLAN_URL}&to=G1857910`);
    await expect(page.locator("#destination")).toHaveValue("Kyoto, Japan");
    await page.fill("#destination", "");
    await expect(page.locator("#destination")).toHaveValue("");
    await page.fill("#destination", "Reykjavik");
    await page.locator("#origin").focus();
    await expect(page.locator("#destination")).toHaveValue("Reykjavik, Iceland");
    for (const unusable of ["G999999999", "ZZZ", "%3Cscript%3E"]) {
      await page.goto(`${PLAN_URL}&to=${unusable}`);
      await expect(page.locator("#origin")).toBeVisible();
      await expect(page.locator("#destination")).toHaveValue("");
    }
  });

  test("a city can be picked with the keyboard alone", async ({ page }) => {
    await page.goto(PLAN_URL);
    await page.locator("#destination").focus();
    await page.keyboard.type("timbuk");
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Enter");
    await expect(page.locator("#destination")).toHaveValue("Timbuktu, Mali");
  });

  test("questions from planning come back to the filled-in form", async ({ page }) => {
    await page.goto(PLAN_URL);
    await page.waitForFunction(() => !!(globalThis as unknown as Record<string, unknown>).__msw);
    await page.evaluate(() => {
      const msw = (globalThis as unknown as Record<string, unknown>).__msw as {
        worker: { use: (...h: unknown[]) => void };
        http: { get: (p: string, h: () => unknown) => unknown };
        HttpResponse: { json: (d: unknown) => unknown };
      };
      msw.worker.use(msw.http.get("http://localhost:8000/plan/:jobId", () => msw.HttpResponse.json({
        job_id: "clarify-001", status: "needs_clarification", stage: null, stage_index: null, stages_total: 6,
        unresolved: ["Which city are you leaving from?"],
      })));
    });
    await makePlan(page);
    await expect(page.getByText("A few details needed")).toBeVisible({ timeout: 10000 });
    await page.getByRole("button", { name: "Fix these details" }).click();
    await expect(page.getByText("Which city are you leaving from?")).toBeVisible();
    await expect(page.getByText("Delhi to Singapore")).toBeVisible();
  });

  test("no aXe violations on the trip and cards steps", async ({ page }, testInfo) => {
    test.skip(testInfo.project.name !== "chromium", "aXe only in chromium");
    const AxeBuilder = (await import("@axe-core/playwright")).default;
    await page.goto(PLAN_URL);
    await fillTrip(page);
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
    await nextStep(page);
    await expect(page.locator("h1")).toContainText("Your cards and points");
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  });
});
