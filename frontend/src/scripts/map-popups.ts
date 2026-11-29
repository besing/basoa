import type { Map, Popup } from "maplibre-gl";

export function fitPopupInsideMap(popup: Popup, map: Map): void {
  const canvas = map.getContainer();
  popup.setMaxWidth(`${Math.min(300, canvas.clientWidth - 24)}px`);
  const element = popup.getElement();
  const content = element.querySelector<HTMLElement>(
    ".maplibregl-popup-content",
  );
  if (content) {
    content.style.maxHeight = `${Math.max(80, canvas.clientHeight - 32)}px`;
    content.style.overflowY = "auto";
  }
  const box = element.getBoundingClientRect();
  const view = canvas.getBoundingClientRect();
  const dx =
    Math.max(0, box.right - view.right + 8) +
    Math.min(0, box.left - view.left - 8);
  const dy =
    Math.max(0, box.bottom - view.bottom + 8) +
    Math.min(0, box.top - view.top - 8);
  if (dx || dy) map.panBy([dx, dy], { duration: 0 });
}
