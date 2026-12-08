import type { Map, Popup, PopupOptions } from "maplibre-gl";

export function fitPopupInsideMap(
  popup: Popup,
  map: Map,
  maxWidth = 300,
  track?: number[][][],
): void {
  const canvas = map.getContainer();
  popup.setMaxWidth(`${Math.min(maxWidth, canvas.clientWidth - 24)}px`);
  const element = popup.getElement();
  const content = element.querySelector<HTMLElement>(
    ".maplibregl-popup-content",
  );
  if (content) {
    content.style.maxHeight = `${Math.max(80, canvas.clientHeight - 32)}px`;
    content.style.overflowY = "auto";
  }
  const view = canvas.getBoundingClientRect();
  if (track?.length) {
    const lines = track.map((line) =>
      line.map(([lon, lat]) => map.project([lon, lat])),
    );
    const location = popup.getLngLat();
    const anchors: PopupOptions["anchor"][] = [
      "top",
      "left",
      "right",
      "bottom",
      "top-left",
      "top-right",
      "bottom-left",
      "bottom-right",
    ];
    let bestAnchor = anchors[0];
    let bestScore = Infinity;
    for (const anchor of anchors) {
      popup.options.anchor = anchor;
      popup.setLngLat(location);
      const box = element.getBoundingClientRect();
      const left = box.left - view.left;
      const right = box.right - view.left;
      const top = box.top - view.top;
      const bottom = box.bottom - view.top;
      const spill =
        Math.max(0, 8 - left, right - view.width + 8) +
        Math.max(0, 8 - top, bottom - view.height + 8);
      let covered = 0;
      for (const line of lines) {
        for (let i = 1; i < line.length; i++) {
          const start = line[i - 1];
          const end = line[i];
          covered += segmentLengthInBox(start, end, left, top, right, bottom);
        }
      }
      // Prefer placements that need little or no camera movement.
      const score = covered + spill * 2;
      if (score < bestScore) {
        bestScore = score;
        bestAnchor = anchor;
      }
    }
    popup.options.anchor = bestAnchor;
    popup.setLngLat(location);
  }
  const box = element.getBoundingClientRect();
  const dx =
    Math.max(0, box.right - view.right + 8) +
    Math.min(0, box.left - view.left - 8);
  const dy =
    Math.max(0, box.bottom - view.bottom + 8) +
    Math.min(0, box.top - view.top - 8);
  if (dx || dy) map.panBy([dx, dy], { duration: 0 });
}

// Clip the projected segment to the popup rectangle and measure the covered length.
function segmentLengthInBox(
  start: { x: number; y: number },
  end: { x: number; y: number },
  left: number,
  top: number,
  right: number,
  bottom: number,
): number {
  const dx = end.x - start.x;
  const dy = end.y - start.y;
  let enter = 0;
  let exit = 1;
  for (const [position, delta, min, max] of [
    [start.x, dx, left, right],
    [start.y, dy, top, bottom],
  ]) {
    if (delta === 0) {
      if (position < min || position > max) return 0;
      continue;
    }
    const a = (min - position) / delta;
    const b = (max - position) / delta;
    enter = Math.max(enter, Math.min(a, b));
    exit = Math.min(exit, Math.max(a, b));
    if (enter >= exit) return 0;
  }
  return (exit - enter) * Math.hypot(dx, dy);
}
