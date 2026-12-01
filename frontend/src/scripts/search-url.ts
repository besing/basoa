export const DEFAULT_RADIUS_KM = 30;

const defaults: Record<string, string> = {
  location: "bilbao",
  radius: String(DEFAULT_RADIUS_KM),
  page: "1",
  circular_only: "false",
  public_transport_only: "false",
  sort: "proximity",
  order: "asc",
};

export function compactSearchParams(params: URLSearchParams): URLSearchParams {
  const compact = new URLSearchParams(params);
  for (const [key, value] of Object.entries(defaults)) {
    if (compact.get(key) === value) compact.delete(key);
  }
  return compact;
}

export function searchPath(params: URLSearchParams): string {
  const query = compactSearchParams(params).toString();
  return query ? `/?${query}` : "/";
}
