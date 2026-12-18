import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { apiRequest } from "@/shared/api/client";
import { CustomerBulkAssignment } from "./CustomerBulkAssignment";

vi.mock("@/shared/api/client", () => ({ apiRequest: vi.fn() }));
beforeEach(() => vi.clearAllMocks());
it("requires preview and explicit confirmation, preserves versions and reports partial outcomes", async () => {
  const changed = vi.fn();
  vi.mocked(apiRequest).mockResolvedValueOnce({ results: [{ customer_id: "one", name: "First", assignment_version: 4, status: "ready" }, { customer_id: "two", status: "blocked", reason: "Employee lacks product access" }] }).mockResolvedValueOnce({ results: [{ customer_id: "one", status: "assigned" }] });
  render(<CustomerBulkAssignment customerIds={["one", "two"]} employees={[{ id: "employee", name: "Eligible Employee" }]} onClose={vi.fn()} onChanged={changed} />);
  expect(screen.queryByRole("button", { name: /Confirm assignment/ })).not.toBeInTheDocument();
  await userEvent.selectOptions(screen.getByLabelText("Employee"), "employee");
  await userEvent.click(screen.getByRole("button", { name: "Preview assignments" }));
  expect(await screen.findByText(/Employee lacks product access/)).toBeVisible();
  expect(changed).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "Confirm assignment (1)" }));
  await waitFor(() => expect(changed).toHaveBeenCalledOnce());
  expect(JSON.parse(vi.mocked(apiRequest).mock.calls[1][1]!.body as string)).toEqual({ employee_id: "employee", customers: [{ customer_id: "one", assignment_version: 4 }], confirm: true });
  expect(screen.getByText("assigned")).toBeVisible();
  expect(screen.getByText(/Employee lacks product access/)).toBeVisible();
});
