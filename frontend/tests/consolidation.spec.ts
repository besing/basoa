import { test, expect } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.route("https://styles.maptoolkit.org/hiking.json", (route) =>
    route.fulfill({ json: { version: 8, sources: {}, layers: [] } }),
  );
});

test("compact map records preserve popups and sorting reuses geometry", async ({
  page,
}) => {
  test.setTimeout(60000);
  await page.goto("/");
  await expect(page.locator(".route-start").first()).toBeVisible({
    timeout: 20000,
  });
  const warming = page.waitForResponse(
    (response) => {
      const url = new URL(response.url());
      return (
        url.pathname === "/api/v1/outings/" &&
        url.searchParams.get("include") === "map"
      );
    },
    { timeout: 15000 },
  );
  await page
    .getByRole("button", { name: "Update results", exact: true })
    .click();
  await warming;
  await expect(page.locator("[data-search-submit]")).toHaveAttribute(
    "aria-busy",
    "false",
    { timeout: 20000 },
  );
  const request = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return (
      url.pathname === "/api/v1/outings/" &&
      url.searchParams.get("sort") === "distance"
    );
  });
  await page.getByLabel("Sort by", { exact: true }).selectOption("distance");
  expect(new URL((await request).url()).searchParams.has("include")).toBe(
    false,
  );
  await expect(page.locator("[data-search-submit]")).toHaveAttribute(
    "aria-busy",
    "false",
    { timeout: 20000 },
  );
  await expect(page.locator(".route-start").first()).toBeVisible();
});

test("transport lookup preserves operator metadata", async ({ page }) => {
  test.setTimeout(60000);
  await page.goto("/");
  await expect(page.locator(".route-start").first()).toBeVisible({
    timeout: 20000,
  });
  const responsePromise = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/v1/transport-stops/",
  );
  await page
    .getByRole("button", { name: "Public transport", exact: true })
    .click();
  const response = await responsePromise;
  expect(response.status()).toBe(200);
  const data = await response.json();
  expect(data.features.length).toBeGreaterThan(0);
  for (const feature of data.features) {
    expect(feature.properties.members).toBeUndefined();
    for (const id of feature.properties.website_ids)
      expect(data.websites[id].url).toMatch(/^https?:\/\//);
  }
  await expect(page.locator(".transport-map-marker").first()).toBeVisible({
    timeout: 20000,
  });
});
