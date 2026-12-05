import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { SimplePageLayout } from "@/components/layout/SimplePageLayout";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { getErrorMessage } from "@/shared/api/errors";
import { getOwnPartner, type ReferralPartner } from "../api";

export function PartnerSecurityPage() {
  const [profile, setProfile] = useState<ReferralPartner | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { getOwnPartner().then(setProfile).catch(err => setError(getErrorMessage(err))); }, []);
  return <SimplePageLayout title="Profile & Security" subtitle="Account identity is managed by AFS. Your password is never available to the Owner after creation."><ErrorBanner message={error} />
    {!profile && !error && <p>Loading profile...</p>}{profile && <div className="max-w-xl space-y-3 rounded-xl border border-border bg-card p-5"><p><strong>{profile.full_name}</strong></p><p>Mobile: {profile.mobile}</p><p>Email: {profile.email ?? "Not supplied"}</p><p>KYC: {profile.kyc_status.replaceAll("_", " ")}</p><p>Account: {profile.approval_status.replaceAll("_", " ")}</p><Link className="block text-primary underline" to="/referral-portal/security/password">Change Password</Link><p className="text-sm text-text/60">Use Forgot Password from the login page if you cannot sign in.</p></div>}
  </SimplePageLayout>;
}
