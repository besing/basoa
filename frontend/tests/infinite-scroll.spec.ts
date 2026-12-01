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
    .locator(".outings li > a")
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

test("sort changes reset pagination and persist across later pages and reload", async ({
  page,
}) => {
  await page.goto("/");
  const sort = page.getByLabel("Sort by", { exact: true });
  await expect(sort).toHaveValue("proximity");
  await page.locator("[data-load-more]").scrollIntoViewIfNeeded();
  await expect(page.locator(".outings li")).toHaveCount(50);
  await sort.selectOption("distance");
  await expect(page).toHaveURL(/sort=distance/);
  await expect(page.locator(".outings li")).toHaveCount(25);
  await expect(page.locator("[data-search-submit]")).toHaveAttribute(
    "aria-busy",
    "false",
  );
  await page
    .getByRole("button", { name: "Sort descending", exact: true })
    .click();
  await expect(page).toHaveURL(/order=desc/);
  const next = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return (
      url.pathname === "/api/v1/outings/" &&
      url.searchParams.get("page") === "2"
    );
  });
  await page.locator("[data-load-more]").scrollIntoViewIfNeeded();
  const query = new URL((await next).url()).searchParams;
  expect(query.get("sort")).toBe("distance");
  expect(query.get("order")).toBe("desc");
  await expect(page.locator(".outings li")).toHaveCount(50);
  await sort.selectOption("ascent");
  await expect(page).toHaveURL(/sort=ascent/);
  await expect(page.locator(".outings li")).toHaveCount(25);
  const first = await page
    .locator(".outings li > a")
    .first()
    .getAttribute("href");
  await page.reload();
  await expect(sort).toHaveValue("ascent");
  await expect(
    page.getByRole("button", { name: "Sort ascending", exact: true }),
  ).toBeVisible();
  await expect(page.locator(".outings li > a").first()).toHaveAttribute(
    "href",
    first!,
  );
});

test("URLs omit defaults while preserving non-default sorting on reload", async ({
  page,
}) => {
  await page.goto(
    "/?location=bilbao&radius=50&page=1&circular_only=false&public_transport_only=false&sort=proximity&order=asc",
  );
  await expect(page).toHaveURL("/");
  const sort = page.getByLabel("Sort by", { exact: true });
  await sort.selectOption("ascent");
  await expect(page).toHaveURL("/?sort=ascent");
  await page
    .getByRole("button", { name: "Sort descending", exact: true })
    .click();
  await expect(page).toHaveURL("/?sort=ascent&order=desc");
  await page.reload();
  await expect(sort).toHaveValue("ascent");
  await expect(
    page.getByRole("button", { name: "Sort ascending", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Sort ascending", exact: true })
    .click();
  await expect(page).toHaveURL("/?sort=ascent");
  await sort.selectOption("proximity");
  await expect(page).toHaveURL("/");
  const circular = page.getByRole("checkbox", { name: "Only circular routes" });
  await circular.check();
  await page.getByRole("button", { name: "Update results" }).click();
  await expect(page).toHaveURL("/?circular_only=true");
  await circular.uncheck();
  await page.getByRole("button", { name: "Update results" }).click();
  await expect(page).toHaveURL("/");
});

test("name sorting persists with name search through pagination", async ({
  page,
}) => {
  await page.goto("/?trail_query=GR&sort=name");
  await expect(page.getByLabel("Sort by", { exact: true })).toHaveValue("name");
  await expect(page.locator(".outings li")).toHaveCount(25);
  const next = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return (
      url.pathname === "/api/v1/outings/" &&
      url.searchParams.get("page") === "2"
    );
  });
  await page.locator("[data-load-more]").scrollIntoViewIfNeeded();
  const params = new URL((await next).url()).searchParams;
  expect(params.get("trail_query")).toBe("GR");
  expect(params.get("sort")).toBe("name");
  await expect(page.locator(".outings li")).toHaveCount(50);
  await page
    .getByRole("button", { name: "Sort descending", exact: true })
    .click();
  await expect(page).toHaveURL(/trail_query=GR/);
  await expect(page).toHaveURL(/order=desc/, { timeout: 15000 });
  await expect(page.locator(".outings li")).toHaveCount(25);
});
