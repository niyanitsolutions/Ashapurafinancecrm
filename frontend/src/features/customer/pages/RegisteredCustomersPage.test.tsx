import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { RegisteredCustomersPage } from "./RegisteredCustomersPage";
const mocks = vi.hoisted(()=>({role:"owner",api:vi.fn()}));
vi.mock("@/features/auth/useAuth",()=>({useAuth:()=>({role:mocks.role,userId:"owner"})}));
vi.mock("@/shared/api/client",async original=>({...await original<typeof import("@/shared/api/client")>(),apiRequest:mocks.api}));
const account={user_id:"111111111111111111111111",customer_id:"222222222222222222222222",customer_code:"AFS-CUS-000347",name:"Historical Customer",mobile:"9876543210",email:"old@example.com",created_at:"2020-01-01T00:00:00Z",status:"active",application_count:2,active_applications:1};
const impact={counts:{total:2,active:1,previously_deleted:1,draft:2,submitted:0,rejected:0,approved:0,disbursed:0,protected:0},applications:[],overview:{counts:{previously_deleted:1}},linked_applications:1,...account,eligible_applications:1,retained_applications:0,blocked_reason:null,warning:"Account and eligible applications move to Bin for 30 days."};
function mount(){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><MemoryRouter><RegisteredCustomersPage/></MemoryRouter></QueryClientProvider>);}
beforeEach(()=>{mocks.role="owner";mocks.api.mockReset();mocks.api.mockImplementation(async path=>path.includes("?")?{items:[account],total:21}:impact);});
it.each(["employee","customer","referral_partner"])("hides the page and does not fetch records for %s",role=>{mocks.role=role;mount();expect(screen.getByRole("alert")).toHaveTextContent("Owner access is required");expect(mocks.api).not.toHaveBeenCalled();});
it("fetches historical records, searches, paginates and refreshes without creating accounts",async()=>{
 mount();await screen.findByText(account.name);expect(screen.getByText("2 total / 1 active")).toBeVisible();
 fireEvent.change(screen.getByLabelText("Search by customer name, mobile or Customer ID"),{target:{value:"AFS-CUS-000347"}});
 await waitFor(()=>expect(mocks.api).toHaveBeenCalledWith(expect.stringContaining("search=AFS-CUS-000347")));
 await waitFor(()=>expect(screen.getByRole("button",{name:"Next page"})).toBeEnabled());fireEvent.click(screen.getByRole("button",{name:"Next page"}));await waitFor(()=>expect(mocks.api).toHaveBeenCalledWith(expect.stringContaining("page=2")));
 const before=mocks.api.mock.calls.length;fireEvent.click(screen.getByRole("button",{name:"Refresh"}));await waitFor(()=>expect(mocks.api.mock.calls.length).toBeGreaterThan(before));
 expect(mocks.api.mock.calls.every(([,options])=>!options)).toBe(true);
});
it("requires typed DELETE and cancel does not mutate anything",async()=>{
 mount();await screen.findByText(account.name);fireEvent.click(screen.getByRole("button",{name:"View Details / Delete Account"}));
 const dialog=within(screen.getByRole("dialog"));await dialog.findByText(/Applications linked: 2/);
 expect(dialog.getByRole("button",{name:"Delete Account"})).toBeDisabled();
 fireEvent.click(dialog.getByRole("button",{name:"Cancel"}));expect(mocks.api.mock.calls.every(([,options])=>!options)).toBe(true);
 fireEvent.click(screen.getByRole("button",{name:"View Details / Delete Account"}));
 fireEvent.change(await screen.findByLabelText("Type DELETE to move this account to Bin"),{target:{value:"DELETE"}});
 fireEvent.click(screen.getByRole("button",{name:"Delete Account"}));
 await waitFor(()=>expect(mocks.api).toHaveBeenCalledWith(`/registered-customers/${account.user_id}/delete`,{method:"POST",body:JSON.stringify({confirmation:"DELETE"})}));
});
it("adds a customer without a product or application payload and refreshes the list",async()=>{
 let created=false;mocks.api.mockImplementation(async(_path,options)=>{if(options?.method==="POST"){created=true;return{customer_code:"AFS-CUS-NEW",activation:"Create PIN with existing OTP flow"};}return{items:created?[account,{...account,user_id:"fresh",name:"New Customer",customer_code:"AFS-CUS-NEW"}]:[account],total:created?2:1};});
 mount();await screen.findByText(account.name);fireEvent.click(screen.getByRole("button",{name:"+ Add Customer"}));
 fireEvent.change(screen.getByLabelText("Customer Name"),{target:{value:"New Customer"}});fireEvent.change(screen.getByLabelText("Mobile Number"),{target:{value:"9800555555"}});
 fireEvent.click(screen.getByRole("button",{name:"Add Customer"}));
 await waitFor(()=>expect(mocks.api).toHaveBeenCalledWith("/registered-customers",{method:"POST",body:JSON.stringify({full_name:"New Customer",mobile:"9800555555",email:null})}));
 expect(await screen.findByText("New Customer")).toBeVisible();
});
