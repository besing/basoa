import { test, expect } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.route("https://styles.maptoolkit.org/hiking.json", (route) =>
    route.fulfill({ json: { version: 8, sources: {}, layers: [] } }),
  );
  await page.route("https://tiles.openfreemap.org/styles/liberty", (route) =>
    route.fulfill({ json: { version: 8, sources: {}, layers: [] } }),
  );
});

test("filters wait for Update results and persist in the URL", async ({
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
  await page.goto("/?location=bilbao");
  await expect(page.locator(".outings li")).toHaveCount(25);
  await expect(page.locator("[data-search-status]")).toHaveText("");
  await expect(page.locator(".maplibregl-canvas")).toBeVisible();
  await expect(page.locator(".maplibregl-ctrl-scale")).toContainText("km");
  await page
    .getByRole("combobox", { name: "Location", exact: true })
    .fill("bil");
  await expect(
    page.locator("#location-options").getByRole("option"),
  ).toBeVisible();
  await page
    .getByRole("combobox", { name: "Location", exact: true })
    .press("ArrowDown");
  await page
    .getByRole("combobox", { name: "Location", exact: true })
    .press("Enter");
  await expect(
    page.getByRole("combobox", { name: "Location", exact: true }),
  ).toHaveValue("Bilbao · Bizkaia");
  await expect(page).toHaveURL("/?location=bilbao");
  const requests: string[] = [];
  await page.route("**/api/v1/outings/?**", (route) => {
    const url = new URL(route.request().url());
    if (url.searchParams.get("page") === "1") requests.push(url.search);
    return route.continue();
  });
  await page.locator("#radius").focus();
  const update = page.getByRole("button", {
    name: "Update results",
    exact: true,
  });
  await expect(update).not.toHaveAttribute("data-pending");
  await page.locator("#radius").press("ArrowRight");
  await expect(update).toHaveAttribute("data-pending", "");
  await page.locator("#radius").press("ArrowLeft");
  await expect(update).not.toHaveAttribute("data-pending");
  await page.locator("#radius").press("ArrowRight");
  await expect(page.locator("#radius-value")).toHaveText("31 km");
  await page.getByRole("slider", { name: "Maximum trail distance" }).fill("15");
  await page.getByRole("slider", { name: "Maximum total ascent" }).fill("600");
  await page.getByRole("slider", { name: "Minimum trail distance" }).fill("4");
  await page.getByRole("slider", { name: "Minimum total ascent" }).fill("100");
  await page.getByRole("checkbox", { name: "Only circular routes" }).check();
  await page.waitForTimeout(500);
  expect(requests).toEqual([]);
  await expect(page).toHaveURL("/?location=bilbao");
  await page
    .getByRole("button", { name: "Update results", exact: true })
    .click();
  await expect(page).toHaveURL(/max_ascent_m=600/);
  await expect(update).not.toHaveAttribute("data-pending");
  expect(requests).toHaveLength(1);
  expect(Object.fromEntries(new URLSearchParams(requests[0]))).toMatchObject({
    radius_km: "31",
    circular_only: "true",
    min_distance_km: "4",
    min_ascent_m: "100",
    max_distance_km: "15",
    max_ascent_m: "600",
  });
  await page.reload();
  const ascent = page.getByRole("slider", { name: "Maximum total ascent" });
  await expect(ascent).toHaveValue("600");
  await ascent.press("End");
  await expect(ascent).toHaveAttribute(
    "aria-valuetext",
    "Unlimited, over 2000 m",
  );
  await page
    .getByRole("slider", { name: "Maximum trail distance" })
    .press("End");
  await page
    .getByRole("button", { name: "Update results", exact: true })
    .click();
  await expect(page).not.toHaveURL(/max_(distance|ascent)/);
  await page.getByRole("button", { name: "Normal", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Normal", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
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
  await expect(
    page.getByRole("combobox", { name: "Location", exact: true }),
  ).toHaveValue("Current location · near Bilbao · Bizkaia");
  await expect(page).toHaveURL("/");
  await page
    .getByRole("button", { name: "Update results", exact: true })
    .click();
  await expect(page).toHaveURL(/origin=gps/);
  expect(new URL(page.url()).searchParams.get("latitude")).toBe("43.25");
  expect(new URL(page.url()).searchParams.get("longitude")).toBe("-2.94");
});

test("moving the map offers a viewport search and preserves it on reload", async ({
  page,
}) => {
  await page.goto("/?location=bilbao");
  await expect(
    page.getByRole("combobox", { name: "Location", exact: true }),
  ).toHaveValue("Bilbao · Bizkaia");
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
  await page.getByRole("slider", { name: "Maximum trail distance" }).fill("20");
  const requestPromise = page.waitForRequest(
    (r) => r.url().includes("/api/v1/outings/?") && r.url().includes("lat="),
  );
  await page
    .getByRole("button", { name: "Update results", exact: true })
    .click();
  const request = await requestPromise;
  const query = new URL(request.url()).searchParams;
  expect(query.get("location")).toBeNull();
  expect(query.get("max_distance_km")).toBe("20");
  expect(Number(query.get("radius_km"))).toBeGreaterThanOrEqual(5);
  expect(Number(query.get("radius_km"))).toBeLessThanOrEqual(200);
  expect(Number(query.get("lon"))).not.toBe(-2.935);
  await expect(page).toHaveURL(/origin=map/);
  await expect(button).toBeHidden();
  await expect(page.locator("#radius-value")).toHaveText(
    `${query.get("radius_km")} km`,
  );
  await expect(
    page.getByRole("combobox", { name: "Location", exact: true }),
  ).toHaveValue("Map area");
  await page.reload();
  await expect(
    page.getByRole("combobox", { name: "Location", exact: true }),
  ).toHaveValue("Map area");
  await expect(page.locator("[data-search-status]")).toHaveText("");
});

test("location focus clears the selection without losing the current search", async ({
  page,
}) => {
  await page.goto("/?location=bilbao");
  const input = page.getByRole("combobox", { name: "Location", exact: true });
  await expect(input).toHaveValue("Bilbao · Bizkaia");
  const province = page.locator(".location-province");
  await expect(province).toHaveText(" · Bizkaia");
  await expect(province).toHaveCSS("opacity", "0.6");
  await expect(province).toBeVisible();
  await input.click();
  await expect(province).toBeHidden();
  await expect(input).toHaveValue("");
  await page.getByText("Find trails", { exact: true }).click();
  await expect(input).toHaveValue("Bilbao · Bizkaia");
  await input.focus();
  await expect(input).toHaveValue("");
  await input.fill("bil");
  await input.click();
  await expect(input).toHaveValue("bil");
});

test("updating results shows a CTA spinner without shifting the form", async ({
  page,
}) => {
  await page.goto("/");
  const button = page.locator("[data-search-submit]");
  const form = page.locator("[data-search]");
  const formBounds = () =>
    form.evaluate((element) => {
      const { x, y, width, height } = element.getBoundingClientRect();
      return { x: x + window.scrollX, y: y + window.scrollY, width, height };
    });
  const before = await formBounds();
  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/v1/outings/?**", async (route) => {
    await gate;
    await route.continue();
  });
  await button.click();
  await expect(button).toHaveAttribute("aria-busy", "true");
  await expect(button.locator(".search-spinner")).toBeVisible();
  await expect(page.locator("[data-search-status]")).toHaveClass(/sr-only/);
  expect(await formBounds()).toEqual(before);
  release();
  await expect(button).toHaveAttribute("aria-busy", "false");
  await expect(button.locator(".search-spinner")).toBeHidden();
  await page.getByRole("combobox", { name: "Location", exact: true }).click();
  await expect(page.locator("[data-location-status]")).toBeEmpty();
  expect(await formBounds()).toEqual(before);
});

test("trail rows link across their full area and render separate elevation metrics", async ({
  page,
}) => {
  await page.goto("/");
  const row = page.locator(".outings li").first();
  await expect(row.locator(".trail-metrics > span")).toHaveCount(3);
  await expect(row.locator(".trail-metrics")).toContainText("Descent:");
  await page.route("**/api/v1/outings/?**", async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    data.results[0].ascent_m = 123;
    data.results[0].descent_m = 456;
    data.results[0].public_transport = {
      stop_count: 1,
      modes: ["bus", "train"],
      websites: [{ url: "https://example.com", operator: "Example" }],
    };
    data.results[1].public_transport = { stop_count: 0 };
    data.results[0].route_shape = "linear";
    data.results[1].route_shape = "circular";
    data.results[2].route_shape = "unknown";
    data.results[2].public_transport = {
      stop_count: 1,
      modes: ["public transport"],
    };
    await route.fulfill({ response, json: data });
  });
  await page
    .getByRole("button", { name: "Update results", exact: true })
    .click();
  await expect(row.locator(".trail-metrics")).toContainText("Ascent: 123 m");
  await expect(row.locator(".trail-metrics")).toContainText("Descent: 456 m");
  await expect(row.locator(".transport-badge")).toHaveText(["Bus", "Train"]);
  await expect(row.locator(".transport-badge svg")).toHaveCount(2);
  await expect(row.locator(".transport-websites")).toHaveCount(0);
  await expect(
    page.locator(".outings li").nth(1).locator(".transport-badge"),
  ).toHaveCount(0);
  await expect(row.locator(".tags > span").first()).toHaveText("Linear");
  await expect(
    page.locator(".outings li").nth(1).locator(".route-shape-badge"),
  ).toHaveText("Circular");
  const unknown = page.locator(".outings li").nth(2);
  await expect(unknown.locator(".route-shape-badge")).toHaveCount(0);
  await expect(
    unknown.locator(".transport-badge svg circle[r='10']"),
  ).toBeVisible();
  const href = await row.locator(":scope > a").getAttribute("href");
  await row.hover({ position: { x: 5, y: 10 } });
  await expect(row.locator(":scope > a")).toHaveCSS(
    "text-decoration-line",
    "underline",
  );
  await row.click({ position: { x: 5, y: 10 } });
  await expect(page).toHaveURL(new RegExp(href! + "$"));
});

