import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import "maplibre-gl/dist/maplibre-gl.css";

for (const section of document.querySelectorAll<HTMLElement>("[data-map]")) {
  const status = section.querySelector<HTMLElement>("[data-map-status]")!;
  const canvas = section.querySelector<HTMLElement>(".map-canvas")!;
  const select = section.querySelector<HTMLSelectElement>("[data-layer]")!;
  status.setAttribute("role", "status");
  function showFailure(message: string) {
    status.textContent = message + " ";
    const retry = document.createElement("a");
    retry.href = window.location.href;
    retry.textContent = "Reload map";
    status.append(retry);
  }
  async function initialize() {
    try {
      const response = await fetch(section.dataset.endpoint!, {
        signal: AbortSignal.timeout(15000),
      });
      if (!response.ok) throw Error("The route map is unavailable.");
      const data = await response.json();
      const detail = section.dataset.detail
        ? JSON.parse(section.dataset.detail)
        : null;
      const records = detail ? [{ ...detail, geometry: data }] : data.results;
      if (
        !detail &&
        JSON.stringify(records.map((x: any) => x.id)) !== section.dataset.ids
      )
        throw Error("Results changed. Reload this page to update the map.");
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
      const map = new ml.Map({
        container: canvas,
        style: styles.terrain,
        attributionControl: { compact: false },
      });
      map.on("error", () => showFailure("Some map data could not be loaded."));
      const bounds = new ml.LngLatBounds();
      const features = records.map((x: any) => {
        for (const line of x.geometry.coordinates)
          for (const point of line) bounds.extend(point);
        const marker = document.createElement("a");
        marker.className = "route-start";
        marker.href = "/outings/" + x.id + "/";
        marker.title = x.name;
        marker.setAttribute("aria-label", x.route_code + " · " + x.name);
        new ml.Marker({ element: marker })
          .setLngLat([x.trailhead.longitude, x.trailhead.latitude])
          .addTo(map);
        return {
          type: "Feature" as const,
          geometry: x.geometry,
          properties: {},
        };
      });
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
      map.on("style.load", () => {
        map.addSource("walk", {
          type: "geojson",
          data: { type: "FeatureCollection", features },
          attribution: "Trail geometry © FEDME · CC BY 4.0",
        });
        map.addLayer({
          id: "walk-outline",
          type: "line",
          source: "walk",
          paint: { "line-color": "white", "line-width": 7 },
        });
        map.addLayer({
          id: "walk",
          type: "line",
          source: "walk",
          paint: { "line-color": "#176541", "line-width": 4 },
        });
      });
      map.fitBounds(bounds, { padding: 35, maxZoom: 16, duration: 0 });
      select.addEventListener("change", () => {
        logo.hidden = select.value !== "terrain";
        map.setStyle(styles[select.value], { diff: false });
      });
      const resize = new ResizeObserver(() => map.resize());
      resize.observe(canvas);
      window.addEventListener("pagehide", (event) => {
        // A cached page resumes without rerunning this module. Preserve its map.
        if (event.persisted) return;
        resize.disconnect();
        map.remove();
      });
      window.addEventListener("pageshow", (event) => {
        if (event.persisted) map.resize();
      });
      status.textContent = "";
    } catch (error) {
      showFailure(error instanceof Error ? error.message : "Map unavailable.");
    }
  }
  void initialize();
}
