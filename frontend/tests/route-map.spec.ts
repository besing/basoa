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

test("unapplied map movement survives reload and browser Back", async ({
  page,
}) => {
  await page.route(/\/api\/v1\/outings\/\?.*include=map/, (route) =>
    route.fulfill({
      json: { map_results: [], parameters: { nationwide: true } },
    }),
  );
  await page.goto("/");
  const canvas = page.locator(".maplibregl-canvas");
  await canvas.press("+");
  await expect(page).toHaveURL(/[?&]map=/);
  const zoomedView = new URL(page.url()).searchParams.get("map");
  await canvas.press("ArrowRight");
  await expect
    .poll(() => new URL(page.url()).searchParams.get("map"))
    .not.toBe(zoomedView);
  const saved = page.url();
  expect([...new URL(saved).searchParams.keys()]).toEqual(["map"]);
  const scale = page.locator(".maplibregl-ctrl-scale");
  const zoomedScale = await scale.textContent();
  await page.reload();
  await expect(scale).toHaveText(zoomedScale!);
  await expect(
    page.getByRole("button", { name: "Use this area" }),
  ).toBeVisible();

  await page.locator(".outings li > a").first().click();
  await expect(page).toHaveURL(/\/outings\/\d+/);
  await page.goBack();
  await expect(page).toHaveURL(saved);
  await expect(scale).toHaveText(zoomedScale!);
});

