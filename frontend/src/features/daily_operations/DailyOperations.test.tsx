import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DailyOperationsPage } from "./DailyOperationsPage";
import { RecordForm } from "./RecordForm";
import { TransferCentre } from "./TransferCentre";
import { NAV_SECTIONS } from "@/components/layout/navConfig";

const mocks = vi.hoisted(() => ({ list: vi.fn(), save: vi.fn(), getLookups: vi.fn(), request: vi.fn(), download: vi.fn().mockResolvedValue(undefined), can: vi.fn(() => true) }));
vi.mock("@/features/auth/useAuth", () => ({ useAuth: () => ({ userId: "isolated-test-user" }) }));
vi.mock("@/features/access_control/usePermissions", () => ({ usePermissions: () => ({ can: mocks.can, isOwner: true, loading: false }) }));
vi.mock("@/shared/api/client", async importOriginal => ({ ...await importOriginal<typeof import("@/shared/api/client")>(), apiRequest: mocks.request }));
vi.mock("./api", async importOriginal => ({ ...await importOriginal<typeof import("./api")>(), listRecords: mocks.list, saveRecord: mocks.save, getLookups: mocks.getLookups, download: mocks.download }));

function mount(component: React.ReactNode, initialEntries = ["/"]) {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={initialEntries}>{component}</MemoryRouter></QueryClientProvider>);
}
beforeEach(() => { vi.clearAllMocks(); mocks.request.mockResolvedValue(["FOLLOW UP PENDING","NEXT FOLLOW UP","DISBURSE","REJECTED WITH REASON"].map((name,index)=>({id:String(index),value:name,name,color:"#FFF0C2",display_order:index,is_system:true,is_active:true}))); mocks.can.mockReturnValue(true); mocks.list.mockResolvedValue({ items: [], total: 0 }); mocks.getLookups.mockResolvedValue({ self_id: "synthetic-user", employees: [], leads: [], cases: [] }); });

