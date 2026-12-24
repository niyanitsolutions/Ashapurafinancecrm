import { referralToken } from "@/features/referral_partner_management/referralContext";
import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { CustomerAuthLayout as AuthPageLayout } from "@/features/customer/components/CustomerAuthLayout";
import { ErrorBanner } from "@/features/auth/components/ErrorBanner";
import { FormField } from "@/features/auth/components/FormField";
import { SubmitButton } from "@/features/auth/components/SubmitButton";
import { loginPin, verifyPinOtp, type Challenge } from "@/features/auth/pinApi";
import { useAuth } from "@/features/auth/useAuth";
import { completeDirectRegistration, startDirectRegistration } from "@/features/customer/api";
import { getErrorMessage } from "@/features/customer/errors";
import { directRegisterSchema, type DirectRegisterFormValues } from "@/features/customer/validation";

export function RegisterPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { setSession } = useAuth();
  const returnTo = params.get("return");
  const loginPath = returnTo ? `/login?return=${encodeURIComponent(returnTo)}` : "/login";
  const [details, setDetails] = useState<DirectRegisterFormValues | null>(null);
  const [challenge, setChallenge] = useState<Challenge | null>(null);
  const [authorization, setAuthorization] = useState("");
  const [otp, setOtp] = useState("");
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const [error, setError] = useState<string | null>(null);
  const [resendAt, setResendAt] = useState(0);
  const [expiresAt, setExpiresAt] = useState(0);
  const [now, setNow] = useState(Date.now());
  const { register, handleSubmit, reset, formState: { errors } } = useForm<DirectRegisterFormValues>({ resolver: zodResolver(directRegisterSchema), defaultValues: { mobile: /^[0-9]{10}$/.test(params.get("mobile") || "") ? params.get("mobile")! : "" } });
  useEffect(() => {
    if (!challenge) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [challenge]);
  async function act(action: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true; setBusy(true); setError(null);
    try { await action(); } catch (e) { setError(getErrorMessage(e)); }
    finally { lock.current = false; setBusy(false); }
  }
  async function send(values: DirectRegisterFormValues) {
    const result = await startDirectRegistration(values);
    setDetails(values); setChallenge(result); setOtp(""); setAuthorization("");
    setNow(Date.now()); setResendAt(Date.now() + result.resend_after * 1000);
    setExpiresAt(Date.now() + result.expires_in * 1000); reset();
  }
  return <AuthPageLayout registration title={challenge ? "Verify your mobile number" : "Create Customer Account"} subtitle="Create your secure account to manage your loan journey.">
    <ErrorBanner message={error} />
    {!challenge ? <form onSubmit={handleSubmit(values => act(() => send(values)))} noValidate>
      <FormField label="Mobile Number" inputMode="numeric" autoComplete="tel-national" maxLength={10} disabled={busy} error={errors.mobile?.message} {...register("mobile")} />
      <FormField label="Create 4-Digit PIN" type="password" inputMode="numeric" maxLength={4} autoComplete="new-password" disabled={busy} error={errors.pin?.message} {...register("pin")} />
      <FormField label="Confirm 4-Digit PIN" type="password" inputMode="numeric" maxLength={4} autoComplete="new-password" disabled={busy} error={errors.confirm_pin?.message} {...register("confirm_pin")} />
      <p className="mb-4 text-sm text-white/70">Your login PIN is separate from the SMS verification code.</p>
      <SubmitButton isSubmitting={busy}>Send OTP</SubmitButton>
    </form> : <>
      <p role="status" className="mb-4 text-sm text-white/80">{challenge.message} Recipient: {challenge.masked_mobile}</p>
      <form onSubmit={e => { e.preventDefault(); void act(async () => {
        if (!details) return;
        const proof = authorization ? { authorization } : await verifyPinOtp(details.mobile, "REGISTRATION", challenge.challenge_id, otp);
        if ("next_action" in proof && proof.next_action === "login") { setOtp(""); setError("This verified mobile already has an account. Log in or use Forgot PIN."); return; }
        setAuthorization(proof.authorization); setOtp("");
        await completeDirectRegistration({ ...details, authorization: proof.authorization });
        setDetails(null); setAuthorization(""); reset();
        try {
          const result = await loginPin(details.mobile, details.pin, null);
          setSession({ accessToken: result.access_token, refreshToken: result.refresh_token, role: result.role,
            userId: result.user_id, mustChangePassword: result.must_change_password });
          navigate(referralToken(returnTo) ? returnTo! : "/portal/applications/new", { replace: true });
        } catch {
          navigate(loginPath, { replace: true, state: { message: "Registration successful. Please log in with your mobile number and PIN." } });
        }
      }); }}>
        <FormField id="registration-otp" label="4-digit SMS OTP" type="password" inputMode="numeric" pattern="[0-9]{4}" required={!authorization} maxLength={4} autoComplete="one-time-code" value={otp} disabled={busy} onChange={e => setOtp(e.target.value)} />
        <p className="mb-3 text-sm text-white/70">{now >= expiresAt ? "Code expired. Request a new code." : "Code valid for 10 minutes."}</p>
        <SubmitButton isSubmitting={busy} disabled={!authorization && (!/^[0-9]{4}$/.test(otp) || now >= expiresAt)}>Verify OTP</SubmitButton>
        <button type="button" className="mt-4 text-primary disabled:opacity-50" disabled={busy || now < resendAt} onClick={() => details && void act(() => send(details))}>
          {now < resendAt ? `Resend OTP in ${Math.ceil((resendAt - now) / 1000)}s` : "Resend OTP"}
        </button>
      </form>
    </>}
    <p className="mt-4 text-center text-sm text-white/70">Already have an account? <Link className="text-primary" to={loginPath}>Log in</Link></p>
  </AuthPageLayout>;
}
