import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { apiRequest } from "@/shared/api/client";
import { MultiProductRules } from "./MultiProductRules";

vi.mock("@/shared/api/client", () => ({ apiRequest: vi.fn() }));
beforeEach(() => { vi.clearAllMocks(); vi.mocked(apiRequest).mockImplementation(async path => path.startsWith("/loan-products") ? [{ id: "personal", name: "Personal Loan" }, { id: "business", name: "Business Loan" }] : path.startsWith("/referral-partners?") ? [{ id: "partner", full_name: "Synthetic Partner" }] : []); });

it("publishes independent product terms with the preselected Partner only after review", async () => {
  const saved = vi.fn();
  render(<MultiProductRules partnerId="partner" onClose={vi.fn()} onSaved={saved} />);
  await screen.findByLabelText("Personal Loan");
  expect(screen.getByLabelText("Partner")).toHaveValue("partner");
  fireEvent.change(screen.getByLabelText("Rule name"), { target: { value: "Independent contracts" } });
  await userEvent.click(screen.getByLabelText("Personal Loan"));
  await userEvent.click(screen.getByLabelText("Business Loan"));
  const personal = within(screen.getByRole("group", { name: "Personal Loan" }));
  const business = within(screen.getByRole("group", { name: "Business Loan" }));
  fireEvent.change(personal.getByLabelText("Rate / Amount"), { target: { value: "1" } });
  fireEvent.change(business.getByLabelText("Rate / Amount"), { target: { value: "2" } });
  await userEvent.selectOptions(business.getByLabelText("Calculation Basis"), "approved_amount");
  for (const product of [personal, business]) fireEvent.change(product.getByLabelText("Effective From"), { target: { value: "2026-12-18T10:00" } });
  fireEvent.change(screen.getByLabelText("Terms and Conditions"), { target: { value: "Independent product contracts" } });
  await userEvent.click(screen.getByRole("button", { name: "Review contracts" }));
  expect(apiRequest).not.toHaveBeenCalledWith(expect.stringContaining("/batch"), expect.anything());
  await userEvent.click(screen.getByRole("button", { name: "Confirm and Publish" }));
  await waitFor(() => expect(saved).toHaveBeenCalledOnce());
  const call = vi.mocked(apiRequest).mock.calls.find(([path]) => path.endsWith("/batch"))!;
  const body = JSON.parse(call[1]!.body as string);
  expect(body.rules).toHaveLength(2);
  expect(body.rules[0]).toMatchObject({ product_id: "personal", partner_id: "partner", rate_or_amount: "1", amount_basis: "disbursed_amount" });
  expect(body.rules[1]).toMatchObject({ product_id: "business", partner_id: "partner", rate_or_amount: "2", amount_basis: "approved_amount" });
  expect(body.rules[0].request_key).not.toEqual(body.rules[1].request_key);
});
