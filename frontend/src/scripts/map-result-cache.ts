// One bounded result set per page; short lifetime also covers catalogue imports.
export function mapMembershipKey(query: URLSearchParams, now = new Date()) {
  const params = new URLSearchParams(query);
  for (const key of ["page", "sort", "order", "include"]) params.delete(key);
  params.sort();
  return `${now.toLocaleDateString("en-CA", { timeZone: "Europe/Madrid" })}:${params}`;
}

export function createMapResultCache() {
  let cached: { key: string; records: any[]; expires: number } | undefined;
  return {
    get(query: URLSearchParams) {
      if (
        cached &&
        cached.key === mapMembershipKey(query) &&
        Date.now() < cached.expires
      )
        return cached.records;
      return undefined;
    },
    set(query: URLSearchParams, records: any[]) {
      cached = undefined;
      if (
        new TextEncoder().encode(JSON.stringify(records)).byteLength <=
        8 * 1024 * 1024
      )
        cached = {
          key: mapMembershipKey(query),
          records,
          expires: Date.now() + 300_000,
        };
    },
  };
}
