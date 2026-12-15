import {fireEvent,render,screen,waitFor,within} from "@testing-library/react";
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
it("preserves referral consent through refresh and the existing registration link",async()=>{
 const first=render(<MemoryRouter initialEntries={["/login?return=%2Fpartner-apply%2Ftoken"]}><LoginPage/></MemoryRouter>);await screen.findByText("Selected product: Personal Loan");expect(pin().getByRole("button",{name:"Log in"})).toBeDisabled();fireEvent.click(screen.getByLabelText(/I authorize AFS and the referring Partner/));expect(consentContext("token")).not.toBeNull();expect(pin().getByRole("button",{name:"Log in"})).toBeEnabled();expect(pin().getByRole("link",{name:"Create New Account"})).toHaveAttribute("href","/register?return=%2Fpartner-apply%2Ftoken");first.unmount();render(<MemoryRouter initialEntries={["/login?return=%2Fpartner-apply%2Ftoken"]}><LoginPage/></MemoryRouter>);await screen.findByText("Selected product: Personal Loan");expect(screen.getByLabelText(/I authorize AFS and the referring Partner/)).toBeChecked();
});
it("keeps invalid referrals disabled and offers normal login without attribution",async()=>{const {ApiError}=await import("@/shared/api/client");vi.mocked(api.resolvePartnerLink).mockRejectedValue(new ApiError("not_found","Referral link is unavailable or expired."));render(<MemoryRouter initialEntries={["/login?return=%2Fpartner-apply%2Fexpired"]}><LoginPage/></MemoryRouter>);await waitFor(()=>expect(screen.getByRole("alert")).toHaveTextContent("unavailable or expired"));expect(pin().getByRole("button",{name:"Log in"})).toBeDisabled();expect(screen.getByRole("link",{name:"Open normal Customer Login"})).toHaveAttribute("href","/login");});
