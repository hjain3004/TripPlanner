import { test, expect, type Page } from "@playwright/test";
import { nextStep } from "./quick-form";

const YEAR = new Date().getFullYear() + 1;
const place = (code: string, name: string) => ({ code, name, country_code: null, airports: [], available: true, prices_available: true });

test.use({ serviceWorkers: "block" });

test.beforeEach(async ({ page }) => {
  await page.route("**/planning/options", (route) => route.fulfill({ json: {
    origins: [place("DEL", "Delhi"), place("BOM", "Mumbai")], destinations: [place("SIN", "Singapore"), place("PAR", "Paris")],
    cards: [], points_programs: [], min_nights: 3, max_nights: 7, max_travelers: 20,
  } }));
});

const signedOut = (page: Page) => page.route("**/auth/me", (route) => route.fulfill({ status: 401, json: { detail: "Not authenticated" } }));

test("one traveler is the answer the first guided question starts with", async ({ page }) => {
  const question = {
    id: "trip_essentials", prompt: "Where are you headed?", phase: "core", answer_kind: "trip_essentials", required: true, allow_delegate: false,
    control: { type: "trip_essentials", fields: ["origin", "destination", "start_date", "end_date", "travelers"], allow_skip: false, options: [] },
  };
  const session = {
    id: "s1", user_id: "u1", status: "interviewing", version: 0, created_at: `${YEAR}-01-01T00:00:00Z`, updated_at: `${YEAR}-01-01T00:00:00Z`, expires_at: `${YEAR}-12-28T00:00:00Z`,
    current_question: question, question_catalog: [question], suggested_question_ids: [], progress: { completed: 0, minimum_total: 8, maximum_total: 12, status: "interviewing" },
    answers: {}, events: [], assistance_status: "not_run", pending_profile_updates: [], brief: null, planning_job_id: null,
  };
  let sent: { payload?: { travelers?: number } } = {};
  await page.route("**/auth/me", (route) => route.fulfill({ json: { id: "u1", email: "student@example.com", status: "active" } }));
  await page.route("**/planning/sessions", (route) => route.fulfill({ status: 201, json: session }));
  await page.route("**/planning/sessions/s1/answers", (route) => { sent = route.request().postDataJSON(); return route.fulfill({ json: session }); });
  await page.goto("/plan/conversation");
  await expect(page.getByRole("spinbutton", { name: "Travelers" })).toHaveValue("1");
  await page.locator('[id$="-origin"]').first().fill("Delhi");
  await page.locator('[id$="-destination"]').first().fill("Singapore");
  await page.locator('[id$="-start"]').first().fill(`${YEAR}-08-01`);
  await page.locator('[id$="-end"]').first().fill(`${YEAR}-08-05`);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect.poll(() => sent.payload?.travelers).toBe(1);
});

test("choosing a departure city keeps the film's last picture, and a refresh keeps the city", async ({ page }) => {
  await signedOut(page);
  await page.goto("/plan?quick=1&to=SIN&from=singapore-sunrise");
  await expect(page.getByTestId("plan-arrival")).toHaveCount(1);
  await page.fill("#origin", "Delhi");
  await expect(page).toHaveURL(/leaving=DEL/);
  await expect(page.getByTestId("plan-arrival")).toHaveCount(1);
  await page.reload();
  await expect(page.locator("#origin")).toHaveValue("Delhi (DEL)");
  await expect(page.getByTestId("plan-arrival")).toHaveCount(1);
});

test("changing the departure city leaves the visitor's own choices alone", async ({ page }) => {
  await signedOut(page);
  await page.goto("/plan?quick=1&to=SIN&spend=luxury");
  await expect(page.locator("#destination")).toHaveValue("Singapore (SIN)");
  await page.fill("#origin", "Delhi");
  await page.fill("#start-date", `${YEAR}-08-01`);
  await page.fill("#end-date", `${YEAR}-08-05`);
  await page.fill("#travelers", "2");
  await nextStep(page);
  await nextStep(page);
  const spending = (value: string) => page.locator(`input[name="budget-style"][value="${value}"]`);
  await expect(spending("luxury")).toBeChecked();
  await spending("budget").check({ force: true });
  const back = page.getByRole("button", { name: "Back", exact: true });
  await back.click();
  await expect(spending("budget")).toHaveCount(0);
  await back.click();
  await page.fill("#origin", "Mumbai");
  await expect(page).toHaveURL(/leaving=BOM/);
  await nextStep(page);
  await nextStep(page);
  await expect(spending("budget")).toBeChecked();
});

test("a link to another city is followed while the form is open", async ({ page }) => {
  await signedOut(page);
  await page.goto("/plan?quick=1&to=SIN");
  await expect(page.locator("#destination")).toHaveValue("Singapore (SIN)");
  await page.evaluate(() => window.history.pushState(null, "", "/plan?quick=1&to=PAR"));
  await expect(page.locator("#destination")).toHaveValue("Paris (PAR)");
});
