import { test, expect } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.route("https://styles.maptoolkit.org/hiking.json", (r) =>
    r.fulfill({ json: { version: 8, sources: {}, layers: [] } }),
  );
  await page.route("https://tiles.openfreemap.org/styles/liberty", (r) =>
    r.fulfill({ json: { version: 8, sources: {}, layers: [] } }),
  );
  await page.route("**/api/v1/outings/*/weather/", (r) => r.abort());
});

test("trailhead opens a colored route popup; Details is the navigation action", async ({
  page,
}) => {
  await page.goto("/");
  const marker = page.locator(".route-start").first();
  await expect(marker).toBeVisible();
  const original = page.url();
  const category = await marker.getAttribute("data-category");
  const expected: Record<string, string> = {
    GR: "rgb(207, 62, 66)",
    PR: "rgb(226, 181, 38)",
    SL: "rgb(38, 134, 80)",
  };
  expect(
    await marker.evaluate((el) => getComputedStyle(el).backgroundColor),
  ).toBe(expected[category!]);
  await marker.focus();
  await marker.press("Enter");
  const popup = page.getByRole("dialog");
  await expect(popup).toBeVisible();
  expect(page.url()).toBe(original);
  await expect(popup.locator("h3")).not.toBeEmpty();
  await expect(popup).toContainText("km");
  await expect(popup).toContainText("ascent");
  await expect(popup.getByRole("img")).toBeVisible();
  const details = popup.getByRole("link", { name: "Details", exact: true });
  const mapBox = (await page.locator(".maplibregl-canvas").boundingBox())!;
  const buttonBox = (await details.boundingBox())!;
  expect(buttonBox.y).toBeGreaterThanOrEqual(mapBox.y);
  expect(buttonBox.y + buttonBox.height).toBeLessThanOrEqual(
    mapBox.y + mapBox.height,
  );
  const href = await details.getAttribute("href");
  await details.click();
  await expect(page).toHaveURL(new RegExp(href! + "$"));
  await expect(
    page.getByRole("heading", { name: "Elevation profile" }),
  ).toBeVisible();
});

test("popup container has no inner focus border after keyboard or pointer opening", async ({
  page,
}) => {
  await page.goto("/");
  const marker = page.locator(".route-start").first();
  await expect(marker).toBeVisible();
  await marker.focus();
  await marker.press("Enter");
  const popup = page.getByRole("dialog");
  await expect(popup).toBeFocused();
  await expect(popup).toHaveCSS("outline-style", "none");
  await page.keyboard.press("Tab");
  const details = popup.getByRole("link", { name: "Details", exact: true });
  await expect(details).toBeFocused();
  await expect(details).toHaveCSS("outline-style", "solid");
  await details.press("Escape");
  await expect(marker).toBeFocused();
  await marker.dispatchEvent("click");
  await expect(popup).toBeFocused();
  await expect(popup).toHaveCSS("outline-style", "none");
});

test("elevation chart hover and keyboard highlight the corresponding track point", async ({
  page,
}) => {
  await page.goto("/outings/1/");
  const chart = page.locator("[data-elevation-chart] svg");
  await expect(chart).toBeVisible();
  await expect(page.locator(".maplibregl-canvas")).toBeVisible();
  await chart.scrollIntoViewIfNeeded();
  const box = (await chart.boundingBox())!;
  await page.mouse.move(box.x + box.width * 0.5, box.y + box.height * 0.5);
  await expect(page.locator("[data-elevation-readout]")).toContainText("km");
  await expect(page.locator(".profile-map-marker")).toBeVisible();
  await page.mouse.move(box.x + box.width * 0.75, box.y + box.height * 0.5);
  await expect(page.locator("[data-elevation-readout]")).toContainText(
    "m elevation",
  );
  await page.mouse.move(0, 0);
  await expect(page.locator(".profile-map-marker")).toBeHidden();
  await page.getByRole("slider", { name: "Explore elevation profile" }).focus();
  await page
    .getByRole("slider", { name: "Explore elevation profile" })
    .press("ArrowRight");
  await expect(page.locator(".profile-map-marker")).toBeVisible();
});

test("missing elevation data leaves route details and map available", async ({
  page,
}) => {
  await page.route("**/api/v1/outings/*/elevation/", (r) =>
    r.fulfill({ json: { status: "unavailable", segments: [], distance_m: 0 } }),
  );
  await page.goto("/outings/1/");
  await expect(
    page.getByText("Elevation profile unavailable for this route."),
  ).toBeVisible();
  await expect(page.locator(".maplibregl-canvas")).toBeVisible();
  await expect(page.getByRole("link", { name: "Download GPX" })).toBeVisible();
});

test("map includes all search matches across list pages and selected marker clears on close", async ({
  page,
}) => {
  const responsePromise = page.waitForResponse(
    (r) =>
      r.url().includes("/api/v1/outings/?") && r.url().includes("include=map"),
  );
  await page.goto("/");
  const data = await (await responsePromise).json();
  expect(data.count).toBeGreaterThan(25);
  await expect(page.locator(".outings li")).toHaveCount(25);
  await expect(page.locator(".route-start")).toHaveCount(data.count);
  const marker = page.locator(".route-start").first();
  await marker.focus();
  await marker.press("Enter");
  await expect(marker).toHaveClass(/is-selected/);
  await page.getByRole("dialog").press("Escape");
  await expect(marker).not.toHaveClass(/is-selected/);
  await page.locator("[data-load-more]").scrollIntoViewIfNeeded();
  await expect(page.locator(".outings li")).toHaveCount(50);
  await expect(page.locator(".route-start")).toHaveCount(data.count);
});

test("unclassified routes use purple in marker and legend", async ({
  page,
}) => {
  await page.route("**/api/v1/outings/?**", async (route) => {
    if (!route.request().url().includes("include=map")) {
      await route.continue();
      return;
    }
    const response = await route.fetch();
    const data = await response.json();
    data.map_results[0].category = "FUTURE";
    await route.fulfill({ response, json: data });
  });
  await page.goto("/");
  const marker = page.locator('.route-start[data-category="FUTURE"]');
  await expect(marker).toHaveCSS("background-color", "rgb(136, 84, 189)");
  await expect(page.locator(".route-map-legend")).toContainText("Other");
});
