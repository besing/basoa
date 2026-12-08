export const routeFilters = [
  {
    metric: "distance_km",
    label: "Trail distance",
    unit: "km",
    step: 1,
    ceiling: 200,
  },
  {
    metric: "ascent_m",
    label: "Total ascent",
    unit: "m",
    step: 10,
    ceiling: 2000,
  },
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

export function applyRouteSliders(
  source: URLSearchParams,
  target: URLSearchParams,
) {
  for (const { metric, ceiling } of routeFilters) {
    const value = source.get(`limit_${metric}`);
    const lower = source.get(`lower_${metric}`);
    if (lower !== null) {
      target.delete(`min_${metric}`);
      if (Number(lower) > 0 && Number(lower) <= ceiling)
        target.set(`min_${metric}`, lower);
    }
    if (value === null) continue;
    target.delete(`max_${metric}`);
    if (value !== "" && Number(value) >= 0 && Number(value) <= ceiling)
      target.set(`max_${metric}`, value);
  }
}

export function routeSliderLabel(value: number, ceiling: number, unit: string) {
  return value > ceiling ? `> ${ceiling} ${unit}` : `${value} ${unit}`;
}
