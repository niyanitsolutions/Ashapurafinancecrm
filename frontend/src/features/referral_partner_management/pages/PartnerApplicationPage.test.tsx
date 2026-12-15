import {QueryClient,QueryClientProvider} from "@tanstack/react-query";
import {render,screen,fireEvent,waitFor} from "@testing-library/react";
import {createMemoryRouter,RouterProvider} from "react-router-dom";
import {beforeEach,expect,it,vi} from "vitest";
import {PartnerApplicationPage} from "./PartnerApplicationPage";
import * as api from "../portalApi";
vi.mock("../portalApi",()=>({getReferral:vi.fn(),editReferral:vi.fn(),referralAction:vi.fn(),uploadReferralDocument:vi.fn()}));
vi.mock("../partnerAccess",()=>({usePartnerAccess:()=>({access:{allowed:true}})}));
vi.mock("@/features/auth/useAuth",()=>({useAuth:()=>({registerPreLogoutFlush:()=>()=>{}})}));
vi.mock("@/features/customer/useApplicationTabLock",()=>({useApplicationTabLock:()=>({status:"active",takeOver:vi.fn()})}));
const detail={id:"application",application_code:"APP-1",customer_id:"customer",product_id:"product",version:1,status:"draft",form_data:{loan_amount:100},created_at:"2026-01-01",updated_at:"2026-01-01",partner_attribution:{state:"draft",partner_id:"partner"},documents:[],form:{id:"schema",product_name:"Personal Loan",fields:[{key:"loan_amount",label:"Loan Amount",field_type:"number",required:true}],required_documents:[],repeatable_groups:[]}};
beforeEach(()=>{vi.resetAllMocks();vi.spyOn(window,"scrollTo").mockImplementation(()=>{});vi.mocked(api.getReferral).mockResolvedValue(detail as never);vi.mocked(api.editReferral).mockImplementation(async row=>({...row,version:2}));});
function mount(){render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><RouterProvider router={createMemoryRouter([{path:"/referral-portal/applications/:id",element:<PartnerApplicationPage/>},{path:"/referral-portal/referrals",element:<p>Referral list</p>}],{initialEntries:["/referral-portal/applications/application"]})}/></QueryClientProvider>);}
it("uses the customer wizard and saves the same referral with its observed version",async()=>{
 mount();const field=await screen.findByLabelText(/Loan Amount/);expect(screen.getByText("Application Progress")).toBeVisible();fireEvent.change(field,{target:{value:"200"}});fireEvent.click(screen.getByRole("button",{name:"Save and continue later"}));await screen.findByText("Referral list");expect(api.editReferral).toHaveBeenCalledWith(expect.objectContaining({id:"application",version:1,form_data:{loan_amount:200}}));expect(api.getReferral).toHaveBeenCalledWith("application");
});
it("keeps conflicting edits visible and offers reload instead of silently overwriting",async()=>{
 const {ApiError}=await import("@/shared/api/client");vi.mocked(api.editReferral).mockRejectedValue(new ApiError("conflict","Application changed. Reload before editing."));mount();fireEvent.change(await screen.findByLabelText(/Loan Amount/),{target:{value:"300"}});fireEvent.click(screen.getByRole("button",{name:"Save and continue later"}));await waitFor(()=>expect(screen.getByRole("alert")).toBeVisible());expect(screen.getByRole("button",{name:"Reload latest application and documents"})).toBeVisible();expect(screen.queryByText("Referral list")).not.toBeInTheDocument();
});

it("submits a manual draft to AFS with one confirmation in the shared wizard",async()=>{
 const manual={...detail,partner_attribution:{...detail.partner_attribution,origin:"manual"}};
 vi.mocked(api.getReferral).mockResolvedValue(manual as never);
 vi.mocked(api.referralAction).mockResolvedValue({...manual,status:"submitted",partner_attribution:{...manual.partner_attribution,state:"submitted_to_afs"}} as never);
 mount();await screen.findByLabelText(/Loan Amount/);
 fireEvent.click(screen.getByRole("button",{name:"Continue"}));
 await screen.findByRole("heading",{name:"Required Documents"});
 fireEvent.click(screen.getByRole("button",{name:"Continue"}));
 fireEvent.click(await screen.findByRole("button",{name:"Submit to AFS"}));
 expect(api.referralAction).not.toHaveBeenCalled();
 expect(screen.queryByRole("button",{name:"Submit for Partner Review"})).not.toBeInTheDocument();
 fireEvent.click(screen.getByRole("button",{name:"Confirm submission"}));
 await screen.findByText("Referral list");
 expect(api.referralAction).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({id:"application"}),"submit_to_afs");
});
