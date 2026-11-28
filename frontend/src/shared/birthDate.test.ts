import { expect, it } from "vitest";
import { birthDateError, displayBirthDate } from "./birthDate";

it("round trips an existing calendar day and validates leap days", () => {
  expect(displayBirthDate("2004-05-29")).toBe("29-05-2004");
  expect(birthDateError("2000-02-29")).toBeNull();
  for (const value of ["1900-02-29", "2024-04-31", "9999-01-01", "02/03/2004"]) {
    expect(birthDateError(value)).toBeTruthy();
  }
});
