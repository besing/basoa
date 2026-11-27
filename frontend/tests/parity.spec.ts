import { test, expect } from "@playwright/test";
test("SSR search, infinite scrolling, detail and GPX", async ({
  page,
  request,
}) => {
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Find trails" }),
  ).toBeVisible();
  await expect(page.locator(".outings li")).toHaveCount(25);
  await page.locator("[data-load-more]").scrollIntoViewIfNeeded();
  await expect(page.locator(".outings li")).toHaveCount(50);
  await page.locator(".outings li a").first().click();
  await expect(
    page.getByRole("heading", { name: "Getting there" }),
  ).toBeVisible();
  const path = await page
    .getByRole("link", { name: "Download GPX" })
    .getAttribute("href");
  const response = await request.get(path!);
  expect(response.status()).toBe(200);
  expect(await response.text()).toContain("<ele>");
});
test("SSR works without JavaScript", async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await page.goto("/");
  await expect(page.locator(".outings li")).toHaveCount(25);
  await page.locator(".outings li a").first().click();
  await expect(page.getByRole("link", { name: "Download GPX" })).toBeVisible();
  await context.close();
});

test("errors preserve status and an empty search is explicit", async ({
  page,
  request,
}) => {
  const invalid = await request.get("/?origin=custom&latitude=91&longitude=1");
  expect(invalid.status()).toBe(400);
  expect((await request.get("/outings/999999/")).status()).toBe(404);
  expect((await request.get("/missing.js")).status()).toBe(404);
  await page.goto("/?origin=Santa+Cru%C3%ADz"); // Unknown preset is validated by the backend.
  await expect(page.getByRole("alert")).toBeVisible();
  await page.goto("/?origin=custom&latitude=0&longitude=0&radius=5");
  await expect(
    page.getByText("No trails found within this radius."),
  ).toBeVisible();
});

test("weather failure leaves metadata and GPX usable", async ({ page }) => {
  await page.route("**/api/v1/outings/*/weather/", (route) => route.abort());
  await page.goto("/outings/3/");
  await expect(page.getByText("Forecast currently unavailable.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Download GPX" })).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Getting there" }),
  ).toBeVisible();
});

test("map survives cached page lifecycle and browser back", async ({
  page,
}) => {
  // Keep the regression independent of public basemap availability.
  await page.route("https://styles.maptoolkit.org/hiking.json", (route) =>
    route.fulfill({ json: { version: 8, sources: {}, layers: [] } }),
  );
  await page.goto("/");
  await expect(page.locator(".maplibregl-canvas")).toBeVisible();
  await expect(page.locator(".route-start").first()).toBeAttached();
  // Playwright does not consistently enable BFCache. Exercise its events explicitly.
  await page.evaluate(() => {
    window.dispatchEvent(
      new PageTransitionEvent("pagehide", { persisted: true }),
    );
    window.dispatchEvent(
      new PageTransitionEvent("pageshow", { persisted: true }),
    );
  });
  await expect(page.locator(".maplibregl-canvas")).toBeVisible();
  await expect(page.locator(".route-start").first()).toBeAttached();
  await page.locator(".outings li a").first().click();
  await expect(page.getByRole("link", { name: "Download GPX" })).toBeVisible();
  await page.goBack();
  await expect(page.locator(".maplibregl-canvas")).toBeVisible();
  await expect(page.locator(".route-start").first()).toBeAttached();
});

test("proxied admin HTML is complete", async ({ request }) => {
  const response = await request.get("/admin/login/");
  expect(response.status()).toBe(200);
  const html = await response.text();
  expect(html).toContain('name="csrfmiddlewaretoken"');
  expect(html.trim()).toMatch(/<\/html>$/);
});
