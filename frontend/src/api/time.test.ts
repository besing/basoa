import { test, expect } from "vitest";
import { localHour } from "./time";
test("hourly forecast follows route timezone across midnight", () => {
  expect(localHour("2026-11-25T00:00:00Z", "Atlantic/Canary")).toContain(
    "00:00",
  );
  expect(localHour("2026-11-25T00:00:00Z", "Europe/Madrid")).toContain("01:00");
});
