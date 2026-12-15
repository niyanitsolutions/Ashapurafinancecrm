import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { AuthPageLayout } from "@/features/auth/components/AuthPageLayout";
import { PinAuthPanel } from "@/features/auth/components/PinAuthPanel";
import { LoginForm } from "@/features/auth/components/LoginForm";
import { LoginTabs, type LoginTabKey } from "@/features/auth/components/LoginTabs";

import { useAuth } from "@/features/auth/useAuth";
import { resolvePartnerLink } from "@/features/referral_partner_management/portalApi";
import { referralToken, consentContext, setReferralConsent, referralError as getReferralError } from "@/features/referral_partner_management/referralContext";
import { ErrorBanner } from "@/features/auth/components/ErrorBanner";
import "@/features/customer/portal.css";

const INTERNAL_ROLES = ["owner", "employee", "referral_partner"] as const;
const CUSTOMER_ROLES = ["customer"] as const;

const TAB_HEADINGS: Record<LoginTabKey, string> = {
  internal: "Employee / Partner Login",
  customer: "Customer Login",
};

// The single authentication surface for every role and every entry point (Owner, Employee,
// Referral Partner, Customer; normal navigation, an expired secure link, an idle-timeout
// auto-logout, a completed registration/password-reset) — none of those render their own
// login form; they all land here and pass `?return=<path>` when they need the user sent
// somewhere other than HomeRedirect's default role routing after authenticating.
//
// Split into two tabs (Employee/Partner vs Customer) purely as a UI/UX distinction — the
// customer tab uses PIN endpoints; internal roles keep password login. The
// forms are always mounted, just hidden
// via CSS when inactive, so switching tabs never loses what the user already typed.
export function LoginPage() {
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const returnTo = searchParams.get("return");
  const navigate = useNavigate();
  const {role,logout} = useAuth();
  const token = referralToken(returnTo);
  const [referral,setReferral]=useState<{product_name:string}|null>(null);
  const [referralError,setReferralError]=useState<string|null>(null);
  const [consent,setConsent]=useState(()=>token ? !!consentContext(token):false);
  useEffect(()=>{let current=true;setReferral(null);setReferralError(null);setConsent(token?!!consentContext(token):false);if(token)resolvePartnerLink(token).then(row=>{if(current)setReferral(row);}).catch(e=>{if(current)setReferralError(getReferralError(e));});return()=>{current=false;};},[token]);
  const returnQuery = returnTo ? `?return=${encodeURIComponent(returnTo)}` : "";
  const infoMessage = (location.state as { message?: string } | null)?.message ?? null;
  // Customer is the default tab: the overwhelming majority of logins are customers, and a
  // secure application link (/apply/:secureCode) only ever sends a Customer here. Staff
  // switch to "Employee / Partner" once; the tab switcher keeps whatever each form already
  // has typed (hidden via CSS, never unmounted).
  const [legacyCustomer, setLegacyCustomer] = useState(false);
  const [activeTab, setActiveTab] = useState<LoginTabKey>("customer");

  return (
    <AuthPageLayout>
      <LoginTabs active={activeTab} onChange={setActiveTab} />
      <h2 key={activeTab} className="mt-6 mb-6 text-lg font-semibold text-white animate-fade-in">
        {TAB_HEADINGS[activeTab]}
      </h2>
      {infoMessage && <p role="status" className={activeTab==="customer"?"mb-4 rounded-lg border border-sky-300 bg-sky-50 p-3 text-sm text-sky-900":"mb-4 text-sm text-white/60 text-center"}>{infoMessage}</p>}
      {token && <section className="customer-auth-feedback mb-4 rounded-xl border border-orange-300 bg-orange-50 p-4 text-slate-900">
        <ErrorBanner message={referralError}/>{!referral && !referralError && <p role="status">Checking referral...</p>}
        {referral && <><p className="mb-3 font-semibold">Selected product: {referral.product_name}</p><label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={consent} onChange={event=>{setConsent(event.target.checked);setReferralConsent(token,event.target.checked);}}/>I authorize AFS and the referring Partner to process and review the information and documents I provide for this application.</label></>}
        {referralError && <Link to="/login" className="font-semibold underline">Open normal Customer Login</Link>}
        {role && <button type="button" className="mt-3 underline" onClick={async()=>{await logout();navigate(`/login?return=${encodeURIComponent(returnTo!)}`,{replace:true});}}>{role==="customer"?"Use a different Customer account":"Sign out to use Customer Login"}</button>}
        {role==="customer" && referral && <button type="button" className="mt-3 rounded-lg bg-primary px-4 py-2 text-white disabled:opacity-50" disabled={!consent} onClick={()=>navigate(returnTo!)}>Continue with current Customer account</button>}
      </section>}
      <fieldset disabled={!!token && (!referral || !consent || !!role)}>
      <LoginForm
        hidden={activeTab !== "internal"}
        idPrefix="internal"
        expectedRoles={INTERNAL_ROLES}
        wrongRoleMessage="This account belongs to a Customer. Please use Customer Login."
        returnTo={returnTo}
        returnQuery={returnQuery}
      />
      <div hidden={activeTab !== "customer" || legacyCustomer}>
        <PinAuthPanel returnTo={returnTo} onLegacy={() => setLegacyCustomer(true)} />
      </div>
      {activeTab === "customer" && legacyCustomer && (
        <button type="button" className="mb-4 text-primary" onClick={() => setLegacyCustomer(false)}>Use customer PIN sign-in</button>
      )}
      <div className="customer-auth-feedback"><LoginForm
        hidden={activeTab !== "customer" || !legacyCustomer}
        idPrefix="customer"
        expectedRoles={CUSTOMER_ROLES}
        wrongRoleMessage="This account belongs to an internal user. Please use Employee / Partner Login."
        returnTo={returnTo}
        returnQuery={returnQuery}
        showCreateAccount
      /></div></fieldset>
    </AuthPageLayout>
  );
}
