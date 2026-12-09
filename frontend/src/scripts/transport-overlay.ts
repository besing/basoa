import { copyRouteFilters } from "./route-filters";
import { websiteLinks } from "./public-transport";
import { fitPopupInsideMap } from "./map-popups";
import type { Map, Marker, Popup, GeoJSONSource } from "maplibre-gl";

type Feature = {
  type: "Feature";
  id: number;
  geometry: { type: "Point"; coordinates: [number, number] };
  properties: any;
};
const empty = () => ({
  type: "FeatureCollection" as const,
  features: [] as Feature[],
});

function stopFallbackIcon(): string {
  return '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="10"/><path d="M8.5 7v10M15.5 7v10M8.5 12h7"/></svg>';
}

const modePaths: Record<string, string> = {
  bus: '<rect x="5" y="3" width="14" height="16" rx="3"/><path d="M8 6h8v6H8zM8 19v2m8-2v2M3 8v4m18-4v4"/><circle cx="8.5" cy="15.5" r=".8" fill="currentColor" stroke="none"/><circle cx="15.5" cy="15.5" r=".8" fill="currentColor" stroke="none"/>',
  coach:
    '<rect x="5" y="3" width="14" height="16" rx="3"/><path d="M8 6h8v6H8zM8 19v2m8-2v2M3 8v4m18-4v4"/><circle cx="8.5" cy="15.5" r=".8" fill="currentColor" stroke="none"/><circle cx="15.5" cy="15.5" r=".8" fill="currentColor" stroke="none"/>',
  train:
    '<rect x="5" y="3" width="14" height="15" rx="4"/><path d="M8 6h8v5H8zM9 18l-3 4m9-4 3 4M8 20h8"/><circle cx="8.5" cy="14.5" r=".8" fill="currentColor" stroke="none"/><circle cx="15.5" cy="14.5" r=".8" fill="currentColor" stroke="none"/>',
  metro: '<circle cx="12" cy="12" r="9"/><path d="M7 16V8l5 6 5-6v8"/>',
  tram: '<rect x="6" y="6" width="12" height="13" rx="2"/><path d="M6 12h12M9 6l3-4 3 4M9 19l-2 3m8-3 2 3"/>',
  ferry: '<path d="M4 12l8 8 8-8-8-3-8 3Zm3-1V5h10v6M3 21q3-3 6 0t6 0t6 0"/>',
  funicular: '<path d="M3 20L21 4M5 13l9-8 5 5-9 8-5-5Zm3-2 5 5m-1-9 5 5"/>',
  "cable transport": '<path d="M2 3h20M12 3v5M7 8h10l3 10H4L7 8Zm5 0v10"/>',
  trolleybus:
    '<rect x="5" y="6" width="14" height="13" rx="2"/><path d="M5 12h14M8 6l3-4m5 4 3-4M8 19v3m8-3v3"/>',
  monorail:
    '<rect x="5" y="4" width="14" height="14" rx="4"/><path d="M5 11h14M12 18v4"/>',
};
const knownMode = (mode: string) => Object.hasOwn(modePaths, mode);

function modeIcon(mode: string): string {
  if (!knownMode(mode)) return stopFallbackIcon();
  return `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${modePaths[mode]}</svg>`;
}

function stopIcon(modes: string[], preferredMode?: string): string {
  return modeIcon(
    modes.find((mode) => mode === preferredMode && knownMode(mode)) ??
      modes.find(knownMode) ??
      "",
  );
}

export function transportBadges(transport?: {
  stop_count: number;
  modes?: string[];
}): string {
  if (!transport?.stop_count) return "";
  const modes = [
    ...new Set(
      (transport.modes || []).map((mode) => (knownMode(mode) ? mode : "")),
    ),
  ];
  return (modes.length ? modes : [""])
    .map((mode) => {
      const label = mode ? mode[0].toUpperCase() + mode.slice(1) : "Transit";
      return `<span class="transport-badge">${modeIcon(mode)} ${label}</span>`;
    })
    .join("");
}

