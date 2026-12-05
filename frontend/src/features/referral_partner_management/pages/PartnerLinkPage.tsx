import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Button } from "@/components/buttons/Button";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { SimplePageLayout } from "@/components/layout/SimplePageLayout";
import { useAuth } from "@/features/auth/useAuth";
import { getErrorMessage } from "@/shared/api/errors";
import { claimPartnerLink, resolvePartnerLink } from "../portalApi";

export function PartnerLinkPage() {
  const { token = "" } = useParams(); const { role, isBootstrapping, logout } = useAuth(); const navigate = useNavigate();
  const [link, setLink] = useState<{ product_name: string; expires_at: string; status: string } | null>(null);
  const [error, setError] = useState<string | null>(null); const [busy, setBusy] = useState(false); const [consent, setConsent] = useState(false);
  const [key] = useState(() => crypto.randomUUID());
  useEffect(() => { resolvePartnerLink(token).then(setLink).catch(err => setError(getErrorMessage(err))); }, [token]);
  const target = `/partner-apply/${encodeURIComponent(token)}`;
  return <SimplePageLayout title="Customer Application Referral" subtitle="Continue through the existing AFS Customer Portal. Your selected product and referring Partner remain attached to this application.">
    <ErrorBanner message={error} />{(!link || isBootstrapping) && !error && <p>Loading referral...</p>}
    {link && !isBootstrapping && <div className="max-w-xl rounded-xl border border-border bg-card p-5"><h2 className="text-lg font-semibold">{link.product_name}</h2><p className="my-3 text-sm">Link expires: {link.expires_at}. An existing Customer identity will be reused.</p>
      {!role ? <div className="flex flex-wrap gap-4"><Link className="text-primary underline" to={`/login?return=${encodeURIComponent(target)}`}>Customer Login</Link><Link className="text-primary underline" to={`/register?return=${encodeURIComponent(target)}`}>Create Customer Account</Link></div> : role !== "customer" ? <><p className="my-3 text-sm">Use the Customer's own authenticated account to continue.</p><Button onClick={async () => { await logout(); navigate(`/login?return=${encodeURIComponent(target)}`); }}>Sign Out and Open Customer Login</Button></> : <>
        <label className="my-4 block text-sm"><input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)} /> I authorize AFS and the referring Partner to process and review the information and documents I provide for this application.</label>
        <Button disabled={!consent} loading={busy} onClick={async () => { setBusy(true); setError(null); try { const result = await claimPartnerLink(token, key, consent); navigate(`/portal/applications/${result.application_id}`); } catch (err) { setError(getErrorMessage(err)); } finally { setBusy(false); } }}>Continue Application</Button>
      </>}
    </div>}
  </SimplePageLayout>;
}
