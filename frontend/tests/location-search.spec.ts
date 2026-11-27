import { test, expect } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.route("https://styles.maptoolkit.org/hiking.json", (route) =>
    route.fulfill({ json: { version: 8, sources: {}, layers: [] } }),
  );
  await page.route("https://tiles.openfreemap.org/styles/liberty", (route) =>
    route.fulfill({ json: { version: 8, sources: {}, layers: [] } }),
  );
});

test("dropdown selects a place, slider debounces after release, layers and empty map work", async ({
  page,
}) => {
  await page.route("**/api/v1/locations/?q=**", (route) =>
    route.fulfill({
      json: {
        results: [
          {
            id: "bilbao",
            name: "Bilbao",
            label: "Bilbao · Bizkaia",
            latitude: 43.263,
            longitude: -2.935,
          },
        ],
      },
    }),
  );
  await page.goto("/");
  await expect(page.locator(".outings li")).toHaveCount(25);
  await expect(page.locator("[data-search-status]")).toHaveText("");
  await expect(page.locator(".maplibregl-canvas")).toBeVisible();
  await expect(page.locator(".maplibregl-ctrl-scale")).toContainText("km");
  await page.getByRole("combobox").fill("bil");
  await expect(page.getByRole("option")).toBeVisible();
  await page.getByRole("combobox").press("ArrowDown");
  await page.getByRole("combobox").press("Enter");
  await expect(page.getByRole("combobox")).toHaveValue("Bilbao · Bizkaia");
  await expect(page).toHaveURL(/location=bilbao/);
  let requests = 0;
  page.on("request", (r) => {
    if (r.url().includes("/api/v1/outings/?")) requests++;
  });
  const before = requests;
  await page.locator("#radius").evaluate((el: HTMLInputElement) => {
    el.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true }));
    el.value = "70";
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await page.waitForTimeout(500);
  expect(requests).toBe(before);
  await expect(page.locator("#radius-value")).toHaveText("70 km");
  await page.evaluate(() =>
    window.dispatchEvent(new PointerEvent("pointerup")),
  );
  await expect(page).toHaveURL(/radius=70/);
  expect(requests - before).toBe(1);
  await page.getByRole("button", { name: "Normal", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Normal", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("checkbox", { name: "Only circular routes" }).check();
  await expect(page).toHaveURL(/circular_only=true/);
  await page.goto("/?origin=custom&latitude=0&longitude=0&radius=5");
  await expect(
    page.getByText("No trails found within this radius."),
  ).toBeVisible();
  await expect(page.locator(".maplibregl-canvas")).toBeVisible();
});

test("GPS retains exact browser coordinates and names the location", async ({
  page,
  context,
}) => {
  await context.grantPermissions(["geolocation"]);
  await context.setGeolocation({ latitude: 43.25, longitude: -2.94 });
  await page.route("**/api/v1/locations/reverse/", (route) =>
    route.fulfill({
      json: {
        id: "ignored",
        latitude: 43.25,
        longitude: -2.94,
        label: "Current location · near Bilbao · Bizkaia",
      },
    }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "Use my location" }).click();
  await expect(page.getByRole("combobox")).toHaveValue(
    "Current location · near Bilbao · Bizkaia",
  );
  await expect(page).toHaveURL(/origin=gps/);
  expect(new URL(page.url()).searchParams.get("latitude")).toBe("43.25");
  expect(new URL(page.url()).searchParams.get("longitude")).toBe("-2.94");
});

test("moving the map offers a viewport search and preserves it on reload", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByRole("combobox")).toHaveValue("Bilbao · Bizkaia");
  await expect(page.getByText("Straight-line radius:")).toHaveCount(0);
  await expect(
    page.getByText("5–200 km · Shows routes with any part within this radius."),
  ).toHaveCount(0);
  const button = page.getByRole("button", {
    name: "Use this area",
    exact: true,
  });
  await expect(button).toBeHidden();
  const canvas = page.locator(".maplibregl-canvas");
  await expect(canvas).toBeVisible();
  await canvas.scrollIntoViewIfNeeded();
  const box = (await canvas.boundingBox())!;
  await page.mouse.move(box.x + box.width * 0.4, box.y + box.height * 0.65);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.65, box.y + box.height * 0.65, {
    steps: 12,
  });
  await page.mouse.up();
  await expect(button).toBeVisible();
  const requestPromise = page.waitForRequest(
    (r) => r.url().includes("/api/v1/outings/?") && r.url().includes("lat="),
  );
  await button.click();
  const request = await requestPromise;
  const query = new URL(request.url()).searchParams;
  expect(query.get("location")).toBeNull();
  expect(Number(query.get("radius_km"))).toBeGreaterThanOrEqual(5);
  expect(Number(query.get("radius_km"))).toBeLessThanOrEqual(200);
  expect(Number(query.get("lon"))).not.toBe(-2.935);
  await expect(page).toHaveURL(/origin=map/);
  await expect(button).toBeHidden();
  await expect(page.locator("#radius-value")).toHaveText(
    `${query.get("radius_km")} km`,
  );
  await expect(page.getByRole("combobox")).toHaveValue("Map area");
  await page.reload();
  await expect(page.getByRole("combobox")).toHaveValue("Map area");
  await expect(page.locator("[data-search-status]")).toHaveText("");
});
