import { expect, test, type Page } from "@playwright/test";

// Clearly marked test values only (real Tripadvisor ratings/reviews/links are never stored).
const TEST_RATING = 4.2;
const TEST_REVIEW_COUNT = 123;
const TEST_TRIPADVISOR_URL = "https://www.tripadvisor.com/Attraction_Review-test-123.html";
const JOB_ID = "ta-e2e-job";

test.use({ serviceWorkers: "block" });

function stubPlanReport() {
  return {
    trace_id: "ta-e2e-trace",
    status: "ok",
    trip_spec: {
      home_country: "IN",
      origin_city: "DEL",
      destination_city: "SIN",
      start_date: "2027-01-10",
      end_date: "2027-01-12",
      travelers: 1,
      style: "balanced",
      interests: ["nature"],
      wallet: { card_ids: [], points_balances: {} },
    },
    costed_trip: {
      booking_date: "2026-12-31",
      trip_start_date: "2027-01-10",
      lines: [],
    },
    optimizer_result: {
      assignments: [],
      gross_minor: 0,
      discounts_minor: 0,
      rewards_value_minor: 0,
      forex_fees_minor: 0,
      effective_cost_minor: 0,
      cash_outlay_now_minor: 0,
      deferred_value_minor: 0,
      savings_pct_bp: 0,
      cap_pools_final: {},
      confidence: 0.8,
    },
    budget_totals: {
      gross_minor: 0,
      discounts_minor: 0,
      rewards_value_minor: 0,
      forex_fees_minor: 0,
      effective_cost_minor: 0,
      cash_outlay_now_minor: 0,
      deferred_value_minor: 0,
      savings_pct_bp: 0,
    },
    payment_strategy: [],
    confidence: 0.8,
    assumptions: [],
    itinerary: {
      hotel_area_id: "marina_bay",
      days: [
        {
          date: "2027-01-10",
          items: [
            {
              poi_id: "sg-gardens-by-the-bay",
              name: "Gardens by the Bay",
              category: "nature",
              start_hint: "morning",
            },
          ],
        },
      ],
      itinerary_quality: "llm",
    },
    summary: "Short Singapore trip.",
    itinerary_overview: "Marina Bay.",
    payment_overview: "",
    footer: "",
    transfer_advice: null,
  };
}

async function setupRoutes(
  page: Page,
  {
    signedIn,
    tripadvisorResponse,
  }: {
    signedIn: boolean;
    tripadvisorResponse?: Record<string, unknown>;
  }
) {
  await page.route("**/auth/me", (route) =>
    signedIn
      ? route.fulfill({
          json: { id: "ta-e2e-user", email: "traveler@example.com", status: "active" },
        })
      : route.fulfill({ status: 401, json: { detail: "Not authenticated" } })
  );
  await page.route("**/planning/options", (route) =>
    route.fulfill({
      json: {
        origins: [
          {
            code: "DEL",
            name: "Delhi",
            country_code: "IN",
            airports: [],
            available: true,
            prices_available: false,
          },
        ],
        destinations: [
          {
            code: "SIN",
            name: "Singapore",
            country_code: "SG",
            airports: [],
            available: true,
            prices_available: false,
          },
        ],
        cards: [],
        points_programs: [],
        min_nights: 1,
        max_nights: 14,
        max_travelers: 10,
        tripadvisor_available: true,
      },
    })
  );
  await page.route(`**/plan/${JOB_ID}`, (route) =>
    route.fulfill({
      json: {
        job_id: JOB_ID,
        status: "complete",
        stage: null,
        stage_index: null,
        stages_total: 6,
        report: stubPlanReport(),
      },
    })
  );
  if (tripadvisorResponse) {
    await page.route("**/places/tripadvisor", (route) =>
      route.fulfill({
        headers: { "Cache-Control": "no-store" },
        json: tripadvisorResponse,
      })
    );
  }
}

test("signed-in traveler sees found rating with links and writes no storage", async ({ page }) => {
  await setupRoutes(page, {
    signedIn: true,
    tripadvisorResponse: {
      status: "found",
      reason: null,
      read_at: "2027-01-10T09:15:00Z",
      result: {
        rating: TEST_RATING,
        review_count: TEST_REVIEW_COUNT,
        tripadvisor_url: TEST_TRIPADVISOR_URL,
      },
    },
  });

  await page.goto(`/plan?job=${JOB_ID}`);
  const button = page.getByRole("button", { name: "Tripadvisor rating" });
  await expect(button).toBeVisible();
  await button.click();

  const region = page.getByRole("region", { name: "From Tripadvisor for Gardens by the Bay" });
  await expect(region).toBeVisible();
  await expect(region).toContainText("From Tripadvisor");
  await expect(region).toContainText(`${TEST_RATING} / 5`);
  await expect(region.getByRole("link", { name: "Gardens by the Bay" })).toHaveAttribute(
    "href",
    TEST_TRIPADVISOR_URL
  );
  await expect(region.getByRole("link", { name: `${TEST_REVIEW_COUNT} reviews` })).toHaveAttribute(
    "href",
    TEST_TRIPADVISOR_URL
  );

  // Confirm no Tripadvisor content is written to browser storage
  const storageKeys = await page.evaluate(() => [
    ...Object.keys(localStorage),
    ...Object.keys(sessionStorage),
  ]);
  expect(storageKeys.join(" ")).not.toMatch(/tripadvisor/i);

  // Confirm no horizontal overflow (especially on 390 px phone viewport)
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1
  );
  expect(overflow).toBe(false);
});

test("shows plain message when place is not found", async ({ page }) => {
  await setupRoutes(page, {
    signedIn: true,
    tripadvisorResponse: {
      status: "not_found",
      reason: null,
      read_at: "2027-01-10T09:15:00Z",
      result: null,
    },
  });

  await page.goto(`/plan?job=${JOB_ID}`);
  await page.getByRole("button", { name: "Tripadvisor rating" }).click();
  await expect(page.getByText("We couldn't find this place on Tripadvisor.")).toBeVisible();
});

test("shows plain reason when Tripadvisor is unavailable", async ({ page }) => {
  await setupRoutes(page, {
    signedIn: true,
    tripadvisorResponse: {
      status: "unavailable",
      reason: "busy",
      read_at: "2027-01-10T09:15:00Z",
      result: null,
    },
  });

  await page.goto(`/plan?job=${JOB_ID}`);
  await page.getByRole("button", { name: "Tripadvisor rating" }).click();
  await expect(page.getByText("Tripadvisor is unavailable right now (busy).")).toBeVisible();
});

test("signed-out visitor never sees the Tripadvisor rating button", async ({ page }) => {
  await setupRoutes(page, { signedIn: false });
  await page.goto(`/plan?job=${JOB_ID}`);
  await expect(page.getByRole("heading", { name: "Itinerary" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Tripadvisor rating" })).toHaveCount(0);
});