export function createTransportOverlay(
  map: Map,
  ml: any,
  section: HTMLElement,
  initialQuery: string,
  initialFeatures: Feature[] | undefined,
  canShowStops: () => boolean,
  initialStyleReady: boolean,
) {
  let enabled = initialFeatures !== undefined;
  let available = canShowStops();
  const visible = () => enabled && available;
  let selected: number | null = null;
  function membershipQuery(value: string) {
    const params = new URLSearchParams(value);
    for (const key of ["sort", "order", "page", "include"]) params.delete(key);
    params.sort();
    return params.toString();
  }
  let query = membershipQuery(initialQuery);
  let loadedArea: import("maplibre-gl").LngLatBounds | undefined;
  let pendingArea: import("maplibre-gl").LngLatBounds | undefined;
  let loadedQuery = initialFeatures !== undefined ? query : "";
  let features: Feature[] = initialFeatures || [];
  const madridDay = () =>
    new Date().toLocaleDateString("en-CA", { timeZone: "Europe/Madrid" });
  let loadedDay = madridDay();
  let loadedAt = Date.now();
  let controller: AbortController | null = null;
  let generation = 0;
  let popup: Popup | null = null;
  let markers = new globalThis.Map<string, Marker>();
  const control = document.createElement("div");
  control.className = "transport-overlay-control";
  const toggle = document.createElement("button");
  toggle.type = "button";
  toggle.innerHTML = modeIcon("train");
  toggle.setAttribute("aria-label", "Public transport");
  function updateToggle() {
    toggle.disabled = !available;
    control.title = available
      ? ""
      : "Zoom in to see the public transport network.";
    toggle.setAttribute("aria-pressed", String(visible()));
  }
  updateToggle();
  const message = document.createElement("span");
  message.className = "transport-overlay-message";
  message.setAttribute("role", "status");
  control.append(toggle, message);
  section.append(control);
  let selectedStatus = "";

  function clearMarkers() {
    markers.forEach((marker) => marker.remove());
    markers.clear();
  }
  function collection() {
    return {
      type: "FeatureCollection" as const,
      features: features.map((f) => ({
        ...f,
        properties: {
          ...f.properties,
          selected:
            selected === null || f.properties.outing_ids.includes(selected),
        },
      })),
    };
  }
  function updateSource() {
    clearMarkers();
    const source = map.getSource("transport-stops") as
      GeoJSONSource | undefined;
    if (source) void source.setData(visible() ? collection() : empty());
  }
  function showStop(feature: Feature, button: HTMLButtonElement) {
    popup?.remove();
    const p = feature.properties;
    const content = document.createElement("div");
    content.className = "transport-stop-popup";
    content.setAttribute("role", "dialog");
    content.setAttribute("aria-label", p.name);
    const header = document.createElement("div");
    header.className = "transport-stop-heading";
    const icon = document.createElement("span");
    icon.className = "transport-stop-icon";
    icon.innerHTML = stopIcon(p.modes, p.icon);
    const heading = document.createElement("div");
    const title = document.createElement("h3");
    title.textContent = p.name;
    const modes = document.createElement("p");
    modes.className = "transport-stop-modes";
    modes.textContent = p.modes.join(" / ") || "Public transport";
    heading.append(title, modes);
    header.append(icon, heading);
    content.append(header);
    if (p.operators?.length) {
      const operator = document.createElement("p");
      operator.className = "transport-stop-operator";
      operator.textContent = p.operators.join(" / ");
      content.append(operator);
    }
    const distance =
      selected !== null ? p.distances?.[String(selected)] : p.distance_m;
    const access = document.createElement("p");
    access.className = "transport-stop-distance";
    const value = document.createElement("strong");
    value.textContent = `${Math.round(distance ?? p.distance_m)} m`;
    access.append(
      value,
      ` from ${selected !== null && distance !== undefined ? "selected trail" : "trail"}`,
    );
    content.append(access);
    if (p.booking_required || p.service_verification === "unverified") {
      const note = document.createElement("p");
      note.className = "transport-stop-note";
      note.textContent = [
        p.service_verification === "unverified" ? "Service unverified." : "",
        p.booking_required ? "Some services require booking." : "",
      ]
        .filter(Boolean)
        .join(" ");
      content.append(note);
    }
    const websites = websiteLinks(p);
    if (websites) content.append(websites);
    popup = new ml.Popup({
      maxWidth: "300px",
      offset: 16,
      className: "transport-popup-shell",
    })
      .setLngLat(feature.geometry.coordinates)
      .setDOMContent(content)
      .addTo(map);
    fitPopupInsideMap(popup!, map);
    popup!.on("close", () => button.focus({ preventScroll: true }));
  }
  function render() {
    if (
      !visible() ||
      !map.getSource("transport-stops") ||
      !map.isSourceLoaded("transport-stops")
    )
      return;
    const next = new globalThis.Map<string, Marker>();
    const byId = new globalThis.Map(features.map((f) => [String(f.id), f]));
    for (const item of map.querySourceFeatures("transport-stops")) {
      const props = item.properties || {};
      const cluster = Boolean(props.cluster);
      const key = cluster ? `cluster-${props.cluster_id}` : `stop-${item.id}`;
      if (next.has(key) || item.geometry.type !== "Point") continue;
      const position = item.geometry.coordinates as [number, number];
      if (!map.getBounds().contains(position)) continue;
      const original = byId.get(String(item.id));
      if (!cluster && !original) continue;
      let marker = markers.get(key);
      if (!marker) {
        const button = document.createElement("button");
        button.type = "button";
        button.addEventListener("click", (event) => event.stopPropagation());
        button.className =
          "transport-map-marker" + (cluster ? " is-cluster" : "");
        if (cluster) {
          button.innerHTML = stopFallbackIcon();
          button.setAttribute(
            "aria-label",
            "Public transport. Zoom in to see stops",
          );
          const clusterId = Number(props.cluster_id);
          button.onclick = () => {
            const source = map.getSource("transport-stops") as GeoJSONSource;
            void source
              .getClusterExpansionZoom(clusterId)
              .then((zoom) => map.easeTo({ center: position, zoom }));
          };
        } else {
          button.innerHTML = stopIcon(
            original!.properties.modes,
            original!.properties.icon,
          );
          button.setAttribute(
            "aria-label",
            `Public transport: ${original!.properties.name}`,
          );
          button.title = `${original!.properties.name} · ${original!.properties.modes.join(" / ")}`;
          button.onclick = () => showStop(original!, button);
        }
        marker = new ml.Marker({ element: button })
          .setLngLat(position)
          .addTo(map);
      }
      if (!marker) continue;
      const relevant =
        selected === null ||
        (cluster
          ? Number(props.selected_count) > 0
          : original!.properties.outing_ids.includes(selected));
      marker.getElement().classList.toggle("is-dimmed", !relevant);
      next.set(key, marker);
    }
    markers.forEach((marker, key) => {
      if (!next.has(key)) marker.remove();
    });
    markers = next;
  }
  function styleLoaded() {
    if (map.getSource("transport-stops")) return;
    map.addSource("transport-stops", {
      type: "geojson",
      data: visible() ? collection() : empty(),
      cluster: true,
      clusterRadius: 45,
      clusterMaxZoom: 13,
      clusterProperties: {
        selected_count: ["+", ["case", ["get", "selected"], 1, 0]],
      },
      attribution:
        '<a href="https://nap.transportes.gob.es/licencia-datos">Transport data: NAP</a> · Ministerio de Transportes y Movilidad Sostenible',
    });
    // A transparent layer activates tiled source loading; accessible HTML buttons render its clusters/icons.
    map.addLayer({
      id: "transport-hit-source",
      type: "circle",
      source: "transport-stops",
      paint: { "circle-radius": 0, "circle-opacity": 0 },
    });
  }
  async function load() {
    if (!visible()) return;
    const view = map.getBounds();
    const coversView = (area?: import("maplibre-gl").LngLatBounds) =>
      area?.contains(view.getSouthWest()) && area.contains(view.getNorthEast());
    if (coversView(pendingArea)) return;
    if (
      initialFeatures !== undefined ||
      (loadedQuery === query &&
        coversView(loadedArea) &&
        loadedDay === madridDay() &&
        Date.now() - loadedAt < 300_000)
    ) {
      message.textContent = features.length
        ? ""
        : "No qualifying stops near these trails";
      updateSource();
      return;
    }
    const request = ++generation;
    controller?.abort();
    controller = new AbortController();
    const dx = (view.getEast() - view.getWest()) / 3;
    const dy = (view.getNorth() - view.getSouth()) / 3;
    const area = new ml.LngLatBounds(
      [
        Math.max(-180, view.getWest() - dx),
        Math.max(-90, view.getSouth() - dy),
      ],
      [Math.min(180, view.getEast() + dx), Math.min(90, view.getNorth() + dy)],
    );
    pendingArea = area;
    message.textContent = "Loading stops…";
    try {
      const params = new URLSearchParams(query);
      params.delete("include");
      params.delete("page");
      params.set(
        "bounds",
        [area.getWest(), area.getSouth(), area.getEast(), area.getNorth()]
          .map((value) => value.toFixed(5))
          .join(","),
      );
      const response = await fetch(`/api/v1/transport-stops/?${params}`, {
        signal: AbortSignal.any([
          controller.signal,
          AbortSignal.timeout(15000),
        ]),
      });
      if (!response.ok) throw Error();
      const data = await response.json();
      if (request !== generation) return;
      features = data.features.map((feature: Feature) => ({
        ...feature,
        properties: {
          ...feature.properties,
          websites: feature.properties.website_ids
            ? feature.properties.website_ids.map(
                (id: string) => data.websites[id],
              )
            : feature.properties.websites || [],
        },
      }));
      loadedQuery = query;
      loadedArea = area;
      loadedDay = madridDay();
      loadedAt = Date.now();
      selectedStatus = data.transport_data?.status;
      message.textContent = features.length
        ? ""
        : selectedStatus === "not_loaded" || selectedStatus === "outdated"
          ? "Transport data unavailable or outdated"
          : "No qualifying stops near these trails";
      updateSource();
    } catch (error) {
      if (
        request !== generation ||
        (error instanceof DOMException && error.name === "AbortError")
      )
        return;
      message.textContent = "Stops unavailable. Toggle off/on to retry.";
    } finally {
      if (request === generation) pendingArea = undefined;
    }
  }
  function hideStops() {
    generation++;
    controller?.abort();
    pendingArea = undefined;
    popup?.remove();
    updateSource();
    message.textContent = "";
  }
  toggle.onclick = () => {
    if (!available) return;
    enabled = !enabled;
    updateToggle();
    if (enabled) void load();
    else hideStops();
  };
  function updateViewport() {
    const next = canShowStops();
    if (next !== available) {
      available = next;
      updateToggle();
      if (!available) hideStops();
      else if (enabled) {
        void load();
        return;
      }
    }
    if (visible() && initialFeatures === undefined) {
      const view = map.getBounds();
      if (
        !loadedArea?.contains(view.getSouthWest()) ||
        !loadedArea.contains(view.getNorthEast())
      )
        void load();
    }
    render();
  }
  map.on("style.load", styleLoaded);
  map.on("idle", render);
  map.on("moveend", updateViewport);
  map.on("resize", updateViewport);
  if (initialStyleReady || map.isStyleLoaded()) styleLoaded();
  void load();
  return {
    select(id: number | null) {
      popup?.remove();
      selected = id;
      updateSource();
    },
    results(parameters: any) {
      const params = new URLSearchParams({
        radius_km: String(parameters.radius_km),
        nationwide: String(Boolean(parameters.nationwide)),
        circular_only: String(parameters.circular_only),
        public_transport_only: String(parameters.public_transport_only),
      });
      const limits = new URLSearchParams(parameters);
      copyRouteFilters(limits, params);
      if (parameters.trail_query)
        params.set("trail_query", parameters.trail_query);
      if (parameters.location) params.set("location", parameters.location);
      else if (!parameters.nationwide) {
        params.set("lat", String(parameters.lat));
        params.set("lon", String(parameters.lon));
      }
      const nextQuery = membershipQuery(params.toString());
      if (nextQuery === query) {
        if (enabled) void load();
        return;
      }
      query = nextQuery;
      generation++;
      controller?.abort();
      features = [];
      pendingArea = undefined;
      loadedArea = undefined;
      loadedQuery = "";
      selected = null;
      popup?.remove();
      updateSource();
      if (enabled) void load();
    },
    destroy() {
      generation++;
      controller?.abort();
      popup?.remove();
      clearMarkers();
      control.remove();
      map.off("idle", render);
      map.off("moveend", updateViewport);
      map.off("resize", updateViewport);
      map.off("style.load", styleLoaded);
    },
  };
}
