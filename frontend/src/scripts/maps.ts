import { DEFAULT_RADIUS_KM } from "./search-url";
import { fitPopupInsideMap } from "./map-popups";
import { createTransportOverlay } from "./transport-overlay";
import { rememberRouteGeometries } from "./trail-previews";
import {
  createNetworkBadge,
  createShapeBadge,
  networkLabels,
  routeColor,
  routeColors,
} from "./route-symbols";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import "maplibre-gl/dist/maplibre-gl.css";

for (const section of document.querySelectorAll<HTMLElement>("[data-map]")) {
  const status = section.querySelector<HTMLElement>("[data-map-status]")!;
  const canvas = section.querySelector<HTMLElement>(".map-canvas")!;
  const loading = section.querySelector<HTMLElement>("[data-map-loading]")!;
  loading.hidden = false;
  let loadingTimeout: ReturnType<typeof setTimeout> | undefined;
  function finishLoading() {
    loading.hidden = true;
    clearTimeout(loadingTimeout);
  }
  section.querySelector("[data-layer]")?.closest("label")?.remove();
  const switcher = document.createElement("div");
  switcher.className = "map-layer-tiles";
  switcher.setAttribute("role", "group");
  switcher.setAttribute("aria-label", "Map layer");
  section.append(switcher);
  status.setAttribute("role", "status");
  function showFailure(message: string) {
    finishLoading();
    status.textContent = message + " ";
    const retry = document.createElement("a");
    retry.href = window.location.href;
    retry.textContent = "Reload map";
    status.append(retry);
  }
  let latestResults: any = null;
  let latestPreview: any = null;
  let latestElevationPoint: any = null;
  const rememberElevation = (event: Event) => {
    latestElevationPoint = (event as CustomEvent).detail;
  };
  window.addEventListener("elevation-cursor", rememberElevation);
  const rememberResults = (event: Event) => {
    latestResults = (event as CustomEvent).detail;
  };
  const rememberPreview = (event: Event) => {
    latestPreview = (event as CustomEvent).detail;
  };
  window.addEventListener("search-results", rememberResults);
  window.addEventListener("search-preview", rememberPreview);
  async function initialize() {
    try {
      const request = async (url: string) =>
        fetch(url, { signal: AbortSignal.timeout(15000) }).catch(() => null);
      const loadRoutes = async () => {
        if (section.dataset.overview) {
          const overview = await request(section.dataset.overview);
          const data = await overview?.json().catch(() => null);
          if (
            overview?.ok &&
            data?.count === Number(section.dataset.overviewCount)
          )
            return { ok: true, data, overview: true };
        }
        const response = await request(section.dataset.endpoint!);
        return {
          ok: Boolean(response?.ok),
          data: response?.ok ? await response.json() : { results: [] },
          overview: false,
        };
      };
      const routeRequest = loadRoutes();
      const ml = await import("maplibre-gl");
      ml.setWorkerUrl(workerUrl);
      const raster = (url: string, attribution: string) => ({
        version: 8 as const,
        sources: {
          base: {
            type: "raster" as const,
            tiles: [url],
            scheme: "tms" as const,
            tileSize: 256,
            attribution,
            maxzoom: 19,
          },
        },
        layers: [{ id: "base", type: "raster" as const, source: "base" }],
      });
      const styles: any = {
        terrain: "https://styles.maptoolkit.org/hiking.json",
        normal: "https://tiles.openfreemap.org/styles/liberty",
        satellite: raster(
          "https://tms-pnoa-ma.idee.es/1.0.0/pnoa-ma/{z}/{x}/{y}.jpeg",
          "© PNOA · Instituto Geográfico Nacional de España",
        ),
      };
      let center = section.dataset.center
        ? JSON.parse(section.dataset.center)
        : null;
      let nationwide = section.hasAttribute("data-country");
      let radius = Number(section.dataset.radius || DEFAULT_RADIUS_KM);
      if (latestPreview) {
        center = latestPreview.center;
        radius = latestPreview.radius;
        nationwide = latestPreview.nationwide;
      }
      const map = new ml.Map({
        container: canvas,
        center: center || [0, 0],
        zoom: center ? 10 : 0,
        style: styles.terrain,
        attributionControl: { compact: false },
      });
      let styleReady = false;
      map.once("style.load", () => {
        styleReady = true;
      });
      if (nationwide) fitSearch();
      const { ok, data, overview } = await routeRequest;
      if (latestPreview) {
        center = latestPreview.center;
        radius = latestPreview.radius;
        nationwide = latestPreview.nationwide;
      }
      if (
        !ok &&
        !section.dataset.center &&
        !section.hasAttribute("data-country")
      )
        throw Error("The route map is unavailable.");
      const detail = section.dataset.detail
        ? JSON.parse(section.dataset.detail)
        : null;
      let records = detail
        ? [{ ...detail, geometry: data }]
        : (latestResults || data).map_results ||
          (latestResults || data).results;
      if (
        !detail &&
        section.dataset.ids &&
        JSON.stringify(records.map((x: any) => x.id)) !== section.dataset.ids
      )
        throw Error("Results changed. Reload this page to update the map.");
      if (!detail) rememberRouteGeometries(records);
      let usingOverview = overview && !latestResults;
      let loadTimedOut = false;
      loadingTimeout = setTimeout(() => {
        loadTimedOut = true;
        showFailure("The map is taking too long to load.");
      }, 20000);
      const finishMapLoad = () => {
        finishLoading();
        if (loadTimedOut) status.textContent = "";
      };
      if (map.loaded()) finishMapLoad();
      else map.once("idle", finishMapLoad);
      if (
        (center || nationwide) &&
        !(latestResults || data).parameters?.trail_query
      )
        fitSearch();
      map.on("error", () => {
        loadTimedOut = false;
        showFailure("Some map data could not be loaded.");
      });
      let markers: import("maplibre-gl").Marker[] = [];
      let bounds = new ml.LngLatBounds();
      const transportOverlay =
        !detail || detail.public_transport?.map_features?.length
          ? createTransportOverlay(
              map,
              ml,
              section,
              detail
                ? ""
                : new URL(section.dataset.endpoint!, location.origin).search,
              detail ? detail.public_transport?.map_features || [] : undefined,
              () => Boolean(detail) || showsTrailheads(),
              styleReady,
            )
          : null;
      if (!detail && latestResults?.parameters)
        transportOverlay?.results(latestResults.parameters);
      let nameSearch = Boolean((latestResults || data).parameters?.trail_query);
      let hoveredRoute: number | null = null;
      let selectedRoute: number | null = null;
      const updateRouteOpacity = () => {
        const emphasizedRoute = hoveredRoute ?? selectedRoute;
        for (const layer of [
          "walk",
          "walk-outline",
          "walk-selected",
          "walk-selected-outline",
        ]) {
          if (map.getLayer(layer))
            map.setPaintProperty(
              layer,
              "line-opacity",
              emphasizedRoute === null
                ? 1
                : ["case", ["==", ["get", "id"], emphasizedRoute], 1, 0.5],
            );
        }
        for (const marker of markers) {
          const element = marker.getElement();
          const muted =
            emphasizedRoute !== null &&
            element.dataset.routeId !== String(emphasizedRoute);
          element.classList.toggle("is-muted", muted);
          marker.setOpacity(muted ? 0.5 : 1, muted ? 0.5 : 1);
        }
      };
      const radiusVisibility = () => {
        for (const layer of ["radius-fill", "radius-halo", "radius-line"]) {
          if (map.getLayer(layer))
            map.setLayoutProperty(
              layer,
              "visibility",
              nameSearch || nationwide ? "none" : "visible",
            );
        }
      };
      const resultsElement = !detail
        ? document.querySelector<HTMLElement>("[data-results]")
        : null;
      const rowFor = (target: EventTarget | null) =>
        target instanceof Element ? target.closest(".outings li") : null;
      const hoverRow = (event: PointerEvent | FocusEvent) => {
        const row = rowFor(event.target);
        if (!row || row === rowFor(event.relatedTarget)) return;
        const preview = row.querySelector<HTMLElement>("[data-route-preview]");
        hoveredRoute = preview ? Number(preview.dataset.routePreview) : null;
        updateRouteOpacity();
      };
      const leaveRow = (event: PointerEvent | FocusEvent) => {
        const row = rowFor(event.target);
        if (!row || row === rowFor(event.relatedTarget)) return;
        hoveredRoute = null;
        updateRouteOpacity();
      };
      resultsElement?.addEventListener("pointerover", hoverRow);
      resultsElement?.addEventListener("pointerout", leaveRow);
      resultsElement?.addEventListener("focusin", hoverRow);
      resultsElement?.addEventListener("focusout", leaveRow);
      function highlight(id: number | null) {
        selectedRoute = id;
        transportOverlay?.select(id);
        for (const marker of section.querySelectorAll<HTMLElement>(
          ".route-start",
        )) {
          const selected = id !== null && marker.dataset.routeId === String(id);
          marker.classList.toggle("is-selected", selected);
          marker.setAttribute("aria-expanded", String(selected));
        }
        if (map.getLayer("walk-selected"))
          map.setFilter("walk-selected", ["==", ["get", "id"], id ?? -1]);
        if (map.getLayer("walk-selected-outline"))
          map.setFilter("walk-selected-outline", [
            "==",
            ["get", "id"],
            id ?? -1,
          ]);
        updateRouteOpacity();
      }
      let activePopup: import("maplibre-gl").Popup | null = null;
      function showRoute(x: any, marker?: HTMLButtonElement, hydrated = false) {
        activePopup?.remove();
        highlight(x.id);
        const content = document.createElement("div");
        content.className = "route-popup";
        content.setAttribute("role", "dialog");
        content.setAttribute("aria-label", x.name);
        const title = document.createElement("h3");
        title.textContent = x.name;
        const meta = document.createElement("div");
        meta.className = "route-popup-meta";
        const code = document.createElement("span");
        code.className = "route-code";
        code.dataset.category = x.category;
        code.style.backgroundColor = routeColor(x.category);
        code.textContent = x.route_code || x.category;
        if (!networkLabels[x.category]) meta.append(code);
        for (const network of x.networks ?? [])
          meta.append(createNetworkBadge(network));
        meta.append(createShapeBadge(x.route_shape));
        const distance = document.createElement("p");
        distance.className = "route-popup-distance";
        distance.textContent = `${(x.walking_distance_m / 1000).toFixed(2)} km${x.route_shape === "network" ? " of mapped trail" : ""}`;
        const vertical = document.createElement("p");
        vertical.className = "route-popup-elevation";
        vertical.textContent = `↑ ${x.ascent_m == null ? "Unknown" : Math.round(x.ascent_m) + " m"} ascent · ↓ ${x.descent_m == null ? "Unknown" : Math.round(x.descent_m) + " m"} descent`;
        const details = document.createElement("a");
        details.className = "button";
        details.href = `/outings/${x.id}/`;
        details.textContent = "Details";
        const metrics = document.createElement("div");
        metrics.className = "route-popup-metrics";
        metrics.append(distance, vertical);
        content.append(title);
        if (!usingOverview || hydrated) content.append(meta, metrics);
        content.append(details);
        for (const notice of x.notices || []) {
          const text = document.createElement("p");
          text.className = "notice";
          text.textContent = notice.summary;
          content.append(text);
        }
        activePopup = new ml.Popup({
          className: "transport-popup-shell route-popup-shell",
          offset: 12,
          focusAfterOpen: false,
        })
          .setLngLat([x.trailhead.longitude, x.trailhead.latitude])
          .setDOMContent(content)
          .addTo(map);
        fitPopupInsideMap(activePopup, map, 460, x.geometry.coordinates);
        if (usingOverview && !hydrated) {
          const popup = activePopup;
          void request(`/api/v1/outings/${x.id}/`)
            .then((response) => (response?.ok ? response.json() : null))
            .then((info) => {
              if (info && activePopup === popup && popup.isOpen())
                showRoute({ ...x, ...info }, marker, true);
            })
            .catch(() => {});
        }
        content.tabIndex = -1;
        content.focus({ preventScroll: true });
        content.addEventListener("keydown", (event) => {
          if (event.key === "Escape") {
            activePopup?.remove();
            marker?.focus({ preventScroll: true });
          }
        });
        marker?.setAttribute("aria-expanded", "true");
        activePopup.on("close", () => {
          marker?.setAttribute("aria-expanded", "false");
          if (selectedRoute === x.id) highlight(null);
        });
      }
      function addRouteMarker(x: any) {
        const marker = document.createElement("button");
        marker.type = "button";
        marker.style.backgroundColor = routeColor(x.category);
        marker.dataset.category = x.category;
        marker.dataset.routeId = String(x.id);
        marker.setAttribute("aria-haspopup", "dialog");
        marker.setAttribute("aria-expanded", "false");
        marker.addEventListener("click", (event) => {
          event.stopPropagation();
          showRoute(x, marker);
        });
        marker.className = "route-start";
        marker.title = x.name;
        marker.setAttribute("aria-label", x.route_code + " · " + x.name);
        return new ml.Marker({ element: marker })
          .setLngLat([x.trailhead.longitude, x.trailhead.latitude])
          .addTo(map);
      }
      function viewportRadiusKm() {
        const center = map.getCenter();
        const midX = canvas.clientWidth / 2;
        const height = canvas.clientHeight;
        const top = map.unproject([midX, height * 0.06]);
        const bottom = map.unproject([midX, height * 0.94]);
        return (
          Math.min(center.distanceTo(top), center.distanceTo(bottom)) / 1000
        );
      }
      function showsTrailheads() {
        return viewportRadiusKm() <= 20;
      }
      function syncRouteMarkers() {
        const view = map.getBounds();
        const visible = detail
          ? records
          : showsTrailheads()
            ? records.filter((route: any) =>
                view.contains([
                  route.trailhead.longitude,
                  route.trailhead.latitude,
                ]),
              )
            : [];
        const existing = new Map(
          markers.map((marker) => [
            marker.getElement().dataset.routeId,
            marker,
          ]),
        );
        markers = visible.map((route: any) => {
          const id = String(route.id);
          const marker = existing.get(id);
          existing.delete(id);
          return marker ?? addRouteMarker(route);
        });
        for (const marker of existing.values()) marker.remove();
        if (
          !detail &&
          selectedRoute !== null &&
          !visible.some((route: any) => route.id === selectedRoute)
        )
          activePopup?.remove();
        updateRouteOpacity();
      }
      let detailTracks: Record<
        number,
        { type: "MultiLineString"; coordinates: number[][][] }
      > = {};
      let loadedArea: import("maplibre-gl").LngLatBounds | undefined;
      let detailRefreshZoom = Infinity;
      let pendingArea: import("maplibre-gl").LngLatBounds | undefined;
      let trackRequest: AbortController | undefined;
      const updateTrackDetail = async () => {
        if (detail || !nationwide || viewportRadiusKm() > 14) {
          trackRequest?.abort();
          pendingArea = undefined;
          return;
        }
        const view = map.getBounds();
        if (
          loadedArea?.contains(view.getSouthWest()) &&
          loadedArea.contains(view.getNorthEast()) &&
          map.getZoom() < detailRefreshZoom
        )
          return;
        if (
          pendingArea?.contains(view.getSouthWest()) &&
          pendingArea.contains(view.getNorthEast())
        )
          return;
        const dx = (view.getEast() - view.getWest()) / 3;
        const dy = (view.getNorth() - view.getSouth()) / 3;
        const area = new ml.LngLatBounds(
          [view.getWest() - dx, view.getSouth() - dy],
          [view.getEast() + dx, view.getNorth() + dy],
        );
        const bounds = [
          area.getWest(),
          area.getSouth(),
          area.getEast(),
          area.getNorth(),
        ];
        if (bounds[2] - bounds[0] > 1 || bounds[3] - bounds[1] > 1) return;
        trackRequest?.abort();
        const zoom = map.getZoom();
        const controller = new AbortController();
        trackRequest = controller;
        pendingArea = area;
        try {
          const response = await fetch(
            `/api/v1/map-tracks/?bounds=${bounds.map((n) => n.toFixed(5)).join(",")}`,
            {
              signal: controller.signal,
            },
          );
          if (!response.ok) return;
          const { tracks, complete } = await response.json();
          if (controller.signal.aborted) return;
          loadedArea = area;
          detailRefreshZoom = complete ? Infinity : zoom + 1;
          detailTracks = tracks;
          features = makeFeatures();
          const source = map.getSource("walk") as
            import("maplibre-gl").GeoJSONSource | undefined;
          if (source)
            void source.setData({ type: "FeatureCollection", features });
        } catch {
          // Keep the overview when the higher-resolution request cannot finish.
        } finally {
          if (trackRequest === controller) pendingArea = undefined;
        }
      };
      function makeFeatures() {
        return records.map((x: any) => {
          for (const line of x.geometry.coordinates)
            for (const point of line) bounds.extend(point);
          return {
            type: "Feature" as const,
            geometry: detailTracks[x.id] || x.geometry,
            properties: { id: x.id, category: x.category },
          };
        });
      }
      if (latestResults && !detail)
        records = latestResults.map_results || latestResults.results;
      let features = makeFeatures();
      function circle() {
        const coordinates: number[][] = [];
        if (!center || !radius)
          return { type: "FeatureCollection" as const, features: [] };
        const lat = (center[1] * Math.PI) / 180,
          lon = (center[0] * Math.PI) / 180,
          d = radius / 6371.0088;
        for (let i = 0; i <= 128; i++) {
          const bearing = (i / 128) * 2 * Math.PI;
          const y = Math.asin(
            Math.sin(lat) * Math.cos(d) +
              Math.cos(lat) * Math.sin(d) * Math.cos(bearing),
          );
          const x =
            lon +
            Math.atan2(
              Math.sin(bearing) * Math.sin(d) * Math.cos(lat),
              Math.cos(d) - Math.sin(lat) * Math.sin(y),
            );
          coordinates.push([(x * 180) / Math.PI, (y * 180) / Math.PI]);
        }
        return {
          type: "Feature" as const,
          properties: {},
          geometry: { type: "Polygon" as const, coordinates: [coordinates] },
        };
      }
      function fitSearch() {
        if (nationwide) {
          map.fitBounds(
            [
              [-9.55, 35.9],
              [4.5, 43.9],
            ],
            { padding: 32, duration: 0 },
          );
          return;
        }
        if (center && radius === 0) {
          map.jumpTo({ center, zoom: 14 });
          return;
        }
        const polygon = circle();
        if (polygon.geometry) {
          const area = new ml.LngLatBounds();
          for (const point of polygon.geometry.coordinates[0])
            area.extend(point as [number, number]);
          map.fitBounds(area, { padding: 45, duration: 0 });
        }
      }
      let restoreMapView = () => {};
      let resetAreaChoice = () => {};
      let clearAreaControl = () => {};
      if (!detail) {
        const useArea = document.createElement("button");
        useArea.type = "button";
        useArea.className = "use-map-area";
        useArea.textContent = "Use this area";
        useArea.hidden = true;
        section.append(useArea);
        let appliedView = { center: map.getCenter(), zoom: map.getZoom() };
        resetAreaChoice = () => {
          useArea.hidden = true;
          section.classList.remove("has-area-choice");
          appliedView = { center: map.getCenter(), zoom: map.getZoom() };
        };
        const updateAreaChoice = () => {
          const changed =
            appliedView.center.distanceTo(map.getCenter()) > 1 ||
            Math.abs(appliedView.zoom - map.getZoom()) > 0.001;
          useArea.hidden = !changed;
          section.classList.toggle("has-area-choice", changed);
        };
        restoreMapView = () => {
          const value = new URLSearchParams(location.search).get("map");
          if (!value) return;
          const coordinates = value.split(",");
          if (
            coordinates.length !== 3 ||
            coordinates.some((part) => !part.trim())
          )
            return;
          const [lng, lat, zoom] = coordinates.map(Number);
          if (
            ![lng, lat, zoom].every(Number.isFinite) ||
            Math.abs(lng) > 180 ||
            Math.abs(lat) > 85.051129 ||
            zoom < map.getMinZoom() ||
            zoom > map.getMaxZoom()
          )
            return;
          map.jumpTo({ center: [lng, lat], zoom });
          updateAreaChoice();
        };
        map.on("moveend", (event) => {
          if (!event.originalEvent) return;
          updateAreaChoice();
          const center = map.getCenter().wrap();
          const url = new URL(location.href);
          url.searchParams.set(
            "map",
            [
              center.lng.toFixed(5),
              center.lat.toFixed(5),
              map.getZoom().toFixed(3),
            ].join(","),
          );
          if (url.href !== location.href)
            history.replaceState(history.state, "", url);
        });
        const applyArea = () => {
          const next = map.getCenter();
          const km = viewportRadiusKm();
          const nextRadius = Math.max(5, Math.min(200, Math.floor(km)));
          window.dispatchEvent(
            new CustomEvent("search-map-area", {
              detail: { center: [next.lng, next.lat], radius: nextRadius },
            }),
          );
        };
        const applyPendingArea = (event: Event) => {
          if (useArea.hidden) return;
          event.preventDefault();
          applyArea();
        };
        useArea.addEventListener("click", applyArea);
        window.addEventListener("apply-map-area", applyPendingArea);
        clearAreaControl = () => {
          window.removeEventListener("apply-map-area", applyPendingArea);
        };
      }
      let originMarker =
        center && !nameSearch
          ? new ml.Marker({ color: "#252d20" }).setLngLat(center).addTo(map)
          : null;
      class KilometerScale extends ml.ScaleControl {
        onAdd(target: import("maplibre-gl").Map) {
          const node = super.onAdd(target);
          const format = () => {
            const text = node.textContent || "";
            if (/\s+m$/.test(text))
              node.textContent = `${Number(text.replace(/\s+m$/, "")) / 1000} km`;
          };
          target.on("move", format);
          format();
          return node;
        }
      }
      map.addControl(
        new KilometerScale({ unit: "metric", maxWidth: 100 }),
        "bottom-left",
      );
      const logo = document.createElement("a");
      logo.className = "maplibregl-ctrl maptoolkit-logo";
      logo.href = "https://www.maptoolkit.org/";
      const image = document.createElement("img");
      image.src =
        "https://www.maptoolkit.org/assets/maptoolkit-attribution.png";
      image.height = 24;
      image.alt = "Maptoolkit";
      logo.append(image);
      map.addControl(
        { onAdd: () => logo, onRemove: () => logo.remove() },
        "top-left",
      );
      const trackColor: import("maplibre-gl").ExpressionSpecification = [
        "to-color",
        [
          "coalesce",
          ["get", ["get", "category"], ["literal", routeColors]],
          routeColors.Other,
        ],
      ];
      const addRouteLayers = () => {
        // Indigo separates the basemap hiking network from FEDME colors and brown contours.
        if (map.getLayer("road_hiking"))
          map.setPaintProperty("road_hiking", "line-color", "#626b9b");
        if (map.getLayer("road_hiking_label"))
          map.setPaintProperty("road_hiking_label", "text-color", "#454e7b");
        for (const layer of ["road_hiking_shield", "road_hiking_node_shield"]) {
          if (map.getLayer(layer)) {
            map.setPaintProperty(layer, "icon-color", "#626b9b");
            map.setPaintProperty(layer, "text-color", "#ffffff");
          }
        }
        if (!detail || center) {
          map.addSource("search-radius", { type: "geojson", data: circle() });
          map.addLayer({
            id: "radius-fill",
            type: "fill",
            source: "search-radius",
            paint: { "fill-color": "#58634c", "fill-opacity": 0.1 },
          });
          map.addLayer({
            id: "radius-halo",
            type: "line",
            source: "search-radius",
            paint: { "line-color": "#f5f3eb", "line-width": 5 },
          });
          map.addLayer({
            id: "radius-line",
            type: "line",
            source: "search-radius",
            paint: { "line-color": "#252d20", "line-width": 2 },
          });
        }
        map.addSource("walk", {
          type: "geojson",
          data: { type: "FeatureCollection", features },
          attribution: [
            '<a href="https://centrodedescargas.cnig.es/CentroDescargas/senderos-fedme">Obra derivada de FEDME 2020-2026 CC BY 4.0 FEDME</a>',
            '<a href="https://www.mapa.gob.es/es/cartografia-y-sig/ide/descargas/desarrollo-rural/red-caminos-naturales">© Ministerio de Agricultura, Pesca y Alimentación</a>',
            '<a href="https://www.arcgis.com/home/item.html?id=261af7bc14db4deab7a01a957e13709d">Caminos Naturales ArcGIS · CC BY 4.0 MAPA</a>',
            '<a href="https://geoportal.navarra.es/es/idena/descargar">Derived from IDENA / Gobierno de Navarra · CC BY 4.0</a>',
            '<a href="https://centrodedescargas.cnig.es/CentroDescargas/redes-transporte">Obra derivada de IGR-RT 2026 CC-BY 4.0 scne.es</a>',
          ].join(" · "),
        });
        map.addLayer({
          id: "walk-outline",
          type: "line",
          source: "walk",
          paint: { "line-color": "white", "line-width": detail ? 7 : 5 },
        });
        map.addLayer({
          id: "walk",
          type: "line",
          source: "walk",
          paint: {
            "line-color": trackColor,
            "line-width": detail ? 4 : 2,
          },
        });
        const selectionFilter: any = ["==", ["get", "id"], selectedRoute ?? -1];
        map.addLayer({
          id: "walk-selected-outline",
          type: "line",
          source: "walk",
          filter: selectionFilter,
          paint: { "line-color": "white", "line-width": 7 },
        });
        map.addLayer({
          id: "walk-selected",
          type: "line",
          source: "walk",
          filter: selectionFilter,
          paint: {
            "line-color": trackColor,
            "line-width": 4,
          },
        });
        updateRouteOpacity();
        radiusVisibility();
      };
      map.on("style.load", addRouteLayers);
      if (styleReady || map.isStyleLoaded()) addRouteLayers();
      map.on("click", (event) => {
        if (
          map.getLayer("walk") &&
          !map.queryRenderedFeatures(event.point, { layers: ["walk"] }).length
        )
          highlight(null);
      });
      map.on("click", "walk", (event) => {
        const id = event.features?.[0]?.properties?.id;
        const route = records.find((x: any) => x.id === Number(id));
        if (route) showRoute(route);
      });
      map.on("mouseenter", "walk", () => {
        map.getCanvas().style.cursor = "pointer";
      });
      map.on("mouseleave", "walk", () => {
        map.getCanvas().style.cursor = "";
      });
      const legend = document.createElement("div");
      legend.className = "route-map-legend";
      legend.setAttribute("aria-label", "Route categories");
      for (const category of [
        "GR",
        "PR",
        "SL",
        ...Object.keys(networkLabels),
      ]) {
        const item = document.createElement("span");
        const swatch = document.createElement("i");
        swatch.style.backgroundColor = routeColor(category);
        swatch.setAttribute("aria-hidden", "true");
        item.append(
          swatch,
          document.createTextNode(networkLabels[category] ?? category),
        );
        legend.append(item);
      }
      section.append(legend);
      const profileElement = document.createElement("div");
      profileElement.className = "profile-map-marker";
      profileElement.hidden = true;
      profileElement.setAttribute("aria-label", "Selected elevation point");
      const profileMarker = detail
        ? new ml.Marker({ element: profileElement })
            .setLngLat([0, 0])
            .addTo(map)
        : null;
      const onElevation = (event: Event) => {
        if (!profileMarker) return;
        const point = (event as CustomEvent).detail;
        profileElement.hidden = !point;
        if (point) {
          profileMarker.setLngLat([point.longitude, point.latitude]);
          profileElement.title = `${Math.round(point.elevation_m)} m`;
        }
      };
      window.addEventListener("elevation-cursor", onElevation);
      if (latestElevationPoint)
        onElevation(
          new CustomEvent("elevation-cursor", { detail: latestElevationPoint }),
        );
      const fitNameResults = () => {
        if (!bounds.isEmpty())
          map.fitBounds(bounds, { padding: 50, maxZoom: 13.5, duration: 0 });
      };
      if (nameSearch) fitNameResults();
      else if (center || nationwide) fitSearch();
      else if (!bounds.isEmpty())
        map.fitBounds(bounds, { padding: 35, maxZoom: 16, duration: 0 });
      resetAreaChoice();
      restoreMapView();
      syncRouteMarkers();
      if (!detail) {
        map.on("moveend", syncRouteMarkers);
        map.on("moveend", updateTrackDetail);
        void updateTrackDetail();
      }
      for (const [key, label] of [
        ["terrain", "Terrain"],
        ["normal", "Normal"],
        ["satellite", "Satellite"],
      ]) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "layer-preview " + key;
        button.textContent = label;
        button.setAttribute("aria-pressed", String(key === "terrain"));
        button.addEventListener("click", () => {
          logo.hidden = key !== "terrain";
          map.setStyle(styles[key], { diff: false });
          for (const other of switcher.querySelectorAll("button"))
            other.setAttribute("aria-pressed", String(other === button));
        });
        switcher.append(button);
      }
      const onPreview = (event: Event) => {
        if (detail) return;
        const state = (event as CustomEvent).detail;
        nameSearch = false;
        nationwide = state.nationwide;
        center = state.center;
        radius = state.radius;
        radiusVisibility();
        if (center) {
          if (originMarker) originMarker.setLngLat(center);
          else
            originMarker = new ml.Marker({ color: "#252d20" })
              .setLngLat(center)
              .addTo(map);
        } else {
          originMarker?.remove();
          originMarker = null;
        }
        const source = map.getSource("search-radius") as
          import("maplibre-gl").GeoJSONSource | undefined;
        if (source) void source.setData(circle());
        if (state.fit) fitSearch();
        resetAreaChoice();
      };
      const onResults = (event: Event) => {
        if (detail) return;
        activePopup?.remove();
        highlight(null);
        hoveredRoute = null;
        usingOverview = false;
        nameSearch = Boolean(
          (event as CustomEvent).detail.parameters?.trail_query,
        );
        radiusVisibility();
        if (nameSearch) {
          originMarker?.remove();
          originMarker = null;
        }
        transportOverlay?.results((event as CustomEvent).detail.parameters);
        records =
          (event as CustomEvent).detail.map_results ||
          (event as CustomEvent).detail.results;
        markers.forEach((m) => m.remove());
        markers = [];
        bounds = new ml.LngLatBounds();
        features = makeFeatures();
        if (nameSearch && !(event as CustomEvent).detail.preserveView) {
          fitNameResults();
          resetAreaChoice();
        }
        syncRouteMarkers();
        const source = map.getSource("walk") as
          import("maplibre-gl").GeoJSONSource | undefined;
        if (source)
          void source.setData({ type: "FeatureCollection", features });
      };
      const onMapSearchError = () =>
        showFailure("The updated trails could not be loaded on the map.");
      window.addEventListener("search-map-error", onMapSearchError);
      window.addEventListener("search-preview", onPreview);
      window.addEventListener("search-results", onResults);
      const resize = new ResizeObserver(() => map.resize());
      resize.observe(canvas);
      window.addEventListener("pagehide", (event) => {
        // A cached page resumes without rerunning this module. Preserve its map.
        if (event.persisted) return;
        finishLoading();
        resultsElement?.removeEventListener("pointerover", hoverRow);
        resultsElement?.removeEventListener("pointerout", leaveRow);
        resultsElement?.removeEventListener("focusin", hoverRow);
        resultsElement?.removeEventListener("focusout", leaveRow);
        window.removeEventListener("search-map-error", onMapSearchError);
        window.removeEventListener("search-preview", onPreview);
        window.removeEventListener("search-results", onResults);
        window.removeEventListener("search-results", rememberResults);
        window.removeEventListener("search-preview", rememberPreview);
        window.removeEventListener("elevation-cursor", onElevation);
        window.removeEventListener("elevation-cursor", rememberElevation);
        activePopup?.remove();
        trackRequest?.abort();
        transportOverlay?.destroy();
        clearAreaControl();
        resize.disconnect();
        map.remove();
      });
      window.addEventListener("pageshow", (event) => {
        if (event.persisted) map.resize();
      });
      if (!ok && !latestResults) {
        showFailure("The trails could not be loaded on the map.");
      } else {
        status.textContent = "";
      }
    } catch (error) {
      showFailure(error instanceof Error ? error.message : "Map unavailable.");
    }
  }
  void initialize();
}
