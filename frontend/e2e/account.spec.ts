import { readFile } from "node:fs/promises";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";

/** The API is stubbed with `page.route`; the account's state lives in the test. */
test.use({ serviceWorkers: "block" });

const USER = { id: "u1", email: "student@example.com", status: "active" };
const OLD = "the old password";
const NEW = "four unrelated words";
const EXPORT = JSON.stringify({ user: USER, wallet_entries: [], trips: [], exported_at: "2026-12-24T08:00:00Z" });
const WRONG = { detail: { code: "PASSWORD_INCORRECT", message: "That password is not correct, or too many attempts were made." } };

async function mockAccount(page: Page, { signedIn = true } = {}) {
  const state = { signedIn, password: OLD, csrf: "csrf-1", refused: 0 };
  const cookie = () => page.context().addCookies([{ name: "tp_csrf", value: state.csrf, domain: "localhost", path: "/" }]);
  if (signedIn) await cookie();

  // Like the server: a request whose header is not the current token is refused.
  const allowed = (route: Route) => {
    if (route.request().method() === "OPTIONS" || route.request().headers()["x-csrf-token"] === state.csrf) return true;
    state.refused += 1;
    return false;
  };
  await page.route("**/auth/me", (route) => (state.signedIn ? route.fulfill({ json: USER }) : route.fulfill({ status: 401, json: { detail: "Not authenticated" } })));
  await page.route("**/account/export", (route) => (allowed(route)
    ? route.fulfill({ body: EXPORT, contentType: "application/json", headers: { "Content-Disposition": 'attachment; filename="cardinerary-data-2026-12-24.json"' } })
    : route.fulfill({ status: 403, json: { detail: "CSRF check failed" } })));
  await page.route("**/account/password", async (route) => {
    if (!allowed(route)) return route.fulfill({ status: 403, json: { detail: "CSRF check failed" } });
    const body = route.request().postDataJSON() as { current_password: string; new_password: string };
    if (body.current_password !== state.password) return route.fulfill({ status: 403, json: WRONG });
    state.password = body.new_password;
    state.csrf = "csrf-2";
    await cookie();
    return route.fulfill({ status: 204 });
  });
  await page.route("**/account/delete", async (route) => {
    if (!allowed(route)) return route.fulfill({ status: 403, json: { detail: "CSRF check failed" } });
    const body = route.request().postDataJSON() as { password: string };
    if (body.password !== state.password) return route.fulfill({ status: 403, json: WRONG });
    state.signedIn = false;
    return route.fulfill({ status: 204 });
  });
  return state;
}

async function openAccount(page: Page) {
  await page.goto("/account");
  await expect(page.getByTestId("account-email")).toHaveText(USER.email);
}

async function fillPasswords(page: Page, current: string, next = NEW, repeat = next) {
  await page.getByLabel("Current password").fill(current);
  await page.getByLabel("New password", { exact: true }).fill(next);
  await page.getByLabel("New password again").fill(repeat);
}

test("a signed-out visitor signs in and comes back", async ({ page }) => {
  const state = await mockAccount(page, { signedIn: false });
  await page.route("**/auth/login", (route) => { state.signedIn = true; return route.fulfill({ json: USER }); });

  await page.goto("/account");
  await expect(page.getByTestId("signed-out")).toBeVisible();
  await expect(page.getByRole("button", { name: "Delete my account" })).toHaveCount(0);
  await page.getByTestId("signed-out").getByRole("link", { name: "Sign in" }).click();
  await page.getByLabel("Email").fill(USER.email);
  await page.getByLabel("Password", { exact: true }).fill(OLD);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/account$/);
  await expect(page.getByTestId("account-email")).toHaveText(USER.email);
});

test("the data downloads as the server's own file", async ({ page }) => {
  await mockAccount(page);
  await openAccount(page);
  const arriving = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download my data" }).click();
  const file = await arriving;
  expect(file.suggestedFilename()).toBe("cardinerary-data-2026-12-24.json");
  expect(await readFile(await file.path(), "utf8")).toBe(EXPORT);
  await expect(page.getByText("cardinerary-data-2026-12-24.json")).toBeVisible();
  expect(new URL(page.url()).search).toBe("");
});

test("the password changes, the fields empty, and the next action uses the new token", async ({ page }) => {
  const state = await mockAccount(page);
  await openAccount(page);
  await expect(page.getByLabel("Current password")).toHaveAttribute("autocomplete", "current-password");
  await expect(page.getByLabel("New password", { exact: true })).toHaveAttribute("autocomplete", "new-password");
  await expect(page.getByLabel("New password again")).toHaveAttribute("autocomplete", "new-password");

  await fillPasswords(page, OLD);
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByText("Your password is changed.")).toBeFocused();
  for (const label of ["Current password", "New password", "New password again"]) await expect(page.getByLabel(label, { exact: true })).toHaveValue("");

  const arriving = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download my data" }).click();
  await arriving;
  expect(state.refused).toBe(0);
  expect(page.url()).not.toContain("password");
});

