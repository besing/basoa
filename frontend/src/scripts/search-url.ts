export const DEFAULT_RADIUS_KM = 30;

export const WHOLE_COUNTRY = 201;
export const SPAIN = { label: "Spain", country: true } as const;
export const MADRID = {
  source: "madrid",
  label: "Madrid",
  latitude: 40.4168,
  longitude: -3.7038,
} as const;

export function isCountrySearch(params: URLSearchParams) {
  return (
    params.get("radius") === String(WHOLE_COUNTRY) ||
    !["radius", "location", "origin"].some((key) => params.has(key))
  );
}

const defaults: Record<string, string> = {
  page: "1",
  circular_only: "false",
  public_transport_only: "false",
  order: "asc",
};

export function compactSearchParams(params: URLSearchParams): URLSearchParams {
  const compact = new URLSearchParams(params);
  const country = isCountrySearch(compact);
  if (country) {
    for (const key of ["radius", "location", "origin", "latitude", "longitude"])
      compact.delete(key);
  } else if (
    compact.get("radius") === String(DEFAULT_RADIUS_KM) &&
    (compact.has("origin") || compact.has("location"))
  )
    compact.delete("radius");
  if (compact.get("sort") === (country ? "name" : "proximity"))
    compact.delete("sort");
  for (const [key, value] of Object.entries(defaults)) {
    if (compact.get(key) === value) compact.delete(key);
  }
  return compact;
}

export function searchPath(params: URLSearchParams): string {
  const query = compactSearchParams(params).toString();
  return query ? `/?${query}` : "/";
}
