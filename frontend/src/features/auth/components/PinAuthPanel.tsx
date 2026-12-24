import { Modal } from "@/components/overlays/Modal";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { FormField } from "./FormField";
import { SubmitButton } from "./SubmitButton";
import { ErrorBanner } from "./ErrorBanner";
import { useAuth } from "../useAuth";
import { finishPin, loginPin, pinPolicy, startPin, verifyPinOtp, type Challenge, type Purpose } from "../pinApi";
import type { LoginResponse } from "../api";
import { ApiError } from "@/shared/api/client";
import { getErrorMessage } from "../errors";
import { Icon } from "@/theme/icons";
export function PinAuthPanel({ returnTo, onLegacy }: {
  returnTo: string | null;
  onLegacy: () => void;
}) {
  const active = useRef(true);
  useEffect(()=>{active.current=true;return()=>{active.current=false;};},[]);
  const { setSession } = useAuth();
  const navigate = useNavigate();
  const [mode, setMode] = useState<"login" | "start" | "verify" | "set" | "success">("login");
  const [policy, setPolicy] = useState<string | null>(null);
  const [mobile, setMobile] = useState("");
  const [pin, setPin] = useState("");
  const [showPin, setShowPin] = useState(false);
  const [confirm, setConfirm] = useState("");
  const [otp, setOtp] = useState("");
  const [purpose, setPurpose] = useState<Purpose>("FIRST_TIME_LOGIN");
  const [challenge, setChallenge] = useState<Challenge | null>(null);
  const [authorization, setAuthorization] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [offerRegistration, setOfferRegistration] = useState(false);
  const registrationParams = new URLSearchParams();
  if(/^[0-9]{10}$/.test(mobile)) registrationParams.set("mobile",mobile);
  if(returnTo) registrationParams.set("return",returnTo);
  const registrationPath = `/register${registrationParams.size ? `?${registrationParams}` : ""}`;
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const [resendAt, setResendAt] = useState(0);
  const [expiresAt, setExpiresAt] = useState(0);
  const [now, setNow] = useState(Date.now());
  useEffect(() => { pinPolicy().then(row => setPolicy(row.mode)).catch(() => setError("Unable to load sign-in policy. Refresh before continuing.")); }, []);
  useEffect(() => {
    if(mode !== "verify")
      return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [mode]);
  function authenticated(result: LoginResponse) {
    if (!active.current) return;
    setSession({ accessToken: result.access_token, refreshToken: result.refresh_token, role: result.role, userId: result.user_id, mustChangePassword: result.must_change_password });
    navigate(returnTo && /^\/(?!\/)/.test(returnTo) && !returnTo.includes("\\") ? returnTo : "/", { replace: true });
  }
  async function issue() {
    const row = await startPin(mobile, purpose);
    setChallenge(row);
    setResendAt(Date.now() + row.resend_after * 1000);
    setExpiresAt(Date.now() + row.expires_in * 1000);
    setNow(Date.now());
    setOtp("");
    setMode("verify");
  }
  async function act(action: () => Promise<void>) {
    if(lock.current)
      return;
    lock.current = true;
    setBusy(true);
    setError(null);
    try {
      await action();
    }
    catch(e) {
      setError(e instanceof ApiError && ["unauthorized", "invalid_credentials"].includes(e.code) ? e.message : getErrorMessage(e));
    }
    finally {
      lock.current = false;
      setBusy(false);
    }
  }
  async function submit() {
    await act(async () => {
      if(mode === "login") {
        try { authenticated(await loginPin(mobile, pin, null)); }
        catch(e) {
          if(e instanceof ApiError && ["unauthorized", "invalid_credentials"].includes(e.code)) setOfferRegistration(true);
          throw e;
        } finally { setPin(""); }
      }
      else if(mode === "start")
        await issue();
      else if(mode === "verify" && challenge) {
        const proof = await verifyPinOtp(mobile, purpose, challenge.challenge_id, otp);
        setAuthorization(proof.authorization);
        setOtp("");
        setPin("");
        setMode("set");
      }
      else if(mode === "set") {
        if(pin !== confirm) {
          setError("PIN confirmation does not match.");
          return;
        }
        const result = await finishPin(authorization, pin, confirm, null);
        setAuthorization("");
        setPin("");
        setConfirm("");
        if("access_token" in result)
          authenticated(result);
        else
          setMode("success");
      }
    });
  }
  function start(p: Purpose) {
    setShowPin(false);
    setPurpose(p);
    setMode("start");
    setError(null);
    setPin("");
    setConfirm("");
    setOtp("");
  }
  const title = mode === "login" ? "Sign in with PIN"
    : mode === "success" ? "PIN reset successful"
    : mode === "set" ? (purpose === "FIRST_TIME_LOGIN" ? "Create 4-digit PIN" : "Create new PIN")
    : mode === "verify" ? "Verify your mobile"
    : purpose === "FIRST_TIME_LOGIN" ? "First-time verification" : "Forgot PIN";
  function backToLogin() {
    setShowPin(false);
    setMode("login");
    setAuthorization("");
    setPin("");
    setConfirm("");
    setOtp("");
    setError(null);
  }
  return (
    <>
    {offerRegistration && <Modal open title="Need a customer account?" onClose={() => setOfferRegistration(false)}>
      <p className="mb-4 text-sm">Verify your mobile number to check account eligibility and create an account. Existing customers can use Forgot PIN.</p>
      <Link className="text-primary hover:underline" to={registrationPath}>Create New Account</Link>
      <button type="button" className="ml-4" onClick={() => setOfferRegistration(false)}>Cancel</button>
    </Modal>}
    <div className="customer-pin-panel">
      <h2 className={`mb-5 text-lg font-semibold ${mode === "login" ? "login-pin-heading" : ""}`}>{title}</h2>
      <ErrorBanner message={error} />
      {mode === "success" ? <>
        <p className="mb-4">Your previous PIN is no longer valid. Log in with your new PIN.</p>
        <button type="button" className="text-primary" onClick={backToLogin}>Return to login</button>
      </> : (
        <form onSubmit={e => { e.preventDefault(); void submit(); }}>
          {(mode === "login" || mode === "start") && (
            <FormField id="pin-mobile" label="Registered mobile number" required inputMode="numeric"
              placeholder="Enter mobile number"
              pattern="[0-9]{10}" maxLength={10} autoComplete="tel-national" disabled={busy}
              value={mobile} onChange={e => setMobile(e.target.value)} />
          )}
          {mode === "verify" && <>
            <p className="mb-3 text-sm">Code for {challenge?.masked_mobile}. {challenge?.message}</p>
            <FormField id="pin-otp" label="4-digit OTP" type="password" required inputMode="numeric"
              pattern="[0-9]{4}" maxLength={4} autoComplete="one-time-code" disabled={busy}
              value={otp} onChange={e => setOtp(e.target.value)} />
            <p className="mb-3 text-sm">
              {now >= expiresAt ? "Code expired. Request a new code."
                : `Code expires in ${Math.max(0, Math.ceil((expiresAt - now) / 60000))} minutes.`}
            </p>
            <button type="button" className="mb-4 text-primary disabled:opacity-50"
              disabled={busy || now < resendAt} onClick={() => void act(issue)}>
              {now < resendAt ? `Resend in ${Math.ceil((resendAt - now) / 1000)}s` : "Resend OTP"}
            </button>
          </>}
          {(mode === "login" || mode === "set") && (
            <div className="login-pin-field"><FormField id="login-pin" label={mode === "set" ? "New 4-digit PIN" : "4-digit PIN"}
              placeholder="Enter your PIN"
              type={showPin ? "text" : "password"} required inputMode="numeric" pattern="[0-9]{4}" maxLength={4} disabled={busy}
              autoComplete={mode === "set" ? "new-password" : "current-password"}
              value={pin} onChange={e => setPin(e.target.value)} />
              <button type="button" className="login-pin-visibility" aria-label={showPin ? "Hide PIN" : "Show PIN"}
                aria-pressed={showPin} onClick={() => setShowPin(value => !value)}><Icon name={showPin ? "eye-off" : "eye"} /></button></div>
          )}
          {mode === "set" && (
            <FormField id="confirm-pin" label="Confirm PIN" type="password" required inputMode="numeric"
              pattern="[0-9]{4}" maxLength={4} autoComplete="new-password" disabled={busy}
              value={confirm} onChange={e => setConfirm(e.target.value)} />
          )}
          {mode === "login" && <button type="button" className="login-forgot text-primary" disabled={busy} onClick={() => start("FORGOT_PIN")}>Forgot PIN</button>}
          <div className="login-primary-actions">{mode === "login" && <Link aria-label="Create New Account" className="login-register" to={registrationPath}>Register <span aria-hidden="true">→</span></Link>}<SubmitButton aria-label={mode === "login" ? "Log in" : undefined} isSubmitting={busy} disabled={mode === "verify" && now >= expiresAt}>
            {mode === "login" ? "Login" : mode === "start" ? "Send verification code"
              : mode === "verify" ? "Verify OTP" : "Save PIN"}
          </SubmitButton>
          </div>
        </form>
      )}
      {mode !== "login" && mode !== "success" && (
        <button type="button" className="mt-4 text-primary" disabled={busy} onClick={backToLogin}>Back to login</button>
      )}
    </div>
    {mode === "login" && policy === "enrollment" && (
      <p className="mt-4 text-sm text-white/60 text-center">
        <button type="button" aria-label="Existing account migration: password sign-in" className="login-password-link text-white/70" disabled={busy} onClick={onLegacy}>
          Sign in with password
        </button>
      </p>
    )}
    </>
  );
}
