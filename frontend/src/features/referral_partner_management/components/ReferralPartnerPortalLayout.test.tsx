import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ReferralPartnerPortalLayout } from "./ReferralPartnerPortalLayout";
import { ReferralPartnerDashboardPage } from "../pages/ReferralPartnerDashboardPage";
import { PartnerReferralsPage } from "../pages/PartnerReferralsPage";
import { getPartnerAccess, type PartnerAccess } from "../partnerAccess";

const logout = vi.fn();
vi.mock("@/features/auth/useAuth", () => ({ useAuth: () => ({ logout }) }));
vi.mock("../partnerAccess", async () => ({ ...await vi.importActual("../partnerAccess"), getPartnerAccess: vi.fn() }));
vi.mock("./PartnerMetrics", () => ({ PartnerMetrics: () => <p>Existing dashboard metrics</p> }));
vi.mock("../portalApi", async () => ({ ...await vi.importActual("../portalApi"), referralProducts: vi.fn().mockResolvedValue([]), listReferrals: vi.fn().mockResolvedValue({ data: [] }), listCustomerLinks: vi.fn().mockResolvedValue({ data: [] }) }));
const approved: PartnerAccess = { allowed: true, reason: null, approval_status: "active", kyc_status: "approved" };
function renderPortal(path = "/referral-portal") {
  return render(<MemoryRouter initialEntries={[path]}><Routes><Route element={<ReferralPartnerPortalLayout />}>
    <Route path="/referral-portal" element={<ReferralPartnerDashboardPage />} />
    <Route path="/referral-portal/add-customer" element={<PartnerReferralsPage />} />
    <Route path="/referral-portal/customer-links" element={<PartnerReferralsPage />} />
    <Route path="/referral-portal/referrals" element={<PartnerReferralsPage />} />
    {["kyc", "kyc-history", "leads", "commission-rules", "commissions", "payouts", "security", "notifications"].map(path => <Route key={path} path={`/referral-portal/${path}`} element={<h1>{path} content</h1>} />)}
  </Route></Routes></MemoryRouter>);
}
beforeEach(() => { vi.mocked(getPartnerAccess).mockReset().mockResolvedValue(approved); logout.mockClear(); });

describe("shared Partner sidebar and access", () => {
  it("keeps all destinations, active state and logout", async () => {
    renderPortal();
    const nav = screen.getByRole("navigation", { name: "Partner navigation" });
    await waitFor(() => expect(within(nav).getByRole("link", { name: "Add Customer" })).toBeVisible());
    expect(within(nav).getAllByRole("link")).toHaveLength(10);
    expect(within(nav).getByRole("link", { name: "Dashboard" })).toHaveAttribute("aria-current", "page");
    await userEvent.click(within(nav).getByRole("link", { name: "Payout History" }));
    expect(screen.getByRole("heading", { name: "payouts content" })).toBeVisible();
    expect(within(nav).getByRole("link", { name: "Payout History" })).toHaveAttribute("aria-current", "page");
    await userEvent.click(within(nav).getByRole("button", { name: "Logout" }));
    expect(logout).toHaveBeenCalledOnce();
  });
  it.each([["kyc-history", "Complete KYC"], ["leads", "My Referrals"]])("highlights the related navigation on %s", async (path, label) => {
    renderPortal(`/referral-portal/${path}`);
    await waitFor(() => expect(within(screen.getByRole("navigation", { name: "Partner navigation" })).getByRole("link", { name: label })).toHaveAttribute("aria-current", "page"));
  });
  it("opens the mobile menu and closes after navigation or Escape", async () => {
    renderPortal(); await screen.findByText("Existing dashboard metrics");
    const trigger = screen.getByRole("button", { name: "Open partner navigation" });
    await userEvent.click(trigger);
    const dialog = screen.getByRole("dialog", { name: "Partner navigation" });
    await userEvent.click(within(dialog).getByRole("link", { name: "Complete KYC" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "kyc content" })).toBeVisible();
    await userEvent.click(trigger); await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument(); expect(trigger).toHaveFocus();
  });
  it.each([
    ["pending", "active", "Your KYC is awaiting approval."],
    ["rejected", "active", "Your KYC requires attention. Please review the status."],
    ["approved", "deactivated", "Your Partner account is currently suspended. Please contact the administrator."],
    ["approved", "pending_approval", "Your Partner account is currently inactive."],
  ])("preserves dashboard and disables creation for %s/%s", async (kyc, status, message) => {
    vi.mocked(getPartnerAccess).mockResolvedValue({ ...approved, allowed: false, kyc_status: kyc, approval_status: status });
    renderPortal();
    expect(await screen.findByText(message)).toBeVisible();
    expect(screen.getByRole("heading", { name: "Partner Dashboard" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Add Customer" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Generate Customer Link" })).toBeDisabled();
    expect(within(screen.getByRole("navigation", { name: "Partner navigation" })).getByRole("link", { name: "Payout History" })).toBeVisible();
  });
  it.each(["add-customer", "customer-links"])("guards direct %s URLs", async path => {
    vi.mocked(getPartnerAccess).mockResolvedValue({ ...approved, allowed: false });
    renderPortal(`/referral-portal/${path}`);
    expect(await screen.findByText(/Customer referrals are available only/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Save Customer Draft" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Generate Link" })).not.toBeInTheDocument();
  });
  it("shows the existing creation form for an approved active Partner", async () => {
    renderPortal("/referral-portal/add-customer");
    expect(await screen.findByLabelText(/Customer Name/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Save Customer Draft" })).toBeVisible();
  });
  it("fails closed on status lookup failure while preserving dashboard", async () => {
    vi.mocked(getPartnerAccess).mockRejectedValue(new Error("Unavailable")); renderPortal();
    expect(await screen.findByText(/Partner status is unavailable/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Add Customer" })).toBeDisabled();
  });
  it("refreshes suspension on focus without removing historical navigation", async () => {
    renderPortal(); await screen.findByRole("link", { name: "Add Customer" });
    vi.mocked(getPartnerAccess).mockResolvedValue({ ...approved, allowed: false, approval_status: "deactivated" });
    window.dispatchEvent(new Event("focus"));
    expect(await screen.findByText(/Your Partner account is currently suspended/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Add Customer" })).toBeDisabled();
    expect(screen.getByRole("link", { name: "Complete KYC" })).toBeVisible();
  });
});
