import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { SecureLinkLandingPage } from "./SecureLinkLandingPage";
const mocks = vi.hoisted(() => ({ role: "customer", token: "dummy-token", resolve: vi.fn(), claim: vi.fn() }));
vi.mock("@/features/auth/useAuth", () => ({ useAuth: () => ({ accessToken: mocks.token, role: mocks.role, isBootstrapping: false }) }));
vi.mock("@/features/customer/api", () => ({ resolveSecureLink: mocks.resolve, claimSecureLink: mocks.claim, getOwnCustomerProfile: vi.fn() }));
function mount() { return render(<MemoryRouter initialEntries={["/apply/STALE"]}><Routes><Route path="/apply/:secureCode" element={<SecureLinkLandingPage />} /><Route path="/portal/applications/new" element={<h1>Choose a loan product</h1>} /></Routes></MemoryRouter>); }
beforeEach(() => { mocks.role = "customer"; mocks.token = "dummy-token"; vi.clearAllMocks(); });
it.each(["expired", "disabled", "not_found"])("offers an independent new flow for an authenticated customer with a %s link", async link_status => {
  mocks.resolve.mockResolvedValue({ link_status }); mount();
  fireEvent.click(await screen.findByRole("button", { name: "Start a new application" }));
  expect(await screen.findByRole("heading", { name: "Choose a loan product" })).toBeVisible();
  expect(mocks.claim).not.toHaveBeenCalled();
});
it.each(["owner", "employee", "referral_partner"])("does not offer customer application actions to %s", async role => {
  mocks.role = role; mocks.resolve.mockResolvedValue({ link_status: "expired" }); mount();
  await screen.findByRole("heading", { name: "Application Link Expired" });
  expect(screen.queryByRole("button", { name: "Start a new application" })).not.toBeInTheDocument();
  expect(mocks.claim).not.toHaveBeenCalled();
});
it("preserves the expired-link screen for visitors without authenticating or claiming a request", async () => {
  mocks.token = ""; mocks.resolve.mockResolvedValue({ link_status: "expired" }); mount();
  await screen.findByRole("heading", { name: "Application Link Expired" });
  expect(screen.queryByRole("button", { name: "Start a new application" })).not.toBeInTheDocument();
  expect(mocks.claim).not.toHaveBeenCalled();
});