test("problems with the password are explained where they are", async ({ page }) => {
  await mockAccount(page);
  await openAccount(page);

  await fillPasswords(page, OLD, "too short");
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByLabel("New password", { exact: true })).toBeFocused();
  await expect(page.getByLabel("New password", { exact: true })).toHaveAccessibleDescription(/Use at least 12 characters\. This has 9\./);

  await fillPasswords(page, OLD, NEW, "four unrelated wrds");
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByLabel("New password again")).toHaveAccessibleDescription("This doesn’t match the new password.");

  await fillPasswords(page, "not my password");
  await page.getByRole("button", { name: "Change password" }).click();
  const current = page.getByLabel("Current password");
  await expect(current).toHaveAccessibleDescription(/After 10 wrong attempts, wait 15 minutes/);
  await expect(current).toBeFocused();
  await expect(current).toHaveValue("");
  await expect(page.getByLabel("New password", { exact: true })).toHaveValue(NEW);

  await page.route("**/account/password", (route) => route.fulfill({
    status: 429,
    headers: { "Retry-After": "90", "Access-Control-Expose-Headers": "Retry-After", "Access-Control-Allow-Origin": new URL(page.url()).origin, "Access-Control-Allow-Credentials": "true" },
    json: { detail: { code: "RATE_LIMITED", message: "Too many requests." } },
  }));
  await current.fill(OLD);
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Your password was not changed. Too many tries in a short time. Wait 2 minutes" })).toBeVisible();
});

test("deleting works by keyboard alone and leaves the visitor signed out", async ({ page }) => {
  const state = await mockAccount(page);
  await openAccount(page);
  const trigger = page.getByRole("button", { name: "Delete my account" });
  const dialog = page.getByRole("alertdialog", { name: "Delete your account?" });

  await trigger.focus();
  await page.keyboard.press("Enter");
  await expect(dialog).toHaveAccessibleDescription(/can’t be undone/);
  await expect(dialog.getByLabel("Your password")).toBeFocused();
  // Tab stays inside the dialog.
  for (let step = 0; step < 4; step += 1) {
    await page.keyboard.press("Tab");
    expect(await dialog.evaluate((box) => box.contains(document.activeElement))).toBe(true);
  }
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(trigger).toBeFocused();
  expect(state.signedIn).toBe(true);

  await page.keyboard.press("Enter");
  await page.keyboard.press("Enter");
  await expect(dialog.getByLabel("Your password")).toHaveAccessibleDescription("Enter your password to delete the account.");
  await page.keyboard.type("not my password");
  await page.keyboard.press("Enter");
  await expect(dialog.getByLabel("Your password")).toHaveAccessibleDescription(/That password didn’t work/);
  await expect(dialog.getByLabel("Your password")).toHaveValue("");
  await page.keyboard.type(OLD);
  await page.keyboard.press("Enter");

  await expect(page.getByRole("heading", { level: 1, name: "Your account is deleted" })).toBeFocused();
  expect(state.signedIn).toBe(false);
  await expect(page.getByText(USER.email)).toHaveCount(0);
  const menu = page.getByRole("button", { name: "Open menu" });
  if (await menu.isVisible()) await menu.click();
  await expect(page.getByRole("link", { name: "Sign in" }).filter({ visible: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Sign out" })).toHaveCount(0);
});

test("a sign-in that has ended asks for a new one instead of failing", async ({ page }) => {
  await mockAccount(page);
  await openAccount(page);
  await page.route("**/account/export", (route) => route.fulfill({ status: 401, json: { detail: "Not authenticated" } }));
  await page.getByRole("button", { name: "Download my data" }).click();
  await expect(page.getByTestId("signed-out")).toBeVisible();
});

test("the page and its dialog have no axe violations and fit the screen", async ({ page }) => {
  await mockAccount(page);
  await openAccount(page);
  const violations = async () => (await new AxeBuilder({ page }).analyze()).violations;
  expect(await violations()).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
  await page.getByRole("button", { name: "Change password" }).click();
  expect(await violations()).toEqual([]);
  await page.getByRole("button", { name: "Delete my account" }).click();
  await page.getByRole("button", { name: "Delete for good" }).click();
  await expect(page.getByRole("alertdialog").getByLabel("Your password")).toHaveAttribute("aria-invalid", "true");
  // The dialog fades in; axe must not measure it half way.
  await page.getByRole("alertdialog").evaluate((box) => Promise.all(box.getAnimations({ subtree: true }).map((animation) => animation.finished)));
  expect(await violations()).toEqual([]);
});
