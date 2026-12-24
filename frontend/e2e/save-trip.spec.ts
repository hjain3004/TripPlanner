import { expect, test, type Page } from "@playwright/test";
import { fillTrip, makePlan, nextStep } from "./quick-form";

type Mocks = {
  worker: { use: (...handlers: unknown[]) => void; resetHandlers: () => void };
  http: Record<"get" | "post", (path: string, answer: () => unknown) => unknown>;
  HttpResponse: { json: (body: unknown, init?: { status: number }) => unknown };
};

/** A finished plan made by the signed-in mock visitor, counting every request that saves it. */
async function plan(page: Page) {
  const saves: string[] = [];
  page.on("request", (request) => { if (request.method() === "POST" && request.url().endsWith("/account/trips")) saves.push(request.postData() ?? ""); });
  await page.goto("/plan?quick=1");
  await makePlan(page);
  await expect(page.getByTestId("results-view")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("button", { name: "Save trip" })).toBeVisible();
  return saves;
}

/** Answers saving with an error until `allowSaving`. */
const refuse = (page: Page, status: number, detail: unknown) => page.evaluate(([code, body]) => {
  const { worker, http, HttpResponse } = (globalThis as unknown as { __msw: Mocks }).__msw;
  worker.use(http.post("*/account/trips", () => HttpResponse.json({ detail: body }, { status: code as number })));
}, [status, detail] as const);
const allowSaving = (page: Page) => page.evaluate(() => (globalThis as unknown as { __msw: Mocks }).__msw.worker.resetHandlers());

/** Moves inside the app: a reload would empty the mock account. */
const goTo = (page: Page, path: string) => page.evaluate((to) => (window as unknown as { next: { router: { push: (to: string) => void } } }).next.router.push(to), path);

test("a plan is saved once, with its name, and is in the list straight away", async ({ page }) => {
  const saves = await plan(page);
  await page.getByRole("button", { name: "Save trip" }).click();
  await page.getByLabel("Name (optional)").fill("Singapore with Mum");
  // Two presses before the page can react, as an impatient double click makes.
  await page.getByRole("dialog").getByRole("button", { name: "Save trip" }).evaluate((button: HTMLButtonElement) => { button.click(); button.click(); });

  await expect(page.getByText("Saved to your trips")).toBeVisible();
  await expect(page.getByRole("dialog")).toBeHidden();
  await expect(page.getByRole("button", { name: "Save trip" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Open saved trip" })).toBeFocused();
  expect(saves).toHaveLength(1);

  await goTo(page, "/trips");
  await expect(page.getByRole("link", { name: /^Open Singapore with Mum/ })).toHaveCount(1);
});

test("a change made after saving is not called saved until it is", async ({ page }) => {
  await plan(page);
  await page.getByRole("button", { name: "Save trip" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Save trip" }).click();
  await expect(page.getByText("Saved to your trips")).toBeVisible();

  await page.getByRole("button", { name: /^Remove / }).first().click();
  await expect(page.getByText("Saved, but without your latest changes")).toBeVisible();
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Saved to your trips")).toBeVisible();
  await page.getByRole("link", { name: "Open saved trip" }).click();
  await expect(page.getByTestId("version-age")).toContainText("This is version 2");
});

test("a failed save says so, keeps the name and can be tried again", async ({ page }) => {
  const saves = await plan(page);
  await refuse(page, 503, { code: "SAVED_TRIPS_UNAVAILABLE", message: "Saved trips are unavailable." });
  await page.getByRole("button", { name: "Save trip" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name (optional)").fill("Second try");
  await dialog.getByRole("button", { name: "Save trip" }).click();
  await expect(dialog.getByRole("alert")).toContainText("Saving isn’t working right now");
  await expect(page.getByText("Saved to your trips")).toHaveCount(0);

  await allowSaving(page);
  await dialog.getByRole("button", { name: "Save trip" }).click();
  await expect(page.getByText("Saved to your trips")).toBeVisible();
  // The same request again, so the server could tell it was a repeat.
  expect(saves).toHaveLength(2);
  expect(saves[1]).toBe(saves[0]);
});

test("an expired sign-in leads back to the same plan", async ({ page }) => {
  await plan(page);
  await refuse(page, 401, "Not authenticated");
  await page.getByRole("button", { name: "Save trip" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Save trip" }).click();
  await expect(page.getByRole("dialog").getByRole("link", { name: "Sign in" })).toHaveAttribute("href", /next=%2Fplan%3Fsession%3D/);
});

test("without an account, the form and the plan both say how to be able to save", async ({ page }) => {
  // The mocks answer before Playwright can, so the visitor is signed out as the mocks are set up.
  await page.addInitScript(() => {
    let mocks: Mocks;
    Object.defineProperty(globalThis, "__msw", {
      get: () => mocks,
      set: (made: Mocks) => {
        mocks = made;
        made.worker.use(made.http.get("*/auth/me", () => made.HttpResponse.json({ detail: "Not authenticated" }, { status: 401 })));
      },
    });
  });
  await page.goto("/plan?quick=1&to=SIN");
  await expect(page.getByText(/^Want to keep this plan\?/)).toBeVisible();
  await fillTrip(page);
  for (let step = 0; step < 3; step += 1) await nextStep(page);
  await expect(page.getByText("Is there anything we must plan around?")).toHaveCount(0);
  await page.getByRole("button", { name: "Make my plan" }).click();
  await expect(page.getByTestId("results-view")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("button", { name: "Save trip" })).toHaveCount(0);
  await expect(page.getByTestId("save-trip").getByRole("link", { name: "sign in" })).toHaveAttribute("href", /^\/sign-in\?next=/);
});

test("no aXe violations while saving and once saved", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "chromium", "aXe only in chromium");
  const AxeBuilder = (await import("@axe-core/playwright")).default;
  await plan(page);
  await page.getByRole("button", { name: "Save trip" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.waitForTimeout(300);
  expect((await new AxeBuilder({ page }).include("[role=dialog]").analyze()).violations).toEqual([]);
  await page.getByRole("dialog").getByRole("button", { name: "Save trip" }).click();
  await expect(page.getByText("Saved to your trips")).toBeVisible();
  await expect(page.getByRole("dialog")).toBeHidden();
  expect((await new AxeBuilder({ page }).include("[data-testid=save-trip]").analyze()).violations).toEqual([]);
});