test("trailhead opens a colored route popup; Details is the navigation action", async ({
  page,
}) => {
  await page.goto("/?location=bilbao&radius=12");
  const marker = page
    .locator(
      '.route-start:is([data-category="GR"], [data-category="PR"], [data-category="SL"])',
    )
    .first();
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
  await page.goto("/?location=bilbao&radius=12");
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

test("elevation chart hover previews points and click and keyboard pin them", async ({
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
  const control = page.getByRole("slider", {
    name: "Explore elevation profile",
  });
  await expect(control.locator("svg")).toBeVisible();
  await page.mouse.click(box.x + box.width * 0.5, box.y + box.height * 0.5);
  const readout = page.locator("[data-elevation-readout]");
  const pinned = await readout.textContent();
  await expect(chart.locator(".profile-dot")).toBeVisible();
  await page.mouse.move(box.x + box.width * 0.75, box.y + box.height * 0.5);
  await expect(readout).not.toHaveText(pinned!);
  await page.mouse.move(0, 0);
  await expect(readout).toHaveText(pinned!);
  await expect(page.locator(".profile-map-marker")).toBeVisible();
  await control.press("Escape");
  await expect(page.locator(".profile-map-marker")).toBeHidden();
  await control.press("ArrowRight");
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
  await page.goto("/?location=bilbao");
  const data = await (await responsePromise).json();
  expect(data.count).toBeGreaterThan(25);
  await expect(page.locator(".outings li")).toHaveCount(25);
  expect(data.map_results).toHaveLength(data.count);
  const markers = page.locator(".route-start");
  await expect(markers).toHaveCount(0);
  const original = new URL(page.url());
  const appliedSearch = () => {
    const current = new URL(page.url());
    current.searchParams.delete("map");
    return current.href;
  };
  const canvas = page.locator(".maplibregl-canvas");
  await canvas.press("+");
  await expect(markers.first()).toBeAttached();
  expect(appliedSearch()).toBe(original.href);
  const marker = page.locator(".route-start").first();
  await marker.focus();
  await marker.press("Enter");
  await expect(marker).toHaveClass(/is-selected/);
  await page.getByRole("dialog").press("Escape");
  await expect(marker).not.toHaveClass(/is-selected/);
  await page.locator("[data-load-more]").scrollIntoViewIfNeeded();
  await expect(page.locator(".outings li")).toHaveCount(50);
  await expect(markers.first()).toBeAttached();
  await canvas.press("-");
  await expect(markers).toHaveCount(0);
  expect(appliedSearch()).toBe(original.href);
});

test("unclassified routes use purple markers without an Other legend entry", async ({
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
  await page.goto("/?location=bilbao&radius=12");
  const marker = page.locator('.route-start[data-category="FUTURE"]');
  await expect(marker).toHaveCSS("background-color", "rgb(136, 84, 189)");
  await expect(page.locator(".route-map-legend")).not.toContainText("Other");
});

test("transport groups show an icon and expand into stops when zoomed", async ({
  page,
}) => {
  let stopRequests = 0;
  await page.route("**/api/v1/transport-stops/?**", (route) => {
    stopRequests++;
    expect(new URL(route.request().url()).searchParams.has("bounds")).toBe(
      true,
    );
    return route.fulfill({
      json: {
        type: "FeatureCollection",
        features: [0, 1, 2].map((i) => ({
          type: "Feature",
          id: i + 1,
          geometry: {
            type: "Point",
            coordinates: [-2.935 + i * 0.002, 43.263],
          },
          properties: {
            name: `Test stop ${i}`,
            icon: "bus",
            modes: ["bus"],
            outing_ids: [],
            operators: ["Euskotren"],
            websites: [
              { url: "https://www.euskotren.eus/", operator: "Euskotren" },
            ],
            distance_m: 240,
            service_verification: "scheduled",
          },
        })),
        transport_data: { status: "loaded" },
      },
    });
  });
  await page.goto("/?location=bilbao");
  const toggle = page.getByRole("button", {
    name: "Public transport",
    exact: true,
  });
  await expect(toggle).toBeDisabled();
  await expect(page.locator(".transport-overlay-control")).toHaveAttribute(
    "title",
    "Zoom in to see the public transport network.",
  );
  const mapCanvas = page.locator(".maplibregl-canvas");
  await mapCanvas.press("+");
  await expect(toggle).toBeEnabled();
  expect(stopRequests).toBe(0);
  await toggle.click();
  const group = page.locator(".transport-map-marker.is-cluster").first();
  await expect(group).toBeVisible();
  await mapCanvas.press("-");
  await expect(toggle).toBeDisabled();
  await expect(page.locator(".transport-map-marker")).toHaveCount(0);
  await mapCanvas.press("+");
  await expect(group).toBeVisible();
  expect(stopRequests).toBe(1);
  await expect(group.locator("svg")).toBeVisible();
  await expect(group).toHaveText("");
  await group.click();
  await expect(
    page.locator(".transport-map-marker:not(.is-cluster)"),
  ).not.toHaveCount(0);
  const remainingGroup = page
    .locator(".transport-map-marker.is-cluster")
    .first();
  await expect(remainingGroup).toBeVisible();
  await remainingGroup.click();
  await expect(
    page.locator(".transport-map-marker:not(.is-cluster)"),
  ).toHaveCount(3);
  await page.locator(".transport-map-marker:not(.is-cluster)").first().click();
  const station = page.locator(".transport-stop-popup");
  await expect(station).toContainText("Euskotren");
  await expect(station).toContainText("240 m from trail");
  await expect(
    station.getByRole("link", { name: "Euskotren website" }),
  ).toHaveAttribute("href", "https://www.euskotren.eus/");
  await expect(station.getByRole("link")).toHaveText("Website");
  await expect(station).not.toContainText(
    /straight line|Scheduled service|matching trail|Transport data/,
  );
  await expect(station.getByRole("heading")).toBeVisible();
  await expect(
    page.locator(
      '.maplibregl-ctrl-attrib a[href="https://nap.transportes.gob.es/licencia-datos"]',
    ),
  ).toBeAttached();
  await page
    .locator(".transport-popup-shell")
    .screenshot({ path: "../output/brand-draft/station-popup.png" });
});

test("hovering trail rows fades other map routes and restores them on leaving", async ({
  page,
}) => {
  await page.goto("/?location=bilbao&radius=12");
  await expect(page.locator(".route-start").first()).toBeAttached();
  const row = page.locator(".outings li").first();
  const id = await row
    .locator("[data-route-preview]")
    .getAttribute("data-route-preview");
  await row.hover();
  await expect(
    page.locator(`.route-start[data-route-id="${id}"]`),
  ).not.toHaveClass(/is-muted/);
  const others = page.locator(`.route-start:not([data-route-id="${id}"])`);
  await expect
    .poll(() =>
      others.evaluateAll((markers) =>
        markers.every((marker) => getComputedStyle(marker).opacity === "0.5"),
      ),
    )
    .toBe(true);
  await page.mouse.move(0, 0);
  await expect(page.locator(".route-start.is-muted")).toHaveCount(0);
  await page
    .getByRole("button", { name: "Update results", exact: true })
    .click();
  await expect(page.locator("[data-search-submit]")).toHaveAttribute(
    "aria-busy",
    "false",
  );
  await row.hover();
  await expect(page.locator(".route-start.is-muted")).not.toHaveCount(0);
  await page.mouse.move(0, 0);
  await expect(page.locator(".route-start.is-muted")).toHaveCount(0);
});

test("map selection fades other routes until its popup closes", async ({
  page,
}) => {
  await page.goto("/?location=bilbao&radius=12");
  const marker = page.locator(".route-start").first();
  await expect(marker).toBeAttached();
  const id = await marker.getAttribute("data-route-id");
  await marker.dispatchEvent("click");
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(marker).toHaveClass(/is-selected/);
  await expect(marker).toHaveCSS("opacity", "1");
  const others = page.locator(`.route-start:not([data-route-id="${id}"])`);
  await expect
    .poll(() =>
      others.evaluateAll((markers) =>
        markers.every((marker) => getComputedStyle(marker).opacity === "0.5"),
      ),
    )
    .toBe(true);
  await page.getByRole("dialog").press("Escape");
  await expect(page.locator(".route-start.is-muted")).toHaveCount(0);
  await expect(marker).not.toHaveClass(/is-selected/);
});

test("cleaned trail popup sits above controls and stays inside the map", async ({
  page,
}) => {
  await page.goto("/?trail_query=pr-bi-120");
  await expect(page.locator(".outings li > a").first()).toContainText(
    "Turtzioz/Trucios",
  );
  await expect(page.locator(".outings li > a").first()).not.toContainText(
    "Turzioz/Trucios Turtzioz/Trucios",
  );
  const map = page.locator(".map-canvas");
  await map.scrollIntoViewIfNeeded();
  const marker = page.locator(".route-start").first();
  await expect(marker).toBeAttached();
  await marker.dispatchEvent("click");
  const popup = page.getByRole("dialog");
  await expect(popup.getByRole("heading")).toHaveText("Turtzioz/Trucios");
  const mapBox = (await map.boundingBox())!;
  const popupBox = (await popup.boundingBox())!;
  expect(popupBox.x).toBeGreaterThanOrEqual(mapBox.x);
  expect(popupBox.y).toBeGreaterThanOrEqual(mapBox.y);
  expect(popupBox.x + popupBox.width).toBeLessThanOrEqual(
    mapBox.x + mapBox.width,
  );
  expect(popupBox.y + popupBox.height).toBeLessThanOrEqual(
    mapBox.y + mapBox.height,
  );
  // Place controls across the popup to check the actual browser paint order.
  await page.locator(".map-layer-tiles").evaluate(
    (el, position) => {
      Object.assign((el as HTMLElement).style, {
        left: `${position.x}px`,
        top: `${position.y}px`,
        right: "auto",
      });
    },
    { x: popupBox.x - mapBox.x, y: popupBox.y - mapBox.y },
  );
  const point = { x: popupBox.x + 20, y: popupBox.y + 20 };
  expect(
    await page.evaluate(
      ({ x, y }) =>
        !!document.elementFromPoint(x, y)?.closest(".maplibregl-popup"),
      point,
    ),
  ).toBe(true);
  await page.locator(".maplibregl-ctrl-attrib").evaluate((el, position) => {
    Object.assign((el as HTMLElement).style, {
      position: "fixed",
      left: `${position.x}px`,
      top: `${position.y}px`,
      width: "200px",
      height: "50px",
    });
  }, point);
  expect(
    await page.evaluate(
      ({ x, y }) =>
        !!document.elementFromPoint(x, y)?.closest(".maplibregl-popup"),
      point,
    ),
  ).toBe(true);
});

test("detail maps reuse square transit markers and station popups", async ({
  page,
  request,
}) => {
  const data = await (
    await request.get("/api/v1/outings/?location=bilbao")
  ).json();
  const outing = data.results.find(
    (item: any) => item.public_transport?.stop_count > 0,
  );
  expect(outing).toBeTruthy();
  await page.goto(`/outings/${outing.id}/`);
  await expect(
    page.getByRole("button", { name: "Public transport", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
  const marker = page.locator(".transport-map-marker").first();
  await expect(marker).toBeAttached();
  await expect(marker.locator("svg")).toBeAttached();
  await expect(marker).toHaveCSS("width", "26px");
  await expect(marker).toHaveCSS("height", "26px");
  const stop = page.locator(".transport-map-marker:not(.is-cluster)").first();
  if (!(await stop.count())) {
    await marker.dispatchEvent("click");
    const canvas = page.locator(".maplibregl-canvas");
    await canvas.press("Shift+Equal");
    await canvas.press("Shift+Equal");
  }
  await expect(stop).toBeAttached();
  await page.locator(".map-canvas").scrollIntoViewIfNeeded();
  await stop.dispatchEvent("click");
  await expect(page.locator(".transport-stop-popup")).toBeVisible();
  await expect(page.locator(".transport-stop-popup")).not.toContainText(
    /Scheduled service|Transport data: NAP|straight line/,
  );
  const popup = page.locator(".transport-popup-shell");
  await expect(popup).toHaveCSS("z-index", "10");
});

test("elevation axis always starts at zero instead of negative padding", async ({
  page,
}) => {
  await page.route("**/api/v1/outings/*/elevation/", (route) =>
    route.fulfill({
      json: {
        status: "available",
        distance_m: 1000,
        segments: [
          [
            { distance_m: 0, elevation_m: 25, longitude: -2.9, latitude: 43.2 },
            {
              distance_m: 1000,
              elevation_m: 680,
              longitude: -2.89,
              latitude: 43.2,
            },
          ],
        ],
      },
    }),
  );
  await page.goto("/outings/1/");
  const ticks = page.locator(
    '[data-elevation-chart] svg text[text-anchor="end"]',
  );
  await expect(ticks).toHaveCount(6);
  const labels = await ticks.allTextContents();
  const elevationLabels = labels.filter((label) => label !== "km").map(Number);
  expect(elevationLabels[0]).toBe(0);
  expect(elevationLabels.every((value) => value >= 0)).toBe(true);
});