test("trail name search is nationwide, persists on reload, and Update results ignores it", async ({
  page,
}) => {
  await page.goto("/?origin=custom&latitude=0&longitude=0&radius=5");
  await expect(page.locator(".outings li")).toHaveCount(0);
  const name = page.getByLabel("Or: name of trail", { exact: false });
  const searchButton = page.locator("[data-trail-name-submit]");
  const buttonBox = (await searchButton.boundingBox())!;
  const labelBox = (await searchButton.locator("span").last().boundingBox())!;
  expect(
    Math.abs(
      labelBox.x + labelBox.width / 2 - (buttonBox.x + buttonBox.width / 2),
    ),
  ).toBeLessThan(1);
  expect(
    Math.abs(
      labelBox.y + labelBox.height / 2 - (buttonBox.y + buttonBox.height / 2),
    ),
  ).toBeLessThan(1);
  await name.fill("pr-gi-47");
  await page.locator("[data-trail-name-submit]").click();
  await expect(page.locator(".outings li")).toHaveCount(1);
  await expect(page.locator(".outings li")).toContainText("Barrio de Olatz");
  await expect(page).toHaveURL(/trail_query=pr-gi-47/);
  await page.reload();
  await expect(name).toHaveValue("pr-gi-47");
  await expect(page.locator(".outings li")).toHaveCount(1);
  await name.fill("x");
  await page
    .getByRole("button", { name: "Update results", exact: true })
    .click();
  await expect(page).not.toHaveURL(/trail_query/);
  await expect(page.locator(".outings li")).toHaveCount(0);
  await name.fill("Olatz");
  await name.press("Enter");
  await expect(page.locator(".outings li")).not.toHaveCount(0);
});

