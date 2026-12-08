// Small shared, original SVG icon set. Extend this registry as the app grows.
const paths: Record<string, string> = {
  circular:
    '<path d="M6 17C2 15 3 8 7 5c4-3 10-1 12 3 3 5-1 12-7 12H9"/><circle cx="7" cy="18" r="2"/>',
  network: '<path d="M12 20v-8m0 0L5 5m7 7 7-7"/>',
  linear:
    '<circle cx="5" cy="19" r="2"/><circle cx="19" cy="5" r="2"/><path d="m7 17 10-10"/>',
  location:
    '<circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3"/>',
  unknown:
    '<path d="M9 8a3 3 0 0 1 6 0c0 2-3 2-3 5M12 17v1"/><circle cx="12" cy="12" r="10"/>',
};
export function locationIcon(): string {
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true">${paths.location}</svg>`;
}
export function shapeLabel(shape: string): string {
  if (shape === "network") return "Trail network";
  return shape === "circular"
    ? "Circular route"
    : shape === "linear"
      ? "Linear route"
      : "Route shape unknown";
}
export function shapeIcon(shape: string): string {
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[shape] || paths.unknown}</svg>`;
}
export function createShapeBadge(shape: string): HTMLElement {
  const badge = document.createElement("span");
  badge.className = "route-shape-icon";
  badge.title = shapeLabel(shape);
  badge.setAttribute("role", "img");
  badge.setAttribute("aria-label", shapeLabel(shape));
  badge.innerHTML = shapeIcon(shape);
  return badge;
}
export function routeShapeBadge(shape: string): string {
  if (!["circular", "linear", "network"].includes(shape)) return "";
  const label = shape === "network" ? "Trail network" : shape === "circular" ? "Circular" : "Linear";
  return `<span class="route-shape-badge">${shapeIcon(shape)} ${label}</span>`;
}

export const routeColors: Record<string, string> = {
  GR: "#cf3e42",
  PR: "#e2b526",
  SL: "#268650",
  CN: "#176aa5",
  VV: "#a64f12",
  CS: "#7542a1",
  CD: "#a42c66",
  CG: "#137c76",
  PN: "#526820",
  Other: "#8854bd",
};
export function routeColor(category: string): string {
  return routeColors[category] || routeColors.Other;
}

export const networkLabels: Record<string, string> = {
  CN: "Camino Natural",
  VV: "Vía Verde",
  CS: "Camino de Santiago",
  CD: "Camino del Cid",
  CG: "Caminos a Guadalupe",
  PN: "Parque Nacional",
};

export function createNetworkBadge(category: string): HTMLSpanElement {
  const badge = document.createElement("span");
  badge.className = "route-code";
  badge.dataset.category = category;
  badge.style.backgroundColor = routeColor(category);
  badge.textContent = networkLabels[category];
  return badge;
}
