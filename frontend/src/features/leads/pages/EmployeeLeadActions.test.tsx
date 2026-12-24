import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
const render = (element:ReactElement)=>testingRender(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}>{element}</QueryClientProvider>);
vi.mock("@/features/auth/useAuth",()=>({useAuth:()=>({userId:"test-employee",role:"employee"})}));
import { fireEvent, render as testingRender, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Outlet, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { LeadListPage } from "./LeadListPage";

const mocks = vi.hoisted(() => ({actions: ["view"] as string[], customerActions: [] as string[], list: vi.fn(), follow: vi.fn(), timeline: vi.fn(), sources: vi.fn()}));
vi.mock("@/features/access_control/usePermissions", () => ({usePermissions: () => ({isOwner: false, can: (key: string, action: string) => (key === "leads:leads" && mocks.actions.includes(action)) || (key === "customer:customers" && mocks.customerActions.includes(action))})}));
vi.mock("@/features/leads/api", async () => ({...await vi.importActual<typeof import("@/features/leads/api")>("@/features/leads/api"), listLeads: mocks.list, setFollowUp: mocks.follow, getTimeline: mocks.timeline}));
vi.mock("@/features/system_settings/api", () => ({leadSourcesApi: {list: mocks.sources}}));
const lead = {id: "lead-1", lead_code: "AFS-LEAD-1", full_name: "Employee Prospect", mobile: "9000000000", product_category: "loan", source_name: "Website", product_name: "Loan", stage: "fresh", status: "new", created_at: "2026-11-01T00:00:00Z", next_follow_up_date: null};
beforeEach(() => {
 vi.clearAllMocks(); mocks.actions = ["view"]; mocks.customerActions=[];
 mocks.list.mockResolvedValue({data: [lead], pagination: {total: 1}});
 mocks.sources.mockResolvedValue([]); mocks.timeline.mockResolvedValue([]); mocks.follow.mockResolvedValue(lead);
});
function Destination() {const location = useLocation(); return <p>{location.pathname} {location.state?.startEditing ? "editing" : "viewing"}</p>;}
function mount(tab: "fresh" | "my" = "fresh") {render(<MemoryRouter><Routes><Route element={<Outlet context={{refreshCounts: vi.fn()}} />}><Route path="/" element={<LeadListPage tab={tab} />} /></Route><Route path="/leads/:leadId" element={<Destination />} /></Routes></MemoryRouter>);}

it.each([[], ["view"], ["view", "edit"], ["view", "create"]].map(actions => ({actions})))("Fresh Leads respects $actions", async ({actions}) => {
 mocks.actions = actions; mount(); await screen.findByText("Employee Prospect");
 expect(screen.queryByRole("link", {name: "View"}) !== null).toBe(actions.includes("view"));
 expect(screen.queryByRole("link", {name: "Edit"}) !== null).toBe(actions.includes("edit"));
 expect(screen.queryByRole("button", {name: "Follow Up"}) !== null).toBe(actions.includes("edit"));
 expect(screen.queryByRole("button", {name: "Generate Link"}) !== null).toBe(actions.includes("edit"));
 expect(screen.queryByRole("link", {name: "Create Lead"}) !== null).toBe(actions.includes("create"));
 expect(screen.queryByRole("button", {name: "Delete"})).not.toBeInTheDocument();
 if (actions.includes("create")) expect(screen.getByRole("link", {name: "Create Lead"})).toHaveAttribute("href", "/leads/new");
});
it("opens Edit using the existing detail route state", async () => {
 mocks.actions = ["view", "edit"]; mount(); fireEvent.click(await screen.findByRole("link", {name: "Edit"}));
 expect(screen.getByText("/leads/lead-1 editing")).toBeInTheDocument();
});
it("saves Follow Up through the existing edit-authorized workflow", async () => {
 mocks.actions = ["view", "edit"]; mount(); fireEvent.click(await screen.findByRole("button", {name: "Follow Up"}));
 fireEvent.change(screen.getByLabelText("Comment"), {target: {value: "Call tomorrow"}});
 fireEvent.click(screen.getByRole("button", {name: "Save Update"}));
 await waitFor(() => expect(mocks.follow).toHaveBeenCalledWith("lead-1", expect.any(String), "Call tomorrow"));
 expect(await screen.findByText("Follow-up saved.")).toBeInTheDocument();
});

it.each(["fresh", "my"] as const)("%s keeps Add Customer and Create Lead under their existing grants", async tab => {
 mocks.actions=["view","create"];mocks.customerActions=["view","create"];mount(tab);
 await screen.findByText("Employee Prospect");
 expect(screen.getByRole("button",{name:"+ Add Customer"})).toBeVisible();
 expect(screen.getByRole("link",{name:"Create Lead"})).toHaveAttribute("href","/leads/new");
});

it("Fresh Leads uses the reference columns and keeps identity columns available in Columns", async () => {
 mount(); await screen.findByText("Employee Prospect");
 expect(screen.getByRole("columnheader", {name: "Mobile"})).toBeVisible();
 expect(screen.queryByRole("columnheader", {name: "Code"})).not.toBeInTheDocument();
 expect(screen.queryByRole("columnheader", {name: "Name"})).not.toBeInTheDocument();
 fireEvent.click(screen.getByRole("button", {name: "Columns"}));
 fireEvent.click(screen.getByRole("checkbox", {name: "Lead Code"}));
 fireEvent.click(screen.getByRole("checkbox", {name: "Customer Name"}));
 expect(screen.getByRole("columnheader", {name: "Code"})).toBeVisible();
 expect(screen.getByRole("columnheader", {name: "Name"})).toBeVisible();
 expect(screen.getByRole("link", {name: "AFS-LEAD-1"})).toHaveAttribute("href", "/leads/lead-1");
});
