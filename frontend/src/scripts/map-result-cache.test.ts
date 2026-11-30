import { afterEach, describe, expect, it, vi } from "vitest";
import { createMapResultCache, mapMembershipKey } from "./map-result-cache";

afterEach(() => vi.useRealTimers());
describe("map geometry reuse", () => {
  it("ignores sorting and pagination but retains membership filters", () => {
    const a = new URLSearchParams("lat=43&lon=-2&page=1&include=map&sort=name");
    const b = new URLSearchParams("sort=ascent&lon=-2&lat=43&page=2");
    expect(mapMembershipKey(a)).toBe(mapMembershipKey(b));
    b.set("circular_only", "true");
    expect(mapMembershipKey(a)).not.toBe(mapMembershipKey(b));
  });
  it("expires across the Madrid day boundary and after five minutes", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-30T22:59:59Z"));
    const cache = createMapResultCache();
    const query = new URLSearchParams("lat=43&lon=-2");
    cache.set(query, [{ id: 1 }]);
    expect(cache.get(query)).toEqual([{ id: 1 }]);
    vi.advanceTimersByTime(2000);
    expect(cache.get(query)).toBeUndefined();
    cache.set(query, [{ id: 2 }]);
    vi.advanceTimersByTime(300001);
    expect(cache.get(query)).toBeUndefined();
  });
  it("does not retain oversized geometry sets", () => {
    const cache = createMapResultCache();
    const query = new URLSearchParams();
    cache.set(query, [{ geometry: "x".repeat(8 * 1024 * 1024) }]);
    expect(cache.get(query)).toBeUndefined();
  });
});
