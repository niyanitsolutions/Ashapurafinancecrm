import {fireEvent,render,screen,waitFor} from "@testing-library/react";
import {MemoryRouter,Route,Routes} from "react-router-dom";
import {beforeEach,expect,it,vi} from "vitest";
import {PartnerLinkPage} from "./PartnerLinkPage";
import {setReferralConsent} from "../referralContext";
import * as api from "../portalApi";
const state=vi.hoisted(()=>({role:null as string|null}));
vi.mock("@/features/auth/useAuth",()=>({useAuth:()=>({role:state.role,userId:"customer",isBootstrapping:false})}));
vi.mock("../portalApi",()=>({claimPartnerLink:vi.fn(),resolvePartnerLink:vi.fn()}));
beforeEach(()=>{sessionStorage.clear();state.role=null;vi.clearAllMocks();vi.mocked(api.resolvePartnerLink).mockResolvedValue({product_name:"Personal Loan",expires_at:"future",status:"active"});vi.mocked(api.claimPartnerLink).mockResolvedValue({application_id:"canonical"});});
function mount(){render(<MemoryRouter initialEntries={["/partner-apply/token"]}><Routes><Route path="/partner-apply/:token" element={<PartnerLinkPage/>}/><Route path="/login" element={<p>Customer Login direct</p>}/><Route path="/portal/applications/:id" element={<p>Canonical application</p>}/></Routes></MemoryRouter>);}
it("opens login directly without a referral landing page",async()=>{mount();await screen.findByText("Customer Login direct");expect(api.claimPartnerLink).not.toHaveBeenCalled();expect(screen.queryByText("Customer Application Referral")).not.toBeInTheDocument();});
it("claims only after customer authentication and explicit token consent",async()=>{state.role="customer";setReferralConsent("token",true);mount();await screen.findByText("Canonical application");expect(api.claimPartnerLink).toHaveBeenCalledWith("token",expect.any(String),true);});
it("rejects an invalid link before attaching attribution",async()=>{const {ApiError}=await import("@/shared/api/client");vi.mocked(api.resolvePartnerLink).mockRejectedValue(new ApiError("not_found","Referral link is unavailable or expired."));mount();await waitFor(()=>expect(screen.getByRole("alert")).toHaveTextContent("unavailable or expired"));expect(api.claimPartnerLink).not.toHaveBeenCalled();expect(screen.getByRole("link",{name:"Open normal Customer Login"})).toBeVisible();});

it("requires a separate authenticated consent step before application creation",async()=>{state.role="customer";mount();await screen.findByRole("heading",{name:"Authorize referral application"});expect(api.claimPartnerLink).not.toHaveBeenCalled();const button=screen.getByRole("button",{name:"Continue Application"});expect(button).toBeDisabled();fireEvent.click(screen.getByRole("checkbox"));fireEvent.click(button);await screen.findByText("Canonical application");expect(api.claimPartnerLink).toHaveBeenCalledWith("token",expect.any(String),true);});
