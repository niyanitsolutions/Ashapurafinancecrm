import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { AnalyticsDashboard } from "./AnalyticsDashboard";
import { DashboardFiltersProvider, useDashboardFilters } from "../DashboardFiltersContext";
import { dashboardParams } from "../analyticsApi";
import { apiRequest } from "@/shared/api/client";

const auth = vi.hoisted(() => ({ role: "owner", userId: "owner-user" }));
vi.mock("@/features/auth/useAuth", () => ({ useAuth: () => auth }));
vi.mock("@/shared/api/client", () => ({ apiRequest: vi.fn() }));
const calls = () => vi.mocked(apiRequest).mock.calls.map(call => String(call[0]));

beforeEach(() => {
  auth.role = "owner";
  vi.mocked(apiRequest).mockReset().mockImplementation(async path => String(path).includes("/analytics/performance?") ? {
    items: [{ employee_id: "employee-one", name: "Test Analyst", leads: 4 }], columns: [{ key: "leads", label: "Assigned leads" }], total: 1, page: 1, page_size: 20, note: "Existing ownership rules.",
  } : String(path).includes("/analytics/records?") ? {
    items: [{ id: "lead-one", reference: "LEAD-ONE", name: "Dummy prospect", status: "new", route: "/leads/lead-one" }], total: 1, page: 1, page_size: 20,
  } : String(path).includes("/employees?") ? {
    items: [{ id: "employee-one", name: "Test Analyst" }], total: 1, page: 1, page_size: 50,
  } : {
    generated_at: "2026-12-19T10:00:00Z", range: "this_month", employee_id: null,
    navigation_note: "Destination lists use their own supported filters.",
    sections: { leads: { cards: [{ key: "leads_fresh", label: "Fresh leads", value: 4,
      unit: "leads", definition: "Non-deleted leads created in the selected period.", route: null }], stages: [{ _id: "fresh", count: 4 }], trend: [] } },
  });
});

function GlobalDate(){const {filters,setFilters}=useDashboardFilters();return <label>Global date range<select aria-label="Global date range" value={filters.range} onChange={event=>setFilters({...filters,range:event.target.value as typeof filters.range})}><option value="this_month">This Month</option><option value="all_time">All Time</option><option value="custom">Custom</option></select></label>;}

function mount() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><DashboardFiltersProvider><GlobalDate /><AnalyticsDashboard /></DashboardFiltersProvider></MemoryRouter></QueryClientProvider>);
}

