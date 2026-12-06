import { describe, expect, it } from "vitest";
import { eligibilityPreview } from "./topupDates";
describe("top-up date preview",()=>{
  it.each([["3","2027-03-10"],["4","2027-04-10"],["6","2027-06-10"],["12","2027-12-10"]])("calculates %s months",(months,date)=>expect(eligibilityPreview("2026-12-10",months)).toBe(date));
  it("clamps month end",()=>expect(eligibilityPreview("2026-10-31","4")).toBe("2027-02-28"));
});
