import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
const render = (element: ReactElement) => testingRender(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}>{element}</QueryClientProvider>);
vi.mock("@/features/auth/useAuth", () => ({useAuth:()=>({userId:"isolated-cache-user",role:"owner"})}));
import { act, render as testingRender, screen, waitFor, fireEvent, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { DocumentCollectionPage } from "./DocumentCollectionPage";
const request = vi.hoisted(() => vi.fn());
const permissions = vi.hoisted(() => ({ actions: ["view"] as string[], customerView: true }));
vi.mock("@/shared/api/client", () => ({ apiRequest: request }));
vi.mock("@/features/access_control/usePermissions", () => ({ usePermissions: () => ({ isOwner: false, can: (key: string, action: string) => (key === "leads:leads" && permissions.actions.includes(action)) || (key === "customer:customers" && action === "view" && permissions.customerView) }) }));
beforeEach(() => { request.mockReset(); permissions.actions = ["view"]; permissions.customerView = true; });
it("renders the first record page before loading expensive filter choices", async () => {
  let finish!: (value: {items: {id: string; name: string; application_count: number}[]; total: number}) => void;
  const rows = new Promise(resolve => { finish = resolve; });
  request.mockImplementation((url: string) => url.includes("/grouped?") ? rows : url.includes("filter-options") ? new Promise(() => {}) : Promise.resolve({}));
  render(<MemoryRouter><DocumentCollectionPage /></MemoryRouter>);
  await waitFor(() => expect(request.mock.calls.some(([url]) => String(url).includes("/grouped?"))).toBe(true));
  expect(request.mock.calls.some(([url]) => String(url).includes("filter-options"))).toBe(false);
  await act(async () => finish({items: [{id: "priority", name: "First useful records", application_count: 0}], total: 1}));
  expect(await screen.findByText("First useful records")).toBeInTheDocument();
  await waitFor(() => expect(request.mock.calls.some(([url]) => String(url).includes("filter-options"))).toBe(true));
});
it("keeps a visible loading error and retries the customer page", async () => {
  let attempts = 0;
  request.mockImplementation((url: string) => {
    if (!url.includes("/grouped?")) return Promise.resolve({});
    attempts += 1;
    return attempts === 1 ? Promise.reject(new Error("Temporary loading failure")) : Promise.resolve({ items: [], total: 0 });
  });
  render(<MemoryRouter><DocumentCollectionPage /></MemoryRouter>);
  await screen.findByText("Temporary loading failure");
  fireEvent.click(screen.getByRole("button", { name: "Retry loading customers" }));
  await waitFor(() => expect(attempts).toBe(2));
  await waitFor(() => expect(screen.queryByText("Temporary loading failure")).not.toBeInTheDocument());
});
it("retries filter choices independently of the displayed customer page", async () => {
  let optionsAttempts = 0;
  request.mockImplementation((url: string) => {
    if (!url.includes("filter-options")) return Promise.resolve({ items: [], total: 0 });
    optionsAttempts += 1;
    return optionsAttempts === 1 ? Promise.reject(new Error("Filter choices unavailable")) : Promise.resolve({});
  });
  render(<MemoryRouter><DocumentCollectionPage /></MemoryRouter>);
  await screen.findByText("Filter choices unavailable");
  const pageCalls = request.mock.calls.filter(([url]) => String(url).includes("/grouped?")).length;
  fireEvent.click(screen.getByRole("button", { name: "Retry filter choices" }));
  await waitFor(() => expect(screen.queryByText("Filter choices unavailable")).not.toBeInTheDocument());
  expect(optionsAttempts).toBe(2);
  expect(request.mock.calls.filter(([url]) => String(url).includes("/grouped?")).length).toBe(pageCalls);
});
it("defaults to 200 customer rows, expands applications and applies filters server-side", async () => {
  request.mockImplementation((url: string) => Promise.resolve(url.includes("filter-options") ? {} : url.includes("group_key") ? { items: [{ id: "a1", application_code: "AFS-APP-1", product_name: "Home Loan", status: "submitted" }], total: 1 } : { items: [{ id: "c1", name: "Current Customer", customer_code: "AFS-CUS-1", application_count: 2 }], total: 1 }));
  render(<MemoryRouter><DocumentCollectionPage /></MemoryRouter>);
  await screen.findByText("Current Customer");
  expect(request).toHaveBeenCalledWith(expect.stringContaining("page_size=200"), expect.objectContaining({signal:expect.any(AbortSignal)}));
  fireEvent.click(screen.getByRole("button", {name:"Expand"}));
  expect(await screen.findByRole("link",{name:"AFS-APP-1"})).toHaveAttribute("href","/leads/document-collection?application=a1");
  fireEvent.change(screen.getByRole("searchbox"),{target:{value:"AFS-CUS-1"}});
  fireEvent.click(screen.getByRole("button",{name:"Apply Filters"}));
  await waitFor(() => expect(request).toHaveBeenCalledWith(expect.stringContaining("search=AFS-CUS-1"), expect.objectContaining({signal:expect.any(AbortSignal)})));
  fireEvent.click(screen.getByRole("button",{name:"Clear Filters"}));
  await waitFor(() => expect(screen.getByRole("searchbox")).toHaveValue(""));
});

function Location(){return <output data-testid="location">{useLocation().search}</output>;}
afterEach(()=>vi.useRealTimers());
const groupRow = {id:"c1",name:"Current Customer",customer_code:"AFS-CUS-1",application_count:2,primary:{id:"a1",application_code:"AFS-APP-1",product_name:"Home Loan",status:"submitted",customer_status:"active",assigned_to_name:"Employee One",created_at:"2026-11-25T00:00:00Z"}};
it("shows a registration-only contact without inventing a View action or application",async()=>{
 request.mockImplementation((url:string)=>Promise.resolve(url.includes("filter-options")?{}:{items:[{id:"account:u1",name:"Name unavailable",mobile:"9876543210",application_count:0,primary:null}],total:1}));
 render(<MemoryRouter><DocumentCollectionPage/></MemoryRouter>);
 await screen.findByText("9876543210");
 expect(screen.getByText("Name unavailable")).toBeInTheDocument();
 expect(screen.queryByRole("link",{name:"View"})).not.toBeInTheDocument();
 expect(screen.queryByText("See applications")).not.toBeInTheDocument();
 expect(screen.getAllByText("Not recorded").length).toBeGreaterThan(1);
});
it("keeps the application Pending label but identifies its account as Draft",async()=>{
 request.mockImplementation((url:string)=>Promise.resolve(url.includes("filter-options")?{}:{items:[{...groupRow,name:"Draft Applicant",mobile:"9876543210",application_count:1,primary:{...groupRow.primary,status:"draft",customer_status:"draft"}}],total:1}));
 render(<MemoryRouter><DocumentCollectionPage/></MemoryRouter>);
 await screen.findByText("Draft Applicant");
 expect(within(screen.getByRole("table",{name:"Document Collection customers"})).getByText("Draft",{exact:true})).toBeInTheDocument();
 expect(within(screen.getByRole("table",{name:"Document Collection customers"})).getByText("Pending",{exact:true})).toBeInTheDocument();
 expect(screen.getByRole("link",{name:"View"})).toHaveAttribute("href","/leads/document-collection?application=a1");
});
function fixture(url:string){return url.includes("filter-options")?{assigned_by:[{value:"staff1",label:"Assigning Owner"}],source_id:[{value:"source1",label:"Website"}],follow_up_status:[{value:"custom:status1",label:"Awaiting documents"}]}:url.includes("group_key")?{items:[{...groupRow.primary,customer_name:groupRow.name},{...groupRow.primary,id:"a2",application_code:"AFS-APP-2",product_name:"Personal Loan"}],total:52}:{items:[groupRow],total:600};}
it("renders the reference table, removed filters are absent, and child pages retain independent actions",async()=>{
 request.mockImplementation((url:string)=>Promise.resolve(fixture(url)));render(<MemoryRouter><DocumentCollectionPage/></MemoryRouter>);
 const table=await screen.findByRole("table",{name:"Document Collection customers"});await screen.findByText("Current Customer");
 for(const label of ["Application / Lead Code","Customer Name","Mobile","Source","Product","Assigned To","Application Status","Customer Account Status","Created On","Actions"])expect(within(table).getByRole("columnheader",{name:label})).toBeInTheDocument();
 for(const label of ["Assigned from","Assigned until","Created until","Employee designation"])expect(screen.queryByLabelText(label)).not.toBeInTheDocument();
 fireEvent.click(screen.getByText("Advanced filters"));expect(await screen.findByRole("option",{name:"Assigning Owner"})).toHaveValue("staff1");expect(await screen.findByRole("option",{name:"Awaiting documents"})).toHaveValue("custom:status1");
 fireEvent.click(screen.getByRole("button",{name:"Expand"}));const region=await screen.findByRole("region",{name:"Applications for Current Customer"});await within(region).findByText("AFS-APP-2");
 expect(within(region).getAllByRole("link",{name:"View"})).toHaveLength(2);expect(within(region).queryAllByRole("columnheader")).toHaveLength(0);fireEvent.click(within(region).getByRole("button",{name:"Next page"}));await waitFor(()=>expect(request).toHaveBeenCalledWith(expect.stringMatching(/group_key=c1.*page=2&page_size=25/), expect.objectContaining({signal:expect.any(AbortSignal)})));
 fireEvent.click(screen.getByRole("button",{name:"Collapse"}));expect(screen.queryByRole("region")).not.toBeInTheDocument();
});
it("debounces live search, resets page and URL, drops removed payload fields, and clears without Enter",async()=>{
 vi.useFakeTimers();request.mockImplementation((url:string)=>Promise.resolve(fixture(url)));
 render(<MemoryRouter initialEntries={["/?page=3&assigned_from=2026-01-01&designation_id=old"]}><DocumentCollectionPage/><Location/></MemoryRouter>);await act(async()=>{});
 const input=screen.getByRole("searchbox");fireEvent.change(input,{target:{value:"Current"}});await act(async()=>{await vi.advanceTimersByTimeAsync(150);});fireEvent.change(input,{target:{value:"9000000000"}});await act(async()=>{await vi.advanceTimersByTimeAsync(349);});
 expect(request.mock.calls.filter(([url])=>String(url).includes("search="))).toHaveLength(0);await act(async()=>{await vi.advanceTimersByTimeAsync(2);});
 expect(request).toHaveBeenCalledWith(expect.stringContaining("search=9000000000&page=1"), expect.objectContaining({signal:expect.any(AbortSignal)}));expect(screen.getByTestId("location")).toHaveTextContent("search=9000000000");
 expect(request.mock.calls.every(([url])=>!String(url).includes("assigned_from")&&!String(url).includes("designation_id"))).toBe(true);
 fireEvent.change(input,{target:{value:""}});await act(async()=>{await vi.advanceTimersByTimeAsync(351);});expect(screen.getByTestId("location")).not.toHaveTextContent("search=");expect(screen.getByRole("searchbox")).toHaveValue("");
});
it("ignores an older request that finishes after the current search",async()=>{
 vi.useFakeTimers();let finishOld!:(value:unknown)=>void;
 request.mockImplementation((url:string)=>url.includes("search=old")?new Promise(resolve=>{finishOld=resolve;}):Promise.resolve(url.includes("search=new")?{items:[{...groupRow,name:"Newest result"}],total:1}:fixture(url)));
 render(<MemoryRouter><DocumentCollectionPage/></MemoryRouter>);await act(async()=>{});fireEvent.change(screen.getByRole("searchbox"),{target:{value:"old"}});await act(async()=>{await vi.advanceTimersByTimeAsync(351);});fireEvent.change(screen.getByRole("searchbox"),{target:{value:"new"}});await act(async()=>{await vi.advanceTimersByTimeAsync(351);});
 await act(async()=>{await vi.advanceTimersByTimeAsync(1);});expect(screen.getByText("Newest result")).toBeInTheDocument();await act(async()=>{finishOld({items:[{...groupRow,name:"Stale result"}],total:1});});expect(screen.queryByText("Stale result")).not.toBeInTheDocument();expect(screen.getByText("Newest result")).toBeInTheDocument();
});

it("shows direct actions for a single application and no duplicate headings for expanded groups",async()=>{
 request.mockImplementation((url:string)=>Promise.resolve(url.includes("filter-options")?{}:{items:[{...groupRow,application_count:1}],total:1}));
 render(<MemoryRouter><DocumentCollectionPage/></MemoryRouter>);
 const view=await screen.findByRole("link",{name:"View"});
 expect(view).toHaveAttribute("href","/leads/document-collection?application=a1");
 expect(screen.queryByRole("button",{name:"Expand"})).not.toBeInTheDocument();
 expect(screen.getAllByRole("columnheader")).toHaveLength(11);
});


it.each([[], ["view"], ["view", "edit"], ["view", "create"]].map(actions => ({actions})))("uses existing employee action grants $actions", async ({actions}) => {
 permissions.actions = actions;
 request.mockImplementation((url: string) => Promise.resolve(url.includes("filter-options") ? {} : {items: [{...groupRow, application_count: 1, primary: {...groupRow.primary, record_kind: "lead", lead_id: "lead-1"}}], total: 1}));
 render(<MemoryRouter><DocumentCollectionPage /></MemoryRouter>);
 await screen.findByText("Current Customer");
 expect(screen.queryByRole("link", {name: "View"}) !== null).toBe(actions.includes("view"));
 expect(screen.queryByRole("button", {name: "Update"}) !== null).toBe(actions.includes("edit"));
 expect(screen.queryByRole("link", {name: "Create Lead"})).not.toBeInTheDocument();
 expect(screen.queryByRole("button", {name: "Delete"})).not.toBeInTheDocument();
 if (actions.includes("edit")) {
   expect(screen.getByRole("link", {name: "Edit Lead"})).toHaveAttribute("href", "/leads/lead-1");
   request.mockResolvedValueOnce({id: "lead-1", lead_code: "AFS-LEAD-1", stage: "document_collection", product_category: "loan", financial_assessment: null});
   fireEvent.click(screen.getByRole("button", {name: "Update"}));
   expect(await screen.findByRole("dialog")).toBeInTheDocument();
   expect(request).toHaveBeenCalledWith("/leads/lead-1");
 }

});

it("keeps a scoped Lead view without granting Customer/application viewing", async () => {
 permissions.customerView=false;
 request.mockImplementation((url:string)=>Promise.resolve(url.includes("filter-options")?{}:{items:[{...groupRow,application_count:1,primary:{...groupRow.primary,lead_id:"linked-lead"}}],total:1}));
 render(<MemoryRouter><DocumentCollectionPage/></MemoryRouter>);
 expect(await screen.findByRole("link",{name:"View"})).toHaveAttribute("href","/leads/linked-lead");
 expect(screen.getByRole("link",{name:"AFS-APP-1"})).toHaveAttribute("href","/leads/linked-lead");
});
it("does not offer an unauthorized application View for a lead-less record", async () => {
 permissions.customerView=false;
 request.mockImplementation((url:string)=>Promise.resolve(url.includes("filter-options")?{}:{items:[{...groupRow,application_count:1}],total:1}));
 render(<MemoryRouter><DocumentCollectionPage/></MemoryRouter>);
 await screen.findByText("Current Customer");expect(screen.queryByRole("link",{name:"View"})).not.toBeInTheDocument();
 expect(screen.queryByRole("link",{name:"AFS-APP-1"})).not.toBeInTheDocument();
});
