import { useState } from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { DobInput } from "./DobInput";
import { canonicalDob, displayDob, dobError, isDobField, parseManualDob } from "@/shared/dob";
import { applicationDobErrors, validateField } from "./fieldValidation";
import type { FormDefinition, FormField } from "@/features/customer/api";
import { ProductSchemaForm } from "./ProductSchemaForm";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

afterEach(cleanup);
function Harness({ required = false } = {}) {
  const [value, setValue] = useState("2004-05-29");
  return <><DobInput aria-label="Date of Birth" required={required} value={value} onChange={e => setValue(e.target.value)} /><output data-testid="value">{value}</output></>;
}
describe("DOB", () => {
  it.each(["29-05-2004", "29/05/2004", "29-02-2024"])("accepts and normalizes %s", text => {
    render(<Harness />);
    fireEvent.change(screen.getByLabelText("Date of Birth"), { target: { value: text } });
    expect(screen.getByLabelText("Date of Birth")).toHaveValue(text.replaceAll("/", "-"));
    expect(screen.getByTestId("value")).toHaveTextContent(parseManualDob(text)!);
  });
  it.each(["29-02-2023", "31-04-2000", "01-13-2000", "2000-01-01", "01.01.2000", "01/01-2000", "1-01-2000", "01-01-2999"])("blocks invalid manual input %s, even when optional", text => {
    render(<Harness />);
    const input = screen.getByLabelText("Date of Birth");
    fireEvent.change(input, { target: { value: text } });
    expect(input).toHaveValue(text);
    expect(input).toBeInvalid();
    expect(screen.getByTestId("value").textContent).toMatch(/^Invalid DOB:/);
    expect(dobError(screen.getByTestId("value").textContent)).toBeTruthy();
  });
  it("loads a canonical date without emitting changes and preserves it on calendar cancellation", () => {
    render(<Harness />);
    expect(screen.getByLabelText("Date of Birth")).toHaveValue("29-05-2004");
    const calendar = screen.getByLabelText("Choose Date of Birth");
    expect(calendar).toHaveValue("2004-05-29");
    fireEvent.change(calendar, { target: { value: "" } });
    expect(screen.getByTestId("value")).toHaveTextContent("2004-05-29");
    fireEvent.change(calendar, { target: { value: "2000-01-01" } });
    expect(screen.getByLabelText("Date of Birth")).toHaveValue("01-01-2000");
    expect(screen.getByTestId("value")).toHaveTextContent("2000-01-01");
    fireEvent.change(calendar, { target: { value: "2999-01-01" } });
    expect(screen.getByLabelText("Date of Birth")).toBeInvalid();
  });
  it.each([false, true])("preserves required=%s", required => {
    render(<Harness required={required} />);
    fireEvent.change(screen.getByLabelText("Date of Birth"), { target: { value: "" } });
    expect((screen.getByLabelText("Date of Birth") as HTMLInputElement).checkValidity()).toBe(!required);
    const field = { key: "dob", label: "Date of Birth", required, field_type: "date" } as FormField;
    expect(Boolean(validateField(field, ""))).toBe(required);
  });
  it("handles century leap years and date-only round trips without timestamps", () => {
    expect(parseManualDob("29-02-1900")).toBeNull();
    expect(parseManualDob("29/02/2000")).toBe("2000-02-29");
    expect(canonicalDob("2004-05-29T00:00:00Z")).toBeNull();
    expect(parseManualDob(displayDob("2004-05-29"))).toBe("2004-05-29");
  });
  it("validates DOB aliases and repeatable sections while allowing incomplete drafts", () => {
    expect(isDobField({key:"applicant_date",label:"Applicant DOB"})).toBe(true);
    const field = {key:"dob",label:"Date of Birth",required:true,field_type:"date"} as FormField;
    const schema = {fields:[field],repeatable_groups:[{key:"applicants",fields:[field]}]} as FormDefinition;
    expect(applicationDobErrors(schema, {})).toEqual({});
    expect(applicationDobErrors(schema, {applicants:[{dob:"Invalid DOB: 2000-01-01"}]})).toHaveProperty("applicants.0.dob");
    expect(applicationDobErrors(schema, {dob:"2000-01-01",applicants:[{dob:"2024-02-29"}]})).toEqual({});
  });
  it("keeps DOB text and calendar read-only in submitted application views", () => {
    const field = {key:"dob",label:"Date of Birth",required:true,field_type:"date"} as FormField;
    render(<QueryClientProvider client={new QueryClient()}><ProductSchemaForm fields={[field]} values={{dob:"2004-05-29"}} disabled onChange={() => { throw new Error("Read-only field changed"); }} /></QueryClientProvider>);
    expect(screen.getByPlaceholderText("DD-MM-YYYY or DD/MM/YYYY")).toHaveAttribute("readonly");
    expect(screen.getByLabelText("Choose Date of Birth")).toBeDisabled();
  });
});
