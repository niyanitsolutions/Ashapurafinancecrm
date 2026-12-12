import { render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { CommentHistory } from "./CommentHistory";
import { EmployeeNameField } from "./EmployeeNameField";
it("orders original comment text oldest first with stable ties, author and timestamp", () => {
  render(<CommentHistory record={{ id: "dummy", history: [
    { at: "2026-12-12T08:00:00Z", actor_id: "account-new", before: { remarks: "First" }, after: { remarks: "Latest <&>\nsecond line" } },
    { at: "2026-12-11T08:00:00Z", actor_id: "account-old", after: { remarks: "First" } },
    { at: "2026-12-12T09:00:00Z", before: { remarks: "Latest <&>\nsecond line" }, after: { remarks: "Latest <&>\nsecond line" } },
  ] }} />);
  const comments = screen.getAllByRole("listitem");
  expect(comments).toHaveLength(2);
  expect(comments[0]).toHaveTextContent("First");
  expect(comments[0]).toHaveTextContent("account-old");
  expect(comments[1]).toHaveTextContent("Latest <&>");
  expect(comments[1]).toHaveTextContent("account-new");
  expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
});
it("handles empty and undated historical comments without inventing dates", () => {
  const view=render(<CommentHistory />); expect(screen.getByText("No comments yet.")).toBeVisible();
  view.rerender(<CommentHistory record={{ id:"old",remarks:"Historical text" }} />);
  expect(screen.getByText("Date not recorded")).toBeVisible();
  expect(screen.getByText("Historical text")).toBeVisible();
});
it("uses separate non-credential field identities for filter and edit controls", () => {
  render(<><section aria-label="filter"><EmployeeNameField value="Filter" onChange={()=>{}} options={[]} /></section><form aria-label="edit" autoComplete="off"><EmployeeNameField value="Anand" disabled onChange={()=>{}} options={[]} /></form></>);
  const filter=within(screen.getByRole("region",{name:"filter"})).getByLabelText("Employee name");
  const edit=within(screen.getByRole("form",{name:"edit"})).getByLabelText("Employee name");
  expect(filter.id).not.toBe(edit.id);
  expect(edit).toHaveValue("Anand"); expect(edit).toBeDisabled();
  expect(edit).toHaveAttribute("name","daily_record_employee_label");
  expect(edit).toHaveAttribute("autocomplete","off");
});
