import { expect, it } from "vitest";
import { reeligibleDate } from "./reeligibleDates";

it.each([
  [2026, 11, 24, ["2027-03-24", "2027-06-22", "2027-09-20", "2027-12-24"]],
  [2027, 0, 10, ["2027-04-10", "2027-07-09", "2027-10-07", "2028-01-10"]],
  [2023, 11, 1, ["2024-02-29", "2024-05-29", "2024-08-27", "2024-11-30"]],
] as const)("uses local calendar days from %s/%s/%s", (year, month, day, expected) => {
  const today = new Date(year, month, day, 23, 59);
  expect(["3", "6", "9", "12"].map(period => reeligibleDate(period, today))).toEqual(expected);
  expect(reeligibleDate("no", today)).toBe("");
  expect(reeligibleDate("custom", today)).toBe("");
});