describe("daily operations", () => {
  it("coalesces employee-name typing without losing a concurrent date filter", async () => {
    mount(<DailyOperationsPage area="issues" />);
    await screen.findByText(/No records match these filters/);
    const employee = screen.getByLabelText("Employee name",{exact:true});
    fireEvent.change(employee,{target:{value:"T"}});
    fireEvent.change(employee,{target:{value:"Team"}});
    fireEvent.change(screen.getByLabelText("From date",{exact:true}),{target:{value:"01/10/2026"}});
    expect(mocks.list).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(mocks.list).toHaveBeenCalledTimes(2));
    expect(mocks.list.mock.calls[1][1]).toContain("employee_name=Team");
    expect(mocks.list.mock.calls[1][1]).toContain("date_from=2026-10-01");
  });
  it("debounces search, cancels obsolete reads and never displays another search's rows", async () => {
    let finishOld!: (value: unknown) => void;
    mocks.list.mockReturnValueOnce(new Promise(resolve => { finishOld = resolve; }));
    const view = mount(<DailyOperationsPage area="follow-ups" />);
    await waitFor(() => expect(mocks.list).toHaveBeenCalledTimes(1));
    const firstSignal = mocks.list.mock.calls[0][2] as AbortSignal;
    mocks.list.mockResolvedValue({items:[{id:"new",customer_name:"Final result"}],total:1});
    const input = screen.getByLabelText("Search",{exact:true});
    fireEvent.change(input,{target:{value:"V"}});
    fireEvent.change(input,{target:{value:"Vi"}});
    fireEvent.change(input,{target:{value:"Vijay"}});
    expect(firstSignal.aborted).toBe(true);
    expect(screen.queryByText("Previous result")).not.toBeInTheDocument();
    expect(mocks.list).toHaveBeenCalledTimes(1);
    await screen.findByText("Final result");
    expect(mocks.list).toHaveBeenCalledTimes(2);
    expect(mocks.list.mock.calls[1][1]).toContain("search=Vijay");
    await act(async () => finishOld({items:[{id:"old",customer_name:"Previous result"}],total:1}));
    expect(screen.queryByText("Previous result")).not.toBeInTheDocument();
    view.unmount();
  });
  it("starts secondary badge counts after the initial record request settles", async () => {
    let finish!: (value: {items: {id: string; customer_name: string}[]; total: number}) => void;
    mocks.list.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    mount(<DailyOperationsPage area="follow-ups" />);
    await waitFor(() => expect(mocks.list).toHaveBeenCalled());
    expect(mocks.getLookups).not.toHaveBeenCalled();
    expect(mocks.request.mock.calls.some(([url]) => String(url).includes("follow-up-counts"))).toBe(false);
    await act(async () => finish({items: [{id: "priority", customer_name: "First useful records"}], total: 1}));
    expect(await screen.findByText("First useful records")).toBeInTheDocument();
    await waitFor(() => expect(mocks.request.mock.calls.some(([url]) => String(url).includes("follow-up-counts"))).toBe(true));
    await waitFor(() => expect(mocks.getLookups).toHaveBeenCalled());
  });
  it.each([
    ["FOLLOW UP PENDING", "#FFF0C2"], ["NEXT FOLLOW UP", "#DCEBFF"],
    ["DISBURSE", "#D9F5E3"], ["REJECTED WITH REASON", "#FFE0E0"],
  ])("colors the whole %s row and retains its label", async (status, color) => {
    mocks.request.mockResolvedValue([{id:status,value:status,name:status,color,is_active:true}]);
    mocks.list.mockResolvedValue({ items: [{ id: "row", status, customer_name: "Synthetic Customer" }], total: 1 });
    mount(<DailyOperationsPage area="follow-ups" />);
    const row = (await screen.findByText("Synthetic Customer")).closest("tr")!;
    await waitFor(()=>expect(row).toHaveStyle({backgroundColor:color}));
    expect(screen.queryByRole("columnheader",{name:"CUSTOMER INTEREST STATUS"})).not.toBeInTheDocument();
    expect(screen.queryByRole("columnheader",{name:"FOLLOW PENDING"})).not.toBeInTheDocument();
    expect(screen.queryByRole("button",{name:"Details"})).not.toBeInTheDocument();
    fireEvent.click(within(row).getByRole("button",{name:"History"}));
    expect(within(await screen.findByRole("dialog")).getAllByText(new RegExp(status)).length).toBeGreaterThan(0);
  });
  it("opens separate session history from a daily summary", async () => {
    mocks.list.mockResolvedValue({ items: [{ id: "user:2026-10-26", recorded_seconds: 9000, status: "active", sessions: [{ id: "family1", recorded_seconds: 3600, status: "logged_out", end_reason: "manual_logout" }] }], total: 1 });
    mount(<DailyOperationsPage area="sessions" />);
    expect(await screen.findByText("2h 30m")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Session history" }));
    expect(await screen.findByText(/Manual Logout/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Correct session" })).toBeInTheDocument();
  });
  it("uses the server business month as the visible default", async () => {
    mocks.list.mockResolvedValue({ items: [], total: 0, month: "2026-10", business_timezone: "Asia/Kolkata" });
    mount(<DailyOperationsPage area="sessions" />);
    await waitFor(() => expect(screen.getByLabelText("Month")).toHaveValue("2026-10"));
    expect(screen.getByLabelText("Employee name")).toBeInTheDocument();
    expect(screen.getByText("More filters")).toBeInTheDocument();
  });
  it("restores the URL month and preserves employee filtering while resetting pagination", async () => {
    mount(<DailyOperationsPage area="sessions" />, ["/?month=2026-10&employee_name=Synthetic&page=3"]);
    await waitFor(() => expect(mocks.list).toHaveBeenCalledWith("sessions", expect.stringContaining("page=3"), expect.any(AbortSignal)));
    expect(screen.getByLabelText("Month")).toHaveValue("2026-10");
    fireEvent.change(screen.getByLabelText("Month"), { target: { value: "2026-09" } });
    await waitFor(() => {
      const query = new URLSearchParams(mocks.list.mock.lastCall![1]);
      expect(query.get("month")).toBe("2026-09");
      expect(query.get("employee_name")).toBe("Synthetic");
      expect(query.get("page")).toBe("1");
    });
    fireEvent.click(screen.getByRole("button", { name: "CSV" }));
    await waitFor(() => expect(mocks.download).toHaveBeenCalledWith(expect.stringContaining("month=2026-09"), "sessions.csv"));
  });
  it("does not add a Month control or forward attendance month to other tabs", async () => {
    mount(<DailyOperationsPage area="follow-ups" />, ["/?month=2026-09"]);
    await screen.findByText(/No records match/);
    expect(screen.queryByLabelText("Month")).not.toBeInTheDocument();
    expect(new URLSearchParams(mocks.list.mock.lastCall![1]).has("month")).toBe(false);
  });
  it("adds one Daily Update navigation entry and preserves CRM sections", () => {
    const daily = NAV_SECTIONS.flatMap(section => section.items).filter(item => item.to.startsWith("/daily-operations"));
    expect(daily).toHaveLength(1);
    expect(daily[0].label).toBe("Daily Update");
    expect(NAV_SECTIONS.flatMap(section => section.items).some(item => item.label === "Leads")).toBe(true);
  });
  it("renders empty state and sends search and date filters", async () => {
    mount(<DailyOperationsPage area="follow-ups" />);
    expect(await screen.findByText(/No records match these filters/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Search"), { target: { value: "document" } });
    fireEvent.change(screen.getByLabelText("From date"), { target: { value: "01/10/2026" } });
    await waitFor(() => expect(mocks.list).toHaveBeenLastCalledWith("follow-ups", expect.stringContaining("date_from=2026-10-01"), expect.any(AbortSignal)));
  });
  it("shows permission denial and does not request records", async () => {
    mocks.can.mockReturnValue(false); mount(<DailyOperationsPage area="issues" />);
    expect(screen.getByRole("alert")).toHaveTextContent("permission"); expect(mocks.list).not.toHaveBeenCalled();
  });
  it("shows loading and safe server error with retry", async () => {
    mocks.list.mockRejectedValue(new Error("Service unavailable")); mount(<DailyOperationsPage area="issues" />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading");
    expect(await screen.findByRole("alert")).toHaveTextContent("Service unavailable");
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });
  it("requires rejection reasons and due dates in status-dependent forms", async () => {
    mount(<RecordForm area="follow-ups" onSaved={vi.fn()} onCancel={vi.fn()} />);
    expect(screen.getByLabelText("Next follow-up date")).toBeRequired();
    await screen.findByRole("option",{name:"REJECTED WITH REASON"});
    fireEvent.change(screen.getByLabelText("Follow-up status"), { target: { value: "REJECTED WITH REASON" } });
    expect(screen.getByLabelText("Rejection reason")).toBeRequired();
    expect(screen.queryByLabelText("Next follow-up date")).not.toBeInTheDocument();
  });
  it("shows issue resolution validation and handles save errors", async () => {
    mocks.save.mockRejectedValue(new Error("Concurrent update"));
    mount(<RecordForm area="issues" record={{ id: "synthetic-record", version: 1, status: "OPEN", priority: "medium" }} onSaved={vi.fn()} onCancel={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Inquiry or issue"), { target: { value: "Internal test" } });
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "RESOLVED" } });
    expect(screen.getByLabelText("Resolution notes")).toBeRequired();
    fireEvent.change(screen.getByLabelText("Resolution notes"), { target: { value: "Resolved in test" } });
    fireEvent.submit(screen.getByRole("button", { name: "Save changes" }).closest("form")!);
    expect(await screen.findByRole("alert")).toHaveTextContent("Concurrent update");
  });
  it("previews row errors and requires confirmation before committing", async () => {
    mocks.request.mockResolvedValueOnce({ id: "isolated-preview", policy: "Atomic rows", rows: [{ row: 2, values: { date: "2026-10-25" }, errors: [] }, { row: 3, values: {}, errors: [{ column: "FOLLOW PENDING", message: "Required" }] }] }).mockResolvedValueOnce({ inserted: 1, updated: 0, skipped: 0, rejected: 1, errors: [] });
    mount(<TransferCentre />);
    fireEvent.change(screen.getByLabelText("Upload CSV or XLSX"), { target: { files: [new File(["DATE"], "test.csv", { type: "text/csv" })] } });
    fireEvent.click(screen.getByRole("button", { name: "Validate & preview" }));
    expect(await screen.findByText("FOLLOW PENDING: Required")).toBeInTheDocument();
    const confirm = screen.getByRole("button", { name: "Confirm import" }); expect(confirm).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox", { name: /I reviewed these rows/ })); expect(confirm).toBeEnabled(); fireEvent.click(confirm);
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Inserted: 1"));
  });
});


it("shows all six backend counts in order and refreshes them after a transfer",async()=>{
 const original=mocks.request.getMockImplementation()!;let transferred=4;
 mocks.request.mockImplementation((path:string,...args:unknown[])=>path.includes("/follow-up-counts")?Promise.resolve({normal:25,transferred,reeligible:6,disburse:3,topup:2,rejected:5}):original(path,...args));
 mount(<DailyOperationsPage area="follow-ups"/>);
 await waitFor(()=>expect(screen.getByLabelText("normal count")).toHaveTextContent("25"));
 const names=["Daily Follow-up Data","Transferred","Re-Eligible","Disburse","Top-up","Rejected"];
 const values=[25,4,6,3,2,5];
 names.forEach((name,index)=>expect(screen.getByRole("button",{name})).toHaveTextContent(String(values[index])));
 for(let i=1;i<names.length;i++)expect(screen.getByRole("button",{name:names[i-1]}).compareDocumentPosition(screen.getByRole("button",{name:names[i]}))&Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
 transferred=5;act(()=>window.dispatchEvent(new Event("afs-work-transfer-changed")));
 await waitFor(()=>expect(screen.getByLabelText("transferred count")).toHaveTextContent("5"));
});

it("reports unavailable counts without inventing zero badges",async()=>{
 const original=mocks.request.getMockImplementation()!;
 mocks.request.mockImplementation((path:string,...args:unknown[])=>path.includes("/follow-up-counts")?Promise.reject(new Error("Counts unavailable")):original(path,...args));
 mount(<DailyOperationsPage area="follow-ups"/>);
 await screen.findByText("Unable to load badge counts.");
 expect(screen.getByLabelText("normal count")).toHaveTextContent("!");
 expect(screen.getByRole("button",{name:"Retry counts"})).toBeEnabled();
});

it("calculates each Re-Eligible preset, preserves Custom, clears No, and persists only a confirmed save", async () => {
  vi.useFakeTimers({toFake:["Date"]}); vi.setSystemTime(new Date(2026,11,24,12));
  try {
    mocks.request.mockResolvedValue([{id:"re",value:"Re-Eligible",name:"Re-Eligible",is_active:true}]);
    mocks.save.mockResolvedValue({id:"record",version:2});
    const saved = vi.fn();
    mount(<RecordForm area="follow-ups" record={{id:"record",version:1,date:"2026-12-24",remarks_date:"2026-12-24",status:"Re-Eligible",bank:"Synthetic Bank",customer_name:"Synthetic",customer_number:"9000000000",remarks:"",reeligible_date:"2027-01-01"}} onSaved={saved} onCancel={()=>{}} />);
    await screen.findByRole("option", {name:"Re-Eligible"});
    const period=screen.getByLabelText("Re-Eligible duration");
    const getDate=()=>screen.getByLabelText("Re-Eligible Date");
    for(const [value,expected] of [["3","2027-03-24"],["6","2027-06-22"],["9","2027-09-20"],["12","2027-12-24"]]) {
      fireEvent.change(period,{target:{value}}); expect(getDate()).toHaveValue(expected.split("-").reverse().join("/")); expect(getDate()).toBeDisabled();
    }
    fireEvent.change(period,{target:{value:"custom"}}); expect(getDate()).not.toBeDisabled();
    fireEvent.change(getDate(),{target:{value:"29/02/2028"}});
    fireEvent.change(period,{target:{value:"custom"}}); expect(getDate()).toHaveValue("29/02/2028");
    fireEvent.change(getDate(),{target:{value:"31/02/2027"}});
    fireEvent.change(period,{target:{value:"no"}}); expect(getDate()).toHaveValue("");
    fireEvent.change(period,{target:{value:"9"}}); expect(getDate()).toHaveValue("20/09/2027");
    fireEvent.submit(screen.getByRole("button",{name:"Save changes"}).closest("form")!);
    expect(await screen.findByText("Remarks are required for Re-Eligible status.")).toBeInTheDocument();
    expect(mocks.save).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Today's case status / remarks"),{target:{value:"Review eligibility later"}});
    mocks.save.mockRejectedValueOnce(new Error("Save unavailable"));
    fireEvent.submit(screen.getByRole("button",{name:"Save changes"}).closest("form")!);
    await screen.findByText("Save unavailable"); expect(saved).not.toHaveBeenCalled(); expect(getDate()).toHaveValue("20/09/2027");
    fireEvent.submit(screen.getByRole("button",{name:"Save changes"}).closest("form")!);
    await waitFor(()=>expect(saved).toHaveBeenCalledTimes(1));
    expect(mocks.save).toHaveBeenLastCalledWith("follow-ups",expect.objectContaining({reeligible_period:"9",reeligible_date:"2027-09-20",remarks:"Review eligibility later"}),"record");
  } finally { vi.useRealTimers(); }
});

it("refetches the authoritative saved row before closing, preserving the active filter and page",async()=>{
  const original={id:"saved-row",version:1,date:"2026-12-23",remarks_date:"2026-12-23",due_date:"2026-12-23",status:"NEXT FOLLOW UP",customer_name:"Visible Customer",customer_number:"9000000000",bank:"Synthetic Bank",remarks:"Before"};
  mocks.list.mockResolvedValue({items:[original],total:250});
  mocks.request.mockImplementation((path:string)=>Promise.resolve(path.endsWith("/saved-row")?original:[]));
  mocks.save.mockImplementation(async()=>{mocks.list.mockResolvedValue({items:[{...original,version:2,due_date:"2026-12-25",remarks:"After saved"}],total:250});return {...original,version:2,due_date:"2026-12-25",remarks:"After saved"};});
  mount(<DailyOperationsPage area="follow-ups"/>,["/?page=2&search=Visible"]);
  await screen.findByText("Visible Customer");
  fireEvent.click(screen.getByRole("button",{name:"Edit"}));
  const dialog=await screen.findByRole("dialog");
  fireEvent.change(within(dialog).getByLabelText("Next follow-up date"),{target:{value:"25/12/2026"}});
  fireEvent.change(within(dialog).getByLabelText("Today's case status / remarks"),{target:{value:"After saved"}});
  fireEvent.submit(within(dialog).getByRole("button",{name:"Save changes"}).closest("form")!);
  await waitFor(()=>expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(screen.getByText("25/12/2026")).toBeInTheDocument();
  expect(screen.getByText("After saved")).toBeInTheDocument();
  expect(mocks.list).toHaveBeenLastCalledWith("follow-ups",expect.stringMatching(/page=2/),expect.any(AbortSignal));
  expect(mocks.list.mock.lastCall?.[1]).toContain("search=Visible");
});

it("consumes the dashboard employee ID and clears it when the employee name filter is edited",async()=>{
 mocks.getLookups.mockResolvedValue({self_id:"owner",employees:[{id:"employee-id",name:"Selected Analyst"}],leads:[],cases:[]});
 mount(<DailyOperationsPage area="follow-ups"/>,["/?employee=employee-id"]);
 await waitFor(()=>expect(screen.getByLabelText("Employee name")).toHaveValue("Selected Analyst"));
 expect(mocks.list.mock.lastCall?.[1]).toContain("employee=employee-id");
 fireEvent.change(screen.getByLabelText("Employee name"),{target:{value:"Other Analyst"}});
 await waitFor(()=>expect(mocks.list.mock.lastCall?.[1]).toContain("employee_name=Other+Analyst"));
 expect(mocks.list.mock.lastCall?.[1]).not.toContain("employee=employee-id");
});
