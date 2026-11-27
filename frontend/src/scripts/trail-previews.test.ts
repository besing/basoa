import { describe, expect, it } from "vitest";
import { previewMarkup } from "./trail-previews";

describe("route preview projection", () => {
  it("keeps disconnected recorded sections separate and places a start marker", () => {
    const markup = previewMarkup({
      type: "MultiLineString",
      coordinates: [
        [
          [-3, 43],
          [-2.99, 43.01],
        ],
        [
          [-2.98, 43.02],
          [-2.97, 43.03],
        ],
      ],
    });
    expect(markup.match(/<path /g)).toHaveLength(2);
    expect(markup.match(/d="M/g)).toHaveLength(2);
    expect(markup).toContain("<circle cx=");
    expect(markup).not.toMatch(/NaN|Infinity/);
  });
  it("bounds long tracks to a compact path while retaining the final point", () => {
    const line = Array.from({ length: 10000 }, (_, i) => [-3 + i / 100000, 43]);
    const markup = previewMarkup({
      type: "MultiLineString",
      coordinates: [line],
    });
    expect((markup.match(/L/g) || []).length).toBeLessThanOrEqual(120);
    expect(markup).toContain("L112.00,40.00");
  });
  it("handles missing, empty and invalid coordinates without inventing a route", () => {
    expect(previewMarkup()).toBe("");
    expect(previewMarkup({ type: "MultiLineString", coordinates: [] })).toBe(
      "",
    );
    expect(
      previewMarkup({
        type: "MultiLineString",
        coordinates: [
          [
            [NaN, 43],
            [Infinity, 43],
          ],
        ],
      }),
    ).toBe("");
    expect(
      previewMarkup({
        type: "MultiLineString",
        coordinates: [
          [
            [-3, 43],
            [-3, 43],
          ],
        ],
      }),
    ).not.toMatch(/NaN|Infinity/);
  });
});
