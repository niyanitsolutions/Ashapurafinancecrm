import { render, screen, within, fireEvent } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { LeadListPage } from "./LeadListPage";
import { DocumentCollectionPage } from "./DocumentCollectionPage";
import { DailyOperationsPage } from "@/features/daily_operations/DailyOperationsPage";
import { TransferredPage } from "@/features/employee_transfers/TransferredPage";

const mocks = vi.hoisted(() => ({ request: vi.fn(), leads: vi.fn(), daily: vi.fn(), clear: vi.fn() }));
vi.mock("@/features/auth/useAuth", () => ({ useAuth: () => ({ userId: "dummy-employee", role: "employee" }) }));
vi.mock("@/features/access_control/usePermissions", () => ({ usePermissions: () => ({ can: (_: string, action: string) => action === "view", isOwner: false, loading: false }) }));
vi.mock("@/features/bin/useListDelete", () => ({ useListDelete: () => ({ enabled: false, clear: mocks.clear, dialog: null }) }));
vi.mock("@/features/employee_transfers/TransferTools", () => ({ TransferTools: ({ children }: { children: React.ReactNode }) => children, TransferRowAction: () => <button>Transfer</button> }));
vi.mock("@/shared/api/client", async original => ({ ...await original<typeof import("@/shared/api/client")>(), apiRequest: mocks.request }));
vi.mock("@/features/leads/api", async original => ({ ...await original<typeof import("@/features/leads/api")>(), listLeads: mocks.leads }));
vi.mock("@/features/system_settings/api", async original => ({ ...await original<typeof import("@/features/system_settings/api")>(), leadSourcesApi: { list: async () => [] } }));
vi.mock("@/features/daily_operations/api", async original => ({ ...await original<typeof import("@/features/daily_operations/api")>(), listRecords: mocks.daily, getLookups: async () => ({ self_id: "dummy", employees: [], leads: [], cases: [] }) }));
const phones = ["7338258995", "8496030064", null];
beforeEach(() => {
  mocks.leads.mockResolvedValue({ data: phones.map((mobile, i) => ({ id: String(i), lead_code: `CODE-${i}`, full_name: `Customer ${i}`, mobile, status: "new", created_at: "2026-12-22T00:00:00Z" })), pagination: null });
  mocks.daily.mockResolvedValue({ items: phones.map((customer_number, i) => ({ id: String(i), customer_name: `Customer ${i}`, customer_number, employee_mobile: "9999999999" })), total: phones.length });
  mocks.request.mockImplementation(async (path: string) => {
    if (path.includes("filter-options")) return {};
    if (path.includes("document-collection/grouped")) return { items: phones.map((mobile, i) => ({ id: `c${i}`, name: `Customer ${i}`, mobile, application_count: 1, primary: { id: `a${i}`, application_code: `APP-${i}`, product_name: "Loan", mobile, status: "draft" } })), total: phones.length };
    if (path.startsWith("/leads/employee-transfers?")) return { items: phones.map((customer_number, i) => ({ id: String(i), customer_name: `Customer ${i}`, created_at: "2026-12-22T00:00:00Z", daily: { customer_number }, status: "pending", direction: "Incoming", entity: "daily" })), total: phones.length };
    return [];
  });
});
function mount(node: React.ReactNode, path = "/") {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[path]}><Routes><Route element={<Outlet context={{ refreshCounts: () => {} }} />}><Route path="*" element={node} /></Route></Routes></MemoryRouter></QueryClientProvider>);
}
it.each([
  ["Fresh", () => <LeadListPage tab="fresh" />, "/leads"],
  ["My Leads", () => <LeadListPage tab="my" />, "/leads/my"],
  ["Document Collection", () => <DocumentCollectionPage />, "/leads/document-collection"],
  ["Leads Transferred", () => <TransferredPage />, "/leads/transferred"],
  ["Daily Follow-up", () => <DailyOperationsPage area="follow-ups" />, "/daily-operations/follow-ups"],
  ["Daily Transferred", () => <TransferredPage daily />, "/daily-operations/transferred"],
  ["Re-Eligible", () => <DailyOperationsPage area="follow-ups" />, "/daily-operations/follow-ups?workflow=reeligible"],
  ["Disbursed", () => <DailyOperationsPage area="follow-ups" />, "/daily-operations/follow-ups?workflow=disburse"],
  ["Top-up", () => <DailyOperationsPage area="follow-ups" />, "/daily-operations/follow-ups?workflow=topup"],
  ["Rejected", () => <DailyOperationsPage area="follow-ups" rejectedView />, "/daily-operations/rejected"],
] as const)("uses the exact record contact in %s", async (_, component, path) => {
  mount(component(), path);
  for (const [i, mobile] of phones.entries()) {
    const row = (await screen.findByText(`Customer ${i}`)).closest("tr")!;
    if (mobile) expect(within(row).getByRole("link", { name: "WhatsApp" })).toHaveAttribute("href", `https://wa.me/91${mobile}`);
    else expect(within(row).getByRole("button", { name: /WhatsApp unavailable/ })).toBeDisabled();
  }
});
it("does not add the action to unrelated Daily sections", async () => {
  mount(<DailyOperationsPage area="progress" />);
  await screen.findByText("Customer 0");
  expect(screen.queryByRole("link", { name: "WhatsApp" })).not.toBeInTheDocument();
});
it("renders a large dynamically loaded page without mixing row contacts", async () => {
  mocks.daily.mockResolvedValue({ items: Array.from({ length: 100 }, (_, i) => ({ id: String(i), customer_name: `Large Customer ${i}`, customer_number: String(9000000000 + i) })), total: 100 });
  mount(<DailyOperationsPage area="follow-ups" />);
  const last = (await screen.findByText("Large Customer 99")).closest("tr")!;
  expect(screen.getAllByRole("link", { name: "WhatsApp" })).toHaveLength(100);
  expect(within(last).getByRole("link", { name: "WhatsApp" })).toHaveAttribute("href", "https://wa.me/919000000099");
});
it("retains the per-application number when expanding a grouped customer", async () => {
  mocks.request.mockImplementation(async (path: string) => path.includes("filter-options") ? {} : path.includes("group_key") ? { items: [{ id: "a", application_code: "APP", customer_name: "Child", mobile: "8496030064" }], total: 1 } : { items: [{ id: "c", name: "Parent", mobile: "7338258995", application_count: 2 }], total: 1 });
  mount(<DocumentCollectionPage />);
  const row = (await screen.findByText("Parent")).closest("tr")!;
  expect(within(row).getByRole("link", { name: "WhatsApp" })).toHaveAttribute("href", "https://wa.me/917338258995");
  fireEvent.click(screen.getByRole("button", { name: "Expand" }));
  const child = (await screen.findByText("Child")).closest("tr")!;
  expect(within(child).getByRole("link", { name: "WhatsApp" })).toHaveAttribute("href", "https://wa.me/918496030064");
});
