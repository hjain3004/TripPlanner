import { expect, test } from "@playwright/test";

test.use({ serviceWorkers: "block" });

const USER = { id: "u1", email: "student@example.com", status: "active" };

test("a new visitor can create an account and lands where they were going", async ({ page }) => {
  let signedIn = false;
  const calls: string[] = [];
  await page.route("**/auth/me", (route) => (signedIn ? route.fulfill({ json: USER }) : route.fulfill({ status: 401, json: { detail: "Not authenticated" } })));
  await page.route("**/auth/register", (route) => { calls.push("register"); return route.fulfill({ status: 201, json: USER }); });
  await page.route("**/auth/login", (route) => { calls.push("login"); signedIn = true; return route.fulfill({ json: USER }); });

  await page.goto("/sign-in?next=/wallet&mode=register");
  await page.getByLabel("Email").fill(USER.email);
  await page.getByLabel("Password", { exact: true }).fill("four unrelated words");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/wallet$/);
  expect(calls).toEqual(["register", "login"]);
});

test("a wrong password is explained and an outside redirect is ignored", async ({ page }) => {
  let signedIn = false;
  await page.route("**/auth/me", (route) => (signedIn ? route.fulfill({ json: USER }) : route.fulfill({ status: 401, json: {} })));
  await page.route("**/auth/login", (route) => (signedIn ? route.fulfill({ json: USER }) : route.fulfill({ status: 401, json: { detail: "Invalid credentials" } })));

  await page.goto("/sign-in?next=//evil.example/wallet");
  await page.getByLabel("Email").fill(USER.email);
  await page.getByLabel("Password", { exact: true }).fill("wrong password here");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("alert").filter({ hasText: "don’t match" })).toBeVisible();
  signedIn = true;
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/localhost:3000\/trips$/);
});
