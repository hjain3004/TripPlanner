import type { Page } from "@playwright/test";

/** Every spec that needs a plan goes through the real quick form, so there is one place to update. */
export async function fillTrip(page: Page) {
  await page.fill("#origin", "Delhi");
  await page.fill("#destination", "Singapore");
  // Far enough ahead that the form never calls it a past date.
  const year = new Date().getFullYear() + 1;
  await page.fill("#start-date", `${year}-08-01`);
  await page.fill("#end-date", `${year}-08-05`);
  await page.fill("#travelers", "2");
}

export const nextStep = (page: Page) => page.getByRole("button", { name: "Next", exact: true }).click();

export async function makePlan(page: Page) {
  await fillTrip(page);
  for (let step = 0; step < 3; step += 1) await nextStep(page);
  // Only asked of a signed-in visitor, which the mock visitor is.
  await page.getByRole("radio", { name: /^No, nothing/ }).check();
  await page.getByRole("button", { name: "Make my plan" }).click();
}
