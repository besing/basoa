export const routeFilters = [
  { metric: "distance_km", label: "Trail distance", unit: "km", step: "0.001" },
  { metric: "ascent_m", label: "Total ascent", unit: "m", step: "1" },
] as const;

export const routeFilterKeys = routeFilters.flatMap(({ metric }) => [
  `min_${metric}`,
  `max_${metric}`,
]);

export function copyRouteFilters(
  source: URLSearchParams,
  target: URLSearchParams,
) {
  for (const key of routeFilterKeys) {
    const value = source.get(key);
    if (value) target.set(key, value);
  }
}