test("trail-name matches appear together on the map in Whole Country mode", async ({
  page,
}) => {
  await page.goto("/?max_distance_km=0");
  const name = page.locator("[data-trail-name]");
  await name.fill("Olatz");
  const mapResponse = page.waitForResponse((response) => {
    const params = new URL(response.url()).searchParams;
    return (
      params.get("trail_query") === "Olatz" && params.get("include") === "map"
    );
  });
  await name.press("Enter");
  const { map_results: matches, count } = await (await mapResponse).json();
  expect(count).toBeGreaterThan(0);
  expect(matches).toHaveLength(count);
  await expect(page.locator(".outings")).toContainText("Barrio de Olatz");
  await expect(page.locator(".map-canvas .route-start")).toHaveCount(count);
  const map = (await page.locator(".map-canvas").boundingBox())!;
  for (const marker of await page.locator(".map-canvas .route-start").all()) {
    const point = (await marker.boundingBox())!;
    expect(point.x).toBeGreaterThan(map.x);
    expect(point.x + point.width).toBeLessThan(map.x + map.width);
    expect(point.y).toBeGreaterThan(map.y);
    expect(point.y + point.height).toBeLessThan(map.y + map.height);
  }
});

test("clearing a trail name restores the applied search", async ({ page }) => {
  for (const useClearIcon of [false, true]) {
    const filters = useClearIcon
      ? ""
      : "origin=custom&latitude=0&longitude=0&radius=5&";
    await page.goto("/?" + filters + "trail_query=pr-gi-47");
    const name = page.locator("[data-trail-name]");
    await expect(name).toHaveValue("pr-gi-47");
    const request = page.waitForRequest((request) => {
      const url = new URL(request.url());
      return (
        url.pathname === "/api/v1/outings/" &&
        !url.searchParams.has("trail_query")
      );
    });
    if (useClearIcon) {
      await name.focus();
      const bounds = (await name.boundingBox())!;
      await name.click({
        position: { x: bounds.width - 18, y: bounds.height / 2 },
      });
    } else {
      await name.fill("");
      await page.locator("[data-trail-name-submit]").click();
    }
    await expect(name).toHaveValue("");
    await expect(page).not.toHaveURL(/trail_query/);
    const params = new URL((await request).url()).searchParams;
    expect(params.get("nationwide")).toBe(String(useClearIcon));
    if (!useClearIcon) expect(params.get("radius_km")).toBe("5");
  }
});

