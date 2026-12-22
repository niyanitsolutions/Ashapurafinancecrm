import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { StaffAddCustomer } from "./pages/StaffAddCustomer";
import { ApplicationPage } from "./pages/ApplicationPage";
import { PartnerReferralsPage } from "@/features/referral_partner_management/pages/PartnerReferralsPage";
import { PartnerLinkPage } from "@/features/referral_partner_management/pages/PartnerLinkPage";

const state = vi.hoisted(() => ({ product: "personal", role: "customer", schema: vi.fn(), create: vi.fn(), flush: vi.fn(), pinned: vi.fn() }));
const definitions = {
  personal: { id: "personal-v1", product_id: "personal", fields: [{key:"loan_amount",label:"Loan Amount",field_type:"number",required:true,section:"Basics"},{key:"upi_id",label:"UPI ID",field_type:"text",required:false,section:"Payment"},{key:"pan",label:"PAN",field_type:"text",required:true,section:"Identity"}], repeatable_groups: [], required_documents: [] },
  business: { id: "business-v1", product_id: "business", fields: [{key:"loan_amount",label:"Loan Amount",field_type:"number",required:true,section:"Basics"},{key:"upi_id",label:"UPI ID",field_type:"text",required:true,section:"Payment"},{key:"pan",label:"PAN",field_type:"text",required:false,hidden:true,section:"Identity"}], repeatable_groups: [], required_documents: [] },
  vehicle: { id: "vehicle-v1", product_id: "vehicle", fields: [{key:"loan_amount",label:"Loan Amount",field_type:"number",required:true,section:"Basics"},{key:"upi_id",label:"UPI ID",field_type:"text",required:false,hidden:true,section:"Payment"},{key:"pan",label:"PAN",field_type:"text",required:true,section:"Identity"}], repeatable_groups: [], required_documents: [] },
};
vi.mock("@/features/auth/useAuth", () => ({ useAuth: () => ({ role: state.role, userId: "dummy", registerPreLogoutFlush: state.flush, isBootstrapping: false }) }));
vi.mock("@/features/customer/usePortalRefresh", () => ({ usePortalRefresh: () => {} }));
vi.mock("@/features/customer/useApplicationTabLock", () => ({ useApplicationTabLock: () => ({status:"active",takeOver:vi.fn()}) }));
vi.mock("@/features/customer/pages/ProductSelectionPage", () => ({ ProductSelectionPage: ({onStaffSelect}: {onStaffSelect:(id:string)=>void}) => <>{["personal","business","vehicle"].map(id=><button key={id} onClick={()=>onStaffSelect(id)}>{id}</button>)}</> }));
vi.mock("@/features/referral_partner_management/partnerAccess", () => ({ usePartnerAccess: () => ({access:{allowed:true},loading:false}), REFERRAL_RESTRICTION:"Restricted" }));
vi.mock("@/features/referral_partner_management/portalApi", () => ({ referralProducts: async()=>[{id:"personal",name:"Personal Loan"},{id:"business",name:"Business Loan"},{id:"vehicle",name:"Vehicle Loan"}], createManualReferral:(...a:unknown[])=>state.create(...a), resolvePartnerLink:async()=>({product_id:state.product,product_name:"Dummy loan",partner_name:"Dummy partner"}), listReferrals:async()=>({data:[]}) }));
vi.mock("@/features/customer/api", async original => ({ ...await original<typeof import("./api")>(),
  getFormDefinition: (_category:string,product:string)=>state.schema(product),
  getApplicationFormDefinition:(id:string)=>state.pinned(id),
  getApplication:async()=>({id:"app",application_code:"APP",customer_id:null,lead_id:null,product_id:state.product,product_category:"loan",submission_source:"customer_portal",status:"draft",form_data:{},created_at:"2026-12-22",updated_at:"2026-12-22"}),
  getOwnCustomerProfile:async()=>null,listDocuments:async()=>[],
}));
beforeEach(()=>{
  vi.clearAllMocks();sessionStorage.clear();vi.spyOn(window,"scrollTo").mockImplementation(()=>{});state.role="customer";state.product="personal";
  state.schema.mockImplementation(async (id:keyof typeof definitions)=>definitions[id]);
  state.pinned.mockImplementation(async()=>definitions[state.product as keyof typeof definitions]);
  state.create.mockResolvedValue({id:"app"});
});
function mount(kind:string, product:keyof typeof definitions){
 state.product=product;state.role=kind==="staff"?"employee":kind==="partner"?"referral_partner":"customer";
 const path=kind==="staff"?"/leads":kind==="partner"?"/referral-portal/add-customer":kind==="link"?"/partner-apply/token":"/portal/applications/app";
 const component=kind==="staff"?<StaffAddCustomer onCreated={()=>{}}/>:kind==="partner"?<PartnerReferralsPage/>:kind==="link"?<PartnerLinkPage/>:<ApplicationPage/>;
 render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><RouterProvider router={createMemoryRouter([{path:kind==="portal"?"/portal/applications/:id":"*",element:component}],{initialEntries:[path]})}/></QueryClientProvider>);
}

