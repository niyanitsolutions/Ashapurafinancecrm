import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
const render = (element: ReactElement) => testingRender(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}>{element}</QueryClientProvider>);
vi.mock("@/features/auth/useAuth", () => ({useAuth:()=>({userId:"isolated-cache-user",role:"owner"})}));
import { MemoryRouter } from "react-router-dom";
import { fireEvent, render as testingRender, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StrictMode } from "react";
import { TransferDialog } from "./TransferDialog";
import { TransferTools, TransferRowAction } from "./TransferTools";
import { TransferredPage } from "./TransferredPage";
vi.mock("@/features/access_control/usePermissions", () => ({ usePermissions: () => ({can: () => true}) }));
const mocks = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("@/shared/api/client", () => ({ apiRequest: mocks.request }));
vi.mock("@/features/daily_operations/RecordForm", () => ({ RecordForm: () => <p>Existing follow-up form</p> }));
const ref = { entity: "lead" as const, record_id: "123456789012345678901234" };

it("can place the unchanged transfer controls inside a page toolbar", async () => {
    render(<TransferTools toolbarTargetId="test-inline-transfer" onTransferred={vi.fn()}><div id="test-inline-transfer" data-testid="inline-transfer" /><TransferRowAction entity="lead" recordId={ref.record_id} code="INLINE" /></TransferTools>);
    const bulk = await screen.findByRole("button", { name: "Bulk Transfer (0)" });
    expect(screen.getByTestId("inline-transfer")).toContainElement(bulk);
    expect(bulk).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox", { name: "Select INLINE for transfer" }));
    expect(screen.getByRole("button", { name: "Bulk Transfer (1)" })).toBeEnabled();
});

it("coalesces StrictMode row registration into one eligibility request", async () => {
    render(<StrictMode><TransferTools onTransferred={vi.fn()}>{Array.from({ length: 20 }, (_, index) => <TransferRowAction key={index} entity="lead" recordId={String(index).padStart(24, "0")} code={`ROW-${index}`} />)}</TransferTools></StrictMode>);
    await waitFor(() => expect(mocks.request.mock.calls.filter(([url]) => url.endsWith("/eligibility"))).toHaveLength(1));
    const call = mocks.request.mock.calls.find(([url]) => url.endsWith("/eligibility"))!;
    expect(JSON.parse(call[1].body).records).toHaveLength(20);
});