test("saved GPS radius survives a delayed basemap camera on reload", async ({
  page,
}) => {
  await page.route(
    "https://styles.maptoolkit.org/hiking.json",
    async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 400));
      await route.fulfill({
        json: {
          version: 8,
          center: [-3.7, 40.4],
          zoom: 5,
          sources: {},
          layers: [],
        },
      });
    },
  );
  await page.goto(
    "/?origin=gps&latitude=43.235362285365966&longitude=-2.9584940558529524&radius=6",
  );
  await expect(page.locator(".route-start").first()).toBeAttached();
  await expect(page.locator(".layer-preview")).toHaveCount(3);
  const scale = page.locator(".maplibregl-ctrl-scale");
  await expect
    .poll(async () => parseFloat((await scale.textContent()) || ""))
    .toBeLessThanOrEqual(3);
  await page.waitForTimeout(600);
  expect(parseFloat((await scale.textContent()) || "")).toBeLessThanOrEqual(3);
  await page.reload();
  await expect(page.locator(".layer-preview")).toHaveCount(3);
  await page.waitForTimeout(600);
  expect(parseFloat((await scale.textContent()) || "")).toBeLessThanOrEqual(3);
});

test("whole-country search switches to Madrid at 200 km and back again", async ({
  page,
}) => {
  await page.goto("/");
  const location = page.getByRole("combobox", { name: "Location" });
  const sort = page.getByLabel("Sort by");
  const radius = page.getByRole("slider", { name: "Radius", exact: true });
  await expect(location).toHaveValue("Spain");
  await expect(sort).toHaveValue("name");
  await expect(radius).toHaveAttribute("aria-valuetext", "Whole Country");
  await expect(page.locator(".outings .trail-meta")).toHaveCount(0);
  await radius.press("ArrowLeft");
  await expect(location).toHaveValue("Madrid");
  await expect(radius).toHaveAttribute("aria-valuetext", "200 km");
  await expect(sort).toHaveValue("proximity");
  await expect(page).toHaveURL("/");
  await page.getByRole("button", { name: "Update results" }).click();
  await expect(page).toHaveURL(/origin=madrid/, { timeout: 15000 });
  await page.reload();
  await expect(location).toHaveValue("Madrid");
  await radius.press("Home");
  await expect(radius).toHaveAttribute("aria-valuetext", "0 km");
  await radius.press("End");
  await expect(location).toHaveValue("Spain");
  await expect(sort).toHaveValue("name");
  await page.getByRole("button", { name: "Update results" }).click();
  await expect(page).toHaveURL("/");
});
