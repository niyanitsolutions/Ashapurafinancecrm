import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { EmployeeDobField } from "./components/EmployeeDobField";
import { simpleCreateEmployeeSchema, updateEmployeeSchema } from "./validation";
import { employeeDobSchema, normalizeEmployeeDob } from "./dob";

describe("employee DOB", () => {
  it.each(["01-01-2000", "01/01/2000", "2000-01-01", "2000-01-01T00:00:00Z"])("normalizes %s without a timezone conversion", value => {
    expect(employeeDobSchema.parse(value)).toBe("2000-01-01");
  });
  it.each(["31/02/2000", "29/02/1900", "29/02/2001", "00/01/2000", "01/13/2000", "12/31/2000", "01-01/2000", "01/01/0000", "01/01/9999"])("rejects %s", value => {
    expect(employeeDobSchema.safeParse(value).success).toBe(false);
  });
  it.each(["29/02/2000", "29-02-2024"])("accepts leap day %s", value => {
    expect(employeeDobSchema.safeParse(value).success).toBe(true);
  });
  it("keeps empty dates optional and uses Indian day/month order", () => {
    expect(employeeDobSchema.parse("")).toBeUndefined();
    expect(employeeDobSchema.parse(undefined)).toBeUndefined();
    expect(normalizeEmployeeDob("02/03/2000")).toBe("2000-03-02");
    expect(updateEmployeeSchema.parse({ first_name: "Jane", date_of_birth: "" }).date_of_birth).toBeUndefined();
    expect(updateEmployeeSchema.parse({ first_name: "Jane", date_of_birth: "2000-01-01" }).date_of_birth).toBe("2000-01-01");
  });
  it("compares future dates using the Indian calendar day", () => {
    vi.useFakeTimers();
    try {
      vi.setSystemTime(new Date("2026-12-06T20:00:00Z"));
      expect(employeeDobSchema.parse("07/12/2026")).toBe("2026-12-07");
      expect(employeeDobSchema.safeParse("08/12/2026").success).toBe(false);
    } finally {
      vi.useRealTimers();
    }
  });
  it.each([simpleCreateEmployeeSchema.pick({ date_of_birth: true }), updateEmployeeSchema.pick({ date_of_birth: true })])("submits manual and calendar input through the form resolver", async schema => {
    const save = vi.fn();
    function Form() {
      const { control, handleSubmit, formState: { errors } } = useForm({ resolver: zodResolver(schema), defaultValues: { date_of_birth: "2000-01-01" } });
      return <form onSubmit={handleSubmit(save)}><Controller name="date_of_birth" control={control} render={({ field }) => <EmployeeDobField {...field} error={errors.date_of_birth?.message} />} /><button>Save</button></form>;
    }
    const { findByText } = render(<Form />);
    expect(screen.getByLabelText("Date of birth")).toHaveValue("01/01/2000");
    fireEvent.click(screen.getByText("Save"));
    await vi.waitFor(() => expect(save).toHaveBeenLastCalledWith({ date_of_birth: "2000-01-01" }, expect.anything()));
    for (const text of ["02-03-2000", "02/03/2000"]) {
      fireEvent.change(screen.getByLabelText("Date of birth"), { target: { value: text } });
      fireEvent.click(screen.getByText("Save"));
      await vi.waitFor(() => expect(save).toHaveBeenLastCalledWith({ date_of_birth: "2000-03-02" }, expect.anything()));
    }
    fireEvent.change(screen.getByLabelText("Choose date of birth"), { target: { value: "2000-01-01" } });
    fireEvent.click(screen.getByText("Save"));
    await vi.waitFor(() => expect(save).toHaveBeenLastCalledWith({ date_of_birth: "2000-01-01" }, expect.anything()));
    fireEvent.change(screen.getByLabelText("Date of birth"), { target: { value: "31/02/2000" } });
    fireEvent.click(screen.getByText("Save"));
    expect(await findByText(/Enter a valid date of birth/)).toBeVisible();
  });
});
