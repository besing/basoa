// Fall back to the overview geometry when a generated thumbnail is unavailable.
type Geometry = { type: string; coordinates: number[][][] };
const geometries = new Map<number, Geometry>();
let thumbnailManifest: Promise<Record<string, string> | null> | undefined;

function showGeneratedThumbnail(host: HTMLElement, sourceId: string) {
  const thumbnailDirectory =
    document.querySelector<HTMLElement>("[data-thumbnail-directory]")?.dataset
      .thumbnailDirectory || "/trail-thumbnails";
  thumbnailManifest ??= fetch(`${thumbnailDirectory}/thumbnails.json`)
    .then((response) => (response.ok ? response.json() : null))
    .catch(() => null);

  void thumbnailManifest.then((manifest) => {
    const filename = manifest?.[sourceId];
    if (typeof filename !== "string" || !/^[a-f0-9]{64}\.svg$/.test(filename)) return;
    const image = new Image(120, 80);
    image.alt = "";
    image.onload = () => {
      if (host.dataset.trailSourceId !== sourceId) return;
      host.replaceChildren(image);
      host.dataset.previewReady = "true";
    };
    image.src = `${thumbnailDirectory}/${filename}`;
  });
}

export function previewMarkup(geometry?: Geometry): string {
  if (geometry?.type !== "MultiLineString") return "";
  const segments = geometry.coordinates
    .map((line) =>
      line.filter(
        (point) =>
          point.length >= 2 &&
          Number.isFinite(point[0]) &&
          Number.isFinite(point[1]),
      ),
    )
    .filter((line) => line.length > 1);
  const points = segments.flat();
  if (!points.length) return "";
  let minLon = Infinity,
    maxLon = -Infinity,
    minLat = Infinity,
    maxLat = -Infinity;
  for (const [lon, lat] of points) {
    minLon = Math.min(minLon, lon);
    maxLon = Math.max(maxLon, lon);
    minLat = Math.min(minLat, lat);
    maxLat = Math.max(maxLat, lat);
  }
  const longitudeScale = Math.cos((((minLat + maxLat) / 2) * Math.PI) / 180);
  const width = (maxLon - minLon) * longitudeScale,
    height = maxLat - minLat;
  const scale = Math.min(104 / (width || 1e-9), 64 / (height || 1e-9));
  const project = ([lon, lat]: number[]) => [
    8 + (104 - width * scale) / 2 + (lon - minLon) * longitudeScale * scale,
    8 + (64 - height * scale) / 2 + (maxLat - lat) * scale,
  ];
  const paths = segments
    .map((line) => {
      const step = Math.max(1, Math.ceil(line.length / 120));
      const sampled = line.filter(
        (_, index) => index % step === 0 || index === line.length - 1,
      );
      return `<path d="${sampled
        .map(
          (point, index) =>
            `${index ? "L" : "M"}${project(point)
              .map((n) => n.toFixed(2))
              .join(",")}`,
        )
        .join(" ")}"/>`;
    })
    .join("");
  const [x, y] = project(points[0]);
  return `<svg viewBox="0 0 120 80" width="120" height="80" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths}<circle cx="${x.toFixed(2)}" cy="${y.toFixed(2)}" r="2.5" fill="var(--paper)"/></svg>`;
}

export function fillRoutePreviews(root: ParentNode = document) {
  for (const host of root.querySelectorAll<HTMLElement>(
    "[data-route-preview]",
  )) {
    const id = Number(host.dataset.routePreview);
    const sourceId = host.dataset.trailSourceId;
    if (sourceId && !host.dataset.thumbnailRequested) {
      host.dataset.thumbnailRequested = "true";
      showGeneratedThumbnail(host, sourceId);
    }
    if (host.dataset.previewReady === "true") continue;
    const markup = previewMarkup(geometries.get(id));
    if (markup) {
      host.innerHTML = markup;
      host.dataset.previewReady = "true";
    }
  }
}

export function rememberRouteGeometries(
  records: { id: number; geometry?: Geometry }[],
) {
  for (const record of records)
    if (record.geometry) geometries.set(record.id, record.geometry);
  fillRoutePreviews();
}

export function metricIcon(kind: "distance" | "ascent" | "descent"): string {
  const path =
    kind === "distance"
      ? '<path d="M3 12h18M7 8l-4 4 4 4m10-8 4 4-4 4"/>'
      : kind === "ascent"
        ? '<path d="M4 20 20 4M10 4h10v10"/>'
        : '<path d="m4 4 16 16M10 20h10V10"/>';
  return `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${path}</svg>`;
}
