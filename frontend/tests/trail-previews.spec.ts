import { test, expect } from "@playwright/test";

test("list previews reuse map geometry across pagination and search", async ({
  page,
}) => {
  const trackRequests: string[] = [];
  page.on("request", (request) => {
    if (/\/outings\/\d+\/(track|elevation)\//.test(request.url()))
      trackRequests.push(request.url());
  });
  await page.route("https://styles.maptoolkit.org/hiking.json", (route) =>
    route.fulfill({ json: { version: 8, sources: {}, layers: [] } }),
  );
  await page.goto("/");
  const first = page.locator(".outings li").first();
  await expect(first.locator('[data-preview-ready="true"] svg')).toBeAttached({
    timeout: 15000,
  });
  await expect(first.locator(".trail-metrics")).toContainText(
    "Walking distance:",
  );
  await expect(first.locator(".trail-metrics")).toContainText("Ascent:");
  await page.locator("[data-load-more]").scrollIntoViewIfNeeded();
  await expect(page.locator(".outings li")).toHaveCount(50);
  await expect(
    page
      .locator(".outings li")
      .nth(49)
      .locator('[data-preview-ready="true"] svg'),
  ).toBeAttached();
  await page
    .getByRole("button", { name: "Update results", exact: true })
    .click();
  await expect(page.locator(".outings li")).toHaveCount(25);
  await expect(first.locator('[data-preview-ready="true"] svg')).toBeAttached();
  expect(trackRequests).toEqual([]);
  await first.scrollIntoViewIfNeeded();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: `../.local/fieldnotes/list-${test.info().project.name}.png`,
  });
});
