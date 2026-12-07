import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { ApiError } from "@/shared/api/client";
import { PartnerKycAdminPage } from "./PartnerKycAdminPage";

const api = vi.hoisted(() => ({ defaults: vi.fn(), get: vi.fn(), publish: vi.fn() }));
vi.mock("../kycApi", async original => ({ ...await original<typeof import("../kycApi")>(), getKycDefaults: api.defaults, getKycForm: api.get, publishKycForm: api.publish }));
const form = { id: "form-1", form_version: 1, fields: [], agreement_required: false, agreement_ids: [], aadhaar_format: "either", retention_days: 365, retention_policy: "Synthetic private retention policy", retention_policy_approved: true };
beforeEach(() => {
  vi.clearAllMocks(); api.defaults.mockResolvedValue(form); api.get.mockResolvedValue(form);
  api.publish.mockResolvedValue({ ...form, id: "form-2", form_version: 2 });
});
it("blocks repeated clicks and gives sequential publishes different request keys", async () => {
  let finish!: (value: unknown) => void;
  api.publish.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  render(<MemoryRouter initialEntries={["/referral-partners/kyc/configuration"]}><PartnerKycAdminPage /></MemoryRouter>);
  const button = await screen.findByRole("button", { name: "Publish New Form Version" });
  fireEvent.click(button); fireEvent.click(button);
  expect(api.publish).toHaveBeenCalledTimes(1);
  expect(button).toBeDisabled();
  const key = api.publish.mock.calls[0][1];
  finish({ ...form, id: "form-2", form_version: 2 });
  expect(await screen.findByText("KYC form version 2 published.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Publish New Form Version" }));
  await waitFor(() => expect(api.publish).toHaveBeenCalledTimes(2));
  expect(api.publish.mock.calls[1][1]).not.toBe(key);
  expect(api.publish.mock.calls[1][0].id).toBe("form-2");
});
it("reuses a key only for an unchanged request after an uncertain response", async () => {
  api.publish.mockRejectedValueOnce(new ApiError("network_error", "Connection lost."));
  render(<MemoryRouter initialEntries={["/referral-partners/kyc/configuration"]}><PartnerKycAdminPage /></MemoryRouter>);
  fireEvent.click(await screen.findByRole("button", { name: "Publish New Form Version" }));
  expect(await screen.findByText(/Unable to connect/)).toBeVisible();
  const key = api.publish.mock.calls[0][1];
  fireEvent.click(screen.getByRole("button", { name: "Publish New Form Version" }));
  await waitFor(() => expect(api.publish).toHaveBeenCalledTimes(2));
  expect(api.publish.mock.calls[1][1]).toBe(key);
});
it("offers an explicit recovery after a real edit conflict", async () => {
  api.publish.mockRejectedValueOnce(new ApiError("conflict", "A newer KYC configuration was published."));
  render(<MemoryRouter initialEntries={["/referral-partners/kyc/configuration"]}><PartnerKycAdminPage /></MemoryRouter>);
  fireEvent.click(await screen.findByRole("button", { name: "Publish New Form Version" }));
  expect(await screen.findByRole("button", { name: "Load Current Configuration (replaces unsaved edits)" })).toBeEnabled();
});
