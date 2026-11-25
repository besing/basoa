const routeMap = document.getElementById("route-map");
const layerSelect = document.getElementById("basemap");
const data = JSON.parse(document.getElementById("route-data").textContent);

function rasterStyle(url, attribution, maxzoom) {
  return {
    version: 8,
    sources: {
      basemap: { type: "raster", tiles: [url], scheme: "tms", tileSize: 256, attribution, maxzoom },
    },
    layers: [{ id: "basemap", type: "raster", source: "basemap" }],
  };
}

const styles = {
  normal: "https://tiles.openfreemap.org/styles/liberty",
  terrain: "https://styles.maptoolkit.org/hiking.json",
  satellite: rasterStyle(
    "https://tms-pnoa-ma.idee.es/1.0.0/pnoa-ma/{z}/{x}/{y}.jpeg",
    "© PNOA · Instituto Geográfico Nacional de España", 19,
  ),
};

function initMap() {
  const outings = data.outings ?? [data];
  const bounds = new maplibregl.LngLatBounds();
  const tracks = { type: "FeatureCollection", features: [] };
  const map = new maplibregl.Map({
    container: routeMap,
    style: styles[layerSelect.value],
    attributionControl: { compact: false },
    center: outings[0].start,
    zoom: 12,
  });
  const logo = document.createElement("a");
  logo.className = "maplibregl-ctrl maptoolkit-logo";
  logo.href = "https://www.maptoolkit.org/";
  logo.target = "_blank";
  logo.rel = "noopener";
  const logoImage = document.createElement("img");
  logoImage.src = "https://www.maptoolkit.org/assets/maptoolkit-attribution.png";
  logoImage.alt = "Maptoolkit";
  logoImage.height = 24;
  logo.append(logoImage);
  map.addControl({
    onAdd: () => logo,
    onRemove: () => logo.remove(),
  }, "top-left");
  for (const outing of outings) {
    tracks.features.push({ type: "Feature", geometry: outing.track, properties: {} });
    for (const line of outing.track.coordinates) {
      for (const point of line) bounds.extend(point);
    }
    bounds.extend(outing.start);

    if (outing.url) {
      const marker = document.createElement("a");
      marker.className = "route-start";
      marker.href = outing.url;
      marker.title = outing.name;
      marker.setAttribute("aria-label", [outing.code, outing.name].filter(Boolean).join(" · "));
      new maplibregl.Marker({ element: marker }).setLngLat(outing.start).addTo(map);
    } else {
      new maplibregl.Marker({ color: "#215a38" }).setLngLat(outing.start)
        .setPopup(new maplibregl.Popup().setText("Trailhead")).addTo(map);
    }
  }
  map.on("style.load", () => {
    map.addSource("walk", { type: "geojson", data: tracks, attribution: "Trail geometry © FEDME · CC BY 4.0" });
    map.addLayer({ id: "walk-outline", type: "line", source: "walk",
      paint: { "line-color": "#fff", "line-width": 7 } });
    map.addLayer({ id: "walk", type: "line", source: "walk",
      paint: { "line-color": "#176541", "line-width": 4 } });
  });
  map.fitBounds(bounds, { padding: 35, maxZoom: 16, duration: 0 });
  layerSelect.addEventListener("change", () => {
    logo.hidden = layerSelect.value !== "terrain";
    map.setStyle(styles[layerSelect.value], { diff: false });
  });
  layerSelect.disabled = false;
}

try {
  initMap();
} catch {
  routeMap.textContent = "The map is unavailable. The hike information is still available on this page.";
}
