import { test, expect } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.route("https://styles.maptoolkit.org/hiking.json", (r) =>
    r.fulfill({ json: { version: 8, sources: {}, layers: [] } }),
  );
});

test("appends exactly 25, keeps map results and resets the list on a new search", async ({
  page,
}) => {
  await page.goto("/");
  await expect(
    page.getByRole("button", { name: "Update results", exact: true }),
  ).toBeVisible();
  const gps = page.getByRole("button", {
    name: "Use my location",
    exact: true,
  });
  await expect(gps.locator("svg")).toBeVisible();
  await expect(gps).toHaveText("");
  await expect(page.locator(".outings li").first()).toContainText("km away");
  await expect(
    page.getByRole("link", { name: "Next", exact: true }),
  ).toHaveCount(0);
  await expect(page.locator(".outings li")).toHaveCount(25);
  const batch = page.waitForRequest(
    (r) =>
      new URL(r.url()).pathname === "/api/v1/outings/" &&
      new URL(r.url()).searchParams.get("page") === "2",
  );
  await page.locator("[data-load-more]").scrollIntoViewIfNeeded();
  const request = await batch;
  expect(new URL(request.url()).searchParams.has("include")).toBe(false);
  await expect(page.locator(".outings li")).toHaveCount(50);
  const ids = await page
    .locator(".outings li a")
    .evaluateAll((links) =>
      links.map((a) => (a as HTMLAnchorElement).pathname),
    );
  expect(new Set(ids).size).toBe(50);
  await page
    .getByRole("button", { name: "Update results", exact: true })
    .click();
  await expect(page.locator(".outings li")).toHaveCount(25);
  await expect(page.locator("[data-search-status]")).toHaveText("");
});

test("failed next batch preserves results and offers retry", async ({
  page,
}) => {
  let fail = true;
  await page.route("**/api/v1/outings/?**", async (route) => {
    const query = new URL(route.request().url()).searchParams;
    if (query.get("page") === "2" && fail) {
      fail = false;
      await route.fulfill({ status: 503, json: { detail: "Unavailable" } });
      return;
    }
    await route.continue();
  });
  await page.goto("/");
  await page.locator("[data-load-more]").scrollIntoViewIfNeeded();
  await expect(
    page.getByText("Could not load more routes. Please retry."),
  ).toBeVisible();
  await expect(page.locator(".outings li")).toHaveCount(25);
  await page.getByRole("button", { name: "Retry", exact: true }).click();
  await expect(page.locator(".outings li")).toHaveCount(50);
});
