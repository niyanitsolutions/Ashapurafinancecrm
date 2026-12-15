import {render,screen,waitFor,within} from "@testing-library/react";
import {MemoryRouter} from "react-router-dom";
import {beforeEach,expect,it,vi} from "vitest";
import {LoginPage} from "./LoginPage";
import {consentContext} from "@/features/referral_partner_management/referralContext";
import * as api from "@/features/referral_partner_management/portalApi";
vi.mock("@/features/auth/useAuth",()=>({useAuth:()=>({role:null,setSession:vi.fn()})}));
vi.mock("@/features/auth/pinApi",()=>({pinPolicy:async()=>({mode:"enrollment"})}));
vi.mock("@/features/referral_partner_management/portalApi",()=>({resolvePartnerLink:vi.fn()}));
function pin(){return within(document.querySelector(".customer-pin-panel") as HTMLElement);}
beforeEach(()=>{sessionStorage.clear();vi.mocked(api.resolvePartnerLink).mockResolvedValue({product_name:"Personal Loan",status:"active",expires_at:"future"});});
it("retains the referral return path without product information or invented consent",async()=>{
 render(<MemoryRouter initialEntries={["/login?return=%2Fpartner-apply%2Ftoken"]}><LoginPage/></MemoryRouter>);
 await waitFor(()=>expect(pin().getByRole("button",{name:"Log in"})).toBeEnabled());
 expect(screen.queryByText(/Selected product/)).not.toBeInTheDocument();
 expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
 expect(consentContext("token")).toBeNull();
 expect(pin().getByRole("link",{name:"Create New Account"})).toHaveAttribute("href","/register?return=%2Fpartner-apply%2Ftoken");
});
it("keeps invalid referrals disabled and offers normal login without attribution",async()=>{const {ApiError}=await import("@/shared/api/client");vi.mocked(api.resolvePartnerLink).mockRejectedValue(new ApiError("not_found","Referral link is unavailable or expired."));render(<MemoryRouter initialEntries={["/login?return=%2Fpartner-apply%2Fexpired"]}><LoginPage/></MemoryRouter>);await waitFor(()=>expect(screen.getByRole("alert")).toHaveTextContent("unavailable or expired"));expect(pin().getByRole("button",{name:"Log in"})).toBeDisabled();expect(screen.getByRole("link",{name:"Open normal Customer Login"})).toHaveAttribute("href","/login");});
