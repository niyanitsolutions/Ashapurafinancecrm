import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { AuthPageLayout } from "@/features/auth/components/AuthPageLayout";
import { PinAuthPanel } from "@/features/auth/components/PinAuthPanel";
import { LoginForm } from "@/features/auth/components/LoginForm";


import { useAuth } from "@/features/auth/useAuth";
import { resolvePartnerLink } from "@/features/referral_partner_management/portalApi";
import { referralToken, referralError as getReferralError } from "@/features/referral_partner_management/referralContext";
import { ErrorBanner } from "@/features/auth/components/ErrorBanner";
import "@/features/customer/portal.css";
import { Icon } from "@/theme/icons";

export function LoginPage() {
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const returnTo = searchParams.get("return");
  const navigate = useNavigate();
  const {role,logout} = useAuth();
  const token = referralToken(returnTo);
  const [referral,setReferral]=useState<{product_name:string}|null>(null);
  const [referralError,setReferralError]=useState<string|null>(null);
  useEffect(()=>{let current=true;setReferral(null);setReferralError(null);if(token)resolvePartnerLink(token).then(row=>{if(current)setReferral(row);}).catch(e=>{if(current)setReferralError(getReferralError(e));});return()=>{current=false;};},[token]);
  const returnQuery = returnTo ? `?return=${encodeURIComponent(returnTo)}` : "";
  const infoMessage = (location.state as { message?: string } | null)?.message ?? null;
  // Query-based modes survive refresh and browser history; each mounts a fresh form.
  const [legacyCustomer, setLegacyCustomer] = useState(false);
  const mode = searchParams.get("mode");
  const activeTab = mode === "employee" || mode === "partner" ? mode : "customer";
  function selectMode(next: string) {
    setLegacyCustomer(false);
    const params = new URLSearchParams(searchParams);
    if (next === "customer") params.delete("mode"); else params.set("mode",next);
    navigate({pathname:"/login",search:params.toString()});
  }

  return (
    <AuthPageLayout navigation={<>{["customer","employee","partner"].filter(value=>value!==activeTab).map(value=><button key={value} type="button" aria-pressed={activeTab===value} className={`ashapura-mode ashapura-mode-${value}`} onClick={()=>selectMode(value)}><Icon name={value==="partner"?"referral":value==="employee"?"employees":"user"}/>{value==="customer"?"Customer":value==="employee"?"Employee":"Partner"}</button>)}</>}>
      <h2 aria-label={activeTab==="employee"?"Employee Login":activeTab==="partner"?"Partner Login":"Customer Login"} className="login-welcome mb-4 text-center text-lg font-semibold text-primary animate-fade-in">
        Welcome to Ashapura
      </h2>
      <p className="ashapura-login-subtitle">Sign in to manage your loan journey.</p>
      {infoMessage && <p role="status" className={activeTab==="customer"?"mb-4 rounded-lg border border-sky-300 bg-sky-50 p-3 text-sm text-sky-900":"mb-4 text-sm text-white/60 text-center"}>{infoMessage}</p>}
      {token && activeTab==="customer" && <section className="customer-auth-feedback mb-4">
        <ErrorBanner message={referralError}/>{!referral && !referralError && <p role="status">Checking referral...</p>}
        {referralError && <Link to="/login" className="font-semibold underline">Open normal Customer Login</Link>}
        {role && <button type="button" className="mt-3 underline" onClick={async()=>{await logout();navigate(`/login?return=${encodeURIComponent(returnTo!)}`,{replace:true});}}>{role==="customer"?"Use a different Customer account":"Sign out to use Customer Login"}</button>}
        {role==="customer" && referral && <button type="button" className="mt-3 rounded-lg bg-primary px-4 py-2 text-white disabled:opacity-50" onClick={()=>navigate(returnTo!)}>Continue with current Customer account</button>}
      </section>}
      <div key={`form-${activeTab}`}>
      {activeTab!=="customer" ? <>
        <LoginForm hidden={false} idPrefix={activeTab==="employee"?"internal":"partner"}
          expectedRoles={activeTab==="employee"?["owner","employee"]:["referral_partner"]}
          loginContext={activeTab} wrongRoleMessage={`This account cannot use ${activeTab} login.`}
          returnTo={token?null:returnTo} returnQuery={token?"":returnQuery}/>
      </> : <fieldset disabled={!!token && (!referral || !!role)}>
        {!legacyCustomer ? <PinAuthPanel returnTo={returnTo} onLegacy={()=>setLegacyCustomer(true)}/> : <>
          <button type="button" className="mb-4 text-primary" onClick={()=>setLegacyCustomer(false)}>Use customer PIN sign-in</button>
          <div className="customer-auth-feedback"><LoginForm hidden={false} idPrefix="customer" expectedRoles={["customer"]} loginContext="customer"
            wrongRoleMessage="Use the Employee or Partner button for this account." returnTo={returnTo} returnQuery={returnQuery} showCreateAccount/></div>
        </>}
      </fieldset>}
      </div>
    </AuthPageLayout>
  );
}
