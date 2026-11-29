import { expect, test } from "vitest";
import { compactSearchParams, searchPath } from "./search-url";

test("default search is the root URL", () => {
  expect(
    searchPath(
      new URLSearchParams({
        location: "bilbao",
        radius: "50",
        page: "1",
        circular_only: "false",
        public_transport_only: "false",
        sort: "proximity",
        order: "asc",
      }),
    ),
  ).toBe("/");
});
test("preserves non-default sort, direction, filters, pagination and coordinates", () => {
  const params = new URLSearchParams({
    origin: "map",
    latitude: "43.2",
    longitude: "-2.9",
    radius: "6",
    page: "2",
    sort: "ascent",
    order: "desc",
    circular_only: "true",
    public_transport_only: "true",
  });
  expect(compactSearchParams(params).toString()).toBe(params.toString());
  expect(searchPath(params)).toBe("/?" + params);
});
test("sort direction can override the default field independently", () => {
  expect(searchPath(new URLSearchParams("sort=proximity&order=desc"))).toBe(
    "/?order=desc",
  );
  expect(searchPath(new URLSearchParams("sort=distance&order=asc"))).toBe(
    "/?sort=distance",
  );
});