it.each(["staff","partner","link","portal"].flatMap(kind=>(["personal","business","vehicle"] as const).map(product=>({kind,product}))))("$kind reads $product schema visibility and required flags",async({kind,product})=>{
 mount(kind,product);
 if(kind==="staff")fireEvent.click(screen.getByRole("button",{name:product}));
 if(kind==="partner")fireEvent.change(await screen.findByLabelText(/Loan Product/),{target:{value:product}});
 await screen.findByLabelText(/Loan Amount/);
 // Portal wizard advances through its configured sections; link preview includes all.
 if(kind==="portal"){
  fireEvent.change(screen.getByLabelText(/Full Name/),{target:{value:"Dummy"}});
  fireEvent.change(screen.getByLabelText(/Loan Amount/),{target:{value:"50000"}});
  fireEvent.click(screen.getByRole("button",{name:"Continue"}));
 }
 if(product==="vehicle")expect(screen.queryByLabelText(/UPI ID/)).not.toBeInTheDocument();
 else await screen.findByLabelText(/UPI ID/);
 if(product!=="vehicle") {
  const upi=screen.getByLabelText(/UPI ID/);if(product==="business")expect(upi).toBeRequired();else expect(upi).not.toBeRequired();
  if(kind==="portal"){if(product==="business")fireEvent.change(upi,{target:{value:"dummy@upi"}});fireEvent.click(screen.getByRole("button",{name:"Continue"}));}
 } else if(kind==="portal")fireEvent.click(screen.getByRole("button",{name:"Continue"}));
 if(product==="business")expect(screen.queryByLabelText(/^PAN/)).not.toBeInTheDocument();
 else expect(await screen.findByLabelText(/^PAN/)).toBeRequired();
});

it("clears product answers but preserves existing identity when Partner switches products",async()=>{
 mount("partner","personal");
 const picker=await screen.findByLabelText(/Loan Product/);fireEvent.change(picker,{target:{value:"personal"}});
 await screen.findByLabelText(/UPI ID/);fireEvent.change(screen.getByLabelText(/UPI ID/),{target:{value:"old@upi"}});
 fireEvent.change(screen.getByLabelText("Customer Name"),{target:{value:"Identity stays"}});
 fireEvent.change(picker,{target:{value:"business"}});
 await waitFor(()=>expect(screen.getByLabelText(/UPI ID/)).toHaveValue(""));
 expect(screen.getByLabelText(/UPI ID/)).toBeRequired();
 expect(screen.getByLabelText("Customer Name")).toHaveValue("Identity stays");
 expect(screen.queryByLabelText(/^PAN/)).not.toBeInTheDocument();
});