it("shows eligibility failures and retries without pretending a transfer succeeded", async () => {
    const implementation = mocks.request.getMockImplementation()!;
    let attempts = 0;
    mocks.request.mockImplementation(async (url, options) => {
        if (url.endsWith("/eligibility") && attempts++ === 0) throw new Error("Eligibility temporarily unavailable");
        return implementation(url, options);
    });
    render(<TransferTools onTransferred={vi.fn()}><TransferRowAction entity="lead" recordId={ref.record_id} code="RETRY" /></TransferTools>);
    expect(await screen.findByRole("alert")).toHaveTextContent("Eligibility temporarily unavailable");
    fireEvent.click(screen.getByRole("button", { name: "Retry eligibility" }));
    await screen.findByRole("button", { name: /^Transfer$/ });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByText(/transferred successfully/)).not.toBeInTheDocument();
});
beforeEach(() => {
    vi.clearAllMocks();
    mocks.request.mockImplementation(async (url: string, options?: {
        method?: string;
    }) => {
        if (url.endsWith("/identity"))
            return { employee_id: "employee-a" };
        if (url.endsWith("/eligibility"))
            return [{ ...ref, requested_entity: "lead", requested_id: ref.record_id, eligible: true, version: 1 }];
        if (url.includes("/employees?"))
            return [{ id: "employee-c", name: "Employee C", code: "EMP-C" }];
        if (options?.method === "POST")
            return { count: 1 };
        return { items: [], total: 0 };
    });
});
it("requires a destination and explicit confirmation and reports success", async () => {
    const done = vi.fn();
    render(<TransferDialog records={[ref]} onClose={vi.fn()} onDone={done}/>);
    expect(screen.getByRole("button", { name: "Confirm Transfer" })).toBeDisabled();
    await screen.findByRole("option", { name: "Employee C (EMP-C)" });
    fireEvent.change(screen.getByLabelText("Destination employee"), { target: { value: "employee-c" } });
    fireEvent.click(screen.getByRole("checkbox"));
    await waitFor(() => expect(screen.getByRole("button", { name: "Confirm Transfer" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Confirm Transfer" }));
    await waitFor(() => expect(done).toHaveBeenCalledWith(1));
    const body = JSON.parse(mocks.request.mock.calls.find(([, options]) => options?.method === "POST" && options.body.includes("destination_employee_id"))![1].body);
    expect(body.confirmed).toBe(true);
    expect(body.records[0].version).toBe(1);
    expect(body.request_key).toBeTruthy();
});
it("shows transfer failures and reuses the same request key on retry", async () => {
    const implementation = mocks.request.getMockImplementation()!;
    let attempts = 0;
    mocks.request.mockImplementation(async (url, options) => {
        if (options?.method === "POST" && options.body.includes("destination_employee_id") && attempts++ === 0)
            throw new Error("Ownership changed. Refresh and review the selection.");
        return implementation(url, options);
    });
    const done = vi.fn();
    render(<TransferDialog records={[ref]} onClose={vi.fn()} onDone={done}/>);
    await screen.findByRole("option", { name: "Employee C (EMP-C)" });
    fireEvent.change(screen.getByLabelText("Destination employee"), { target: { value: "employee-c" } });
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Confirm Transfer" }));
    expect(await screen.findByText("Ownership changed. Refresh and review the selection.")).toBeInTheDocument();
    expect(done).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Confirm Transfer" }));
    await waitFor(() => expect(done).toHaveBeenCalledWith(1));
    const submissions = mocks.request.mock.calls.filter(([, options]) => options?.method === "POST" && options.body.includes("destination_employee_id"));
    expect(JSON.parse(submissions[0][1].body).request_key).toBe(JSON.parse(submissions[1][1].body).request_key);
});
it("hides transfer controls for ineligible records", async () => {
    const implementation = mocks.request.getMockImplementation()!;
    mocks.request.mockImplementation(async (url, options) => url.endsWith("/eligibility") ? [{ requested_entity: "lead", requested_id: ref.record_id, eligible: false }] : implementation(url, options));
    render(<TransferTools onTransferred={vi.fn()}><TransferRowAction entity="lead" recordId={ref.record_id} code="P3"/></TransferTools>);
    await waitFor(() => expect(mocks.request).toHaveBeenCalledWith(expect.stringContaining("eligibility"), expect.anything()));
    expect(screen.queryByRole("button", { name: "Transfer" })).not.toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
});
it("shows only eligible transfer actions and supports bulk selection", async () => {
    render(<TransferTools onTransferred={vi.fn()}><TransferRowAction entity="lead" recordId={ref.record_id} code="P3"/></TransferTools>);
    await screen.findByRole("button", { name: "Transfer" });
    fireEvent.click(screen.getByLabelText("Select P3 for transfer"));
    fireEvent.click(screen.getByRole("button", { name: "Bulk Transfer (1)" }));
    expect(await screen.findByText("1 selected record")).toBeInTheDocument();
});
it("shows empty state and incoming pending actions with the existing update form", async () => {
    const { unmount } = render(<MemoryRouter><TransferredPage /></MemoryRouter>);
    expect(await screen.findByText("No incoming or outgoing transfers.")).toBeInTheDocument();
    unmount();
    mocks.request.mockImplementation(async (url: string) => url.endsWith("/follow-up") ? { id: "workspace" } : { items: [{ id: "transfer", ...ref, customer_name: "P3", direction: "Incoming", status: "pending", can_update: true, can_transfer: false, created_at: "2026-12-08T10:00:00Z" }], total: 1 });
    render(<MemoryRouter><TransferredPage /></MemoryRouter>);
    await screen.findByRole("button", { name: "Update" });
    expect(screen.getAllByText("Pending Acceptance").length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "Update" }));
    expect(await screen.findByText("Existing follow-up form")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Transfer" })).not.toBeInTheDocument();
});


it("enables Owner transfer controls using server eligibility",async()=>{
 const original=mocks.request.getMockImplementation()!;
 mocks.request.mockImplementation((path:string,...args:unknown[])=>path.endsWith("/identity")?Promise.resolve({employee_id:null,can_transfer:true}):original(path,...args));
 render(<TransferTools onTransferred={vi.fn()}><TransferRowAction entity="lead" recordId={ref.record_id} code="OWNER"/></TransferTools>);
 expect(await screen.findByRole("button",{name:"Transfer"})).toBeEnabled();
});

it("uses identical shared transfer queries and exact columns for both routes",async()=>{
 const first=render(<MemoryRouter><TransferredPage/></MemoryRouter>);
 await screen.findByText("No incoming or outgoing transfers.");
 const query=mocks.request.mock.calls.find(([path])=>path.includes("active_only=true"))![0];
 expect(screen.getAllByRole("columnheader").map(item=>item.textContent)).toEqual(["Date","Loan Type","Bank / NBFC","CX Name","CX Number","Today Case Status","Employee Name","Next Follow-up","Re-Eligible Date","Actions"]);
 first.unmount();mocks.request.mockClear();
 render(<MemoryRouter><TransferredPage daily/></MemoryRouter>);
 await screen.findByText("No incoming or outgoing transfers.");
 expect(mocks.request).toHaveBeenCalledWith(query, expect.objectContaining({signal:expect.any(AbortSignal)}));
 expect(screen.getByRole("button",{name:"All transfer history"})).toBeEnabled();
});

it("does not show a previous filter's records or totals and aborts its read", async () => {
 const oldRow={id:"old-transfer",...ref,customer_name:"Previous customer",direction:"Incoming",status:"accepted",created_at:"2026-12-08T10:00:00Z"};
 mocks.request.mockImplementation(async(url:string)=>({items:[{...oldRow,customer_name:url.includes("search=New")?"New customer":"Previous customer"}],total:60}));
 render(<MemoryRouter><TransferredPage/></MemoryRouter>);
 await screen.findByText("Previous customer");
 const signal=mocks.request.mock.calls.find(([path])=>path.includes("active_only=true"))![1].signal as AbortSignal;
 fireEvent.change(screen.getByLabelText("Search lead code, customer or permitted mobile"),{target:{value:"New"}});
 expect(screen.queryByText("Previous customer")).not.toBeInTheDocument();
 expect(screen.queryByText(/Showing.*60/)).not.toBeInTheDocument();
 expect(signal.aborted).toBe(true);
 await screen.findByText("New customer");
 expect(screen.queryByText("Previous customer")).not.toBeInTheDocument();
});