it("defaults to this month and all employees, renders real metrics and declared routes", async () => {
  const user = userEvent.setup(); mount();
  expect(await screen.findByLabelText("Fresh leads This Month: 4")).toBeVisible();
  expect(screen.getByLabelText("Global date range")).toHaveValue("this_month");
  expect(screen.queryByLabelText("Date range")).not.toBeInTheDocument();
  expect(screen.getByLabelText("Employee")).toHaveValue("");
  await user.click(screen.getByText("Definition & source"));
  expect(screen.queryByRole("link", { name: "Open module" })).not.toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "View Fresh leads records" }));
  expect(await screen.findByRole("link", { name: "Open record" })).toHaveAttribute("href", "/leads/lead-one");
  await user.click(screen.getByRole("link", { name: "Open record" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(calls()).toContain("/dashboard/overview?range=this_month");
  expect(screen.queryByText(/converted customers/i)).not.toBeInTheDocument();
});

it("keys every report by the global employee and date filters and refreshes", async () => {
  const user = userEvent.setup(); mount();
  await screen.findByRole("option", { name: "Test Analyst" });
  await user.selectOptions(screen.getByLabelText("Employee"), "employee-one");
  await waitFor(() => expect(calls()).toContain("/dashboard/overview?range=this_month&employee=employee-one"));
  await user.selectOptions(screen.getByLabelText("Global date range"), "all_time");
  await waitFor(() => expect(calls()).toContain("/dashboard/overview?range=all_time&employee=employee-one"));
  const before = calls().filter(path => path === "/dashboard/overview?range=all_time&employee=employee-one").length;
  await user.click(screen.getByRole("button", { name: "Refresh dashboard" }));
  await waitFor(() => expect(calls().filter(path => path === "/dashboard/overview?range=all_time&employee=employee-one").length).toBe(before + 1));
});

it("does not request or display a report for an incomplete custom date range", async () => {
  const user = userEvent.setup(); mount(); await screen.findByLabelText("Fresh leads This Month: 4");
  await user.selectOptions(screen.getByLabelText("Global date range"), "custom");
  expect(screen.getByRole("alert")).toHaveTextContent("Choose both dates");
  expect(screen.queryByLabelText("Fresh leads This Month: 4")).not.toBeInTheDocument();
  expect(calls().some(path => path.includes("range=custom"))).toBe(false);
});

it("does not request the Owner employee directory for an Employee", async () => {
  auth.role = "employee"; mount();
  await screen.findByText("Your own permitted assignments");
  expect(screen.queryByLabelText("Employee")).not.toBeInTheDocument();
  expect(calls().some(path => path.includes("/employees?"))).toBe(false);
});

it("does not forward stale custom dates to another date preset", () => {
  expect(dashboardParams({ range: "today", startDate: "2020-01-01", endDate: "2020-01-02" }).toString()).toBe("range=today");
});

it("preserves the sign of a decimal adjustment smaller than one rupee", async () => {
  const original = vi.mocked(apiRequest).getMockImplementation()!;
  vi.mocked(apiRequest).mockImplementation(async path => String(path).startsWith("/dashboard/overview?") ? {
    generated_at: "2026-12-19T10:00:00Z", range: "this_month", employee_id: null, navigation_note: "",
    sections: { commission: { cards: [{ key: "commission_adjustments", label: "Commission adjustments", value: "-0.50", unit: "INR", definition: "Authorized adjustment", route: null }] } },
  } : original(path));
  mount();
  expect(await screen.findByText("-₹0.50")).toBeVisible();
});

it("does not reuse an Owner report cache after switching the same identity to Employee", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const tree = () => <QueryClientProvider client={client}><MemoryRouter><DashboardFiltersProvider><GlobalDate /><AnalyticsDashboard /></DashboardFiltersProvider></MemoryRouter></QueryClientProvider>;
  const view = render(tree());
  await screen.findByLabelText("Fresh leads This Month: 4");
  const before = calls().filter(path => path === "/dashboard/overview?range=this_month").length;
  auth.role = "employee"; // same userId, different effective login role
  view.rerender(tree());
  await waitFor(() => expect(calls().filter(path => path === "/dashboard/overview?range=this_month").length).toBe(before + 1));
  expect(screen.queryByLabelText("Employee")).not.toBeInTheDocument();
  const roles = client.getQueryCache().findAll({ queryKey: ["dashboard-analytics", "owner-user"] }).map(query => query.queryKey[2]);
  expect(roles).toEqual(expect.arrayContaining(["owner", "employee"]));
});

it("renders only requested business sections with independent cohort values and compact performance",async()=>{
 const original=vi.mocked(apiRequest).getMockImplementation()!;
 const keys={leads:["leads_fresh","document_collection","leads_assigned_total"],daily:["daily_total","daily_transferred","daily_reeligible","daily_disburse","daily_rejected","daily_topup","daily_pending","daily_next","daily_overdue"],partners:["partners_registered"],invoices:["invoices_total"],commission:["commission_earned_activity"]};
 const section=(value:number)=>Object.fromEntries(Object.entries(keys).map(([name,values])=>[name,{cards:values.map(key=>({key,label:key,unit:"records",value,definition:"Existing cohort",route:null})),...(name==="daily"?{statuses:[{_id:"FOLLOW UP PENDING",count:value}]}:{})}]));
 vi.mocked(apiRequest).mockImplementation(async path=>String(path).startsWith("/dashboard/overview?")?{generated_at:"2026-12-25T10:00:00Z",sections:section(14),periods:{total:section(41),today:section(3)},status_labels:{"FOLLOW UP PENDING":"Follow-up pending"}}:original(path));
 mount(); await screen.findByLabelText("leads_fresh This Month: 14");
 expect(screen.getByLabelText("leads_fresh Total: 41")).toBeVisible();expect(screen.getByLabelText("leads_fresh Today: 3")).toBeVisible();
 for(const title of ["Leads","Daily Updates","Daily Follow-up breakdown","Disburse summary","Partner Network","Invoice Overview","Commission & Partner Payments"]) expect(screen.getByRole("region",{name:title})).toBeInTheDocument();
 for(const title of ["Applications","Loan performance","Recent activity","Employee disbursement charts"])expect(screen.queryByRole("region",{name:title})).not.toBeInTheDocument();
 expect(screen.queryByRole("table")).not.toBeInTheDocument();
});
