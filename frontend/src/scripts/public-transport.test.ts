import { describe, expect, it } from "vitest";
import {
  transportLabel,
  transportStatus,
  transportWebsites,
} from "./public-transport";

describe("public transport presentation", () => {
  it("distinguishes scheduled evidence from unverified proximity", () => {
    const base = {
      stop_count: 2,
      modes: ["bus"],
      nearest_distance_m: 420,
      near_trailhead: false,
    };
    expect(transportLabel({ ...base, service_verification: "scheduled" })).toBe(
      "Bus · 420 m from trail",
    );
    expect(
      transportLabel({ ...base, service_verification: "unverified" }),
    ).toContain("service unverified");
  });
  it("explains missing and partial transport snapshots", () => {
    expect(transportStatus(undefined)).toContain("not been loaded");
    expect(transportStatus({ status: "outdated" })).toContain(
      "needs refreshing",
    );
    expect(
      transportStatus({
        status: "partial",
        service_verification: "scheduled",
        checked_at: "2026-11-29T12:00:00Z",
      }),
    ).toContain("Coverage is partial.");
    expect(
      transportStatus({ status: "loaded", service_verification: "scheduled" }),
    ).toContain("previous or next 28 days");
  });
});

describe("transport websites", () => {
  it("only includes safe web resources and deduplicates them", () => {
    expect(
      transportWebsites({
        websites: [
          { url: "https://bus.example", operator: "Bus" },
          { url: "https://bus.example/", operator: "Bus" },
          { url: "javascript:alert(1)" },
          { url: "https://user:password@bus.example/" },
          { url: "broken" },
        ],
      }),
    ).toEqual([{ url: "https://bus.example/", operator: "Bus" }]);
    expect(transportWebsites(undefined)).toEqual([]);
  });
});
