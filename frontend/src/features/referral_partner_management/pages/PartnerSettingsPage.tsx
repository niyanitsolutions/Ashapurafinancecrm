import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Button } from "@/components/buttons/Button";
import { FormField } from "@/components/forms/FormField";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { SimplePageLayout } from "@/components/layout/SimplePageLayout";
import { Modal } from "@/components/overlays/Modal";
import { apiRequest } from "@/shared/api/client";
import { getErrorMessage } from "@/shared/api/errors";

interface Settings { id: string; full_name: string; email?: string | null; business_name?: string | null; version: number; submission_mode?: string; allowed_product_ids?: string[]; restrictions?: string; referral_activity_blocked?: boolean; link_lifetime_days?: number; approval_status: string; kyc_status?: string }
export function PartnerSettingsPage() {
  const { partnerId = "" } = useParams(); const [value, setValue] = useState<Settings | null>(null);
  const [products, setProducts] = useState<{ id: string; name: string }[]>([]); const [error, setError] = useState<string | null>(null); const [message, setMessage] = useState(""); const [busy, setBusy] = useState(false);
  useEffect(() => {
    apiRequest<Settings>(`/referral-partners/portal/settings/${partnerId}`).then(setValue).catch(err => setError(getErrorMessage(err)));
    apiRequest<{ id: string; name: string }[]>("/loan-products?page_size=100").then(setProducts).catch(err => setError(getErrorMessage(err)));
  }, [partnerId]);
  return <SimplePageLayout title="Partner Referral Settings" backTo="/referral-partners" subtitle="Owner-controlled settings apply to future referrals and links. Existing referral snapshots retain their submission mode and attribution.">
    <ErrorBanner message={error} />{message && <p role="status" className="my-3 text-success">{message}</p>}{!value && !error && <p>Loading Partner settings...</p>}
    {value && <form onSubmit={event => { event.preventDefault(); setBusy(true); setError(null); setMessage(""); apiRequest<Settings>(`/referral-partners/portal/settings/${partnerId}`, { method: "PUT", body: JSON.stringify({ version: value.version, submission_mode: value.submission_mode ?? "partner_review_required", allowed_product_ids: value.allowed_product_ids ?? [], restrictions: value.restrictions ?? "", referral_activity_blocked: !!value.referral_activity_blocked, link_lifetime_days: value.link_lifetime_days ?? 7 }) }).then(result => { setValue(result); setMessage("Prospective Partner settings saved."); }).catch(err => setError(getErrorMessage(err))).finally(() => setBusy(false)); }} className="max-w-2xl rounded-xl border border-border bg-card p-5">
      <fieldset disabled={busy}><h2 className="mb-3 font-semibold">{value.full_name}</h2><p className="my-3 text-sm">Account: {value.approval_status}. KYC: {value.kyc_status ?? "pending"}. KYC status changes through evidence review.</p><Link className="text-primary underline" to="/referral-partners/kyc-review">Open KYC Review</Link>
        <label className="my-4 block text-sm">Customer-link submission mode<select className="mt-2 block w-full rounded-lg border border-border p-3" value={value.submission_mode ?? "partner_review_required"} onChange={event => setValue({ ...value, submission_mode: event.target.value })}><option value="partner_review_required">Partner Review Required</option><option value="direct_to_afs">Direct to AFS</option></select></label>
        <p className="my-2 text-sm">Manual referrals always require Partner review.</p><label className="my-4 block text-sm"><input type="checkbox" checked={!!value.referral_activity_blocked} onChange={event => setValue({ ...value, referral_activity_blocked: event.target.checked })} /> Restrict new referral activity</label>
        <FormField label="Link lifetime (days)" type="number" min={1} max={30} value={value.link_lifetime_days ?? 7} onChange={event => setValue({ ...value, link_lifetime_days: Number(event.target.value) })} />
        <label className="my-3 block text-sm">Owner restrictions / instructions<textarea className="mt-2 block w-full rounded-lg border border-border p-3" maxLength={1000} value={value.restrictions ?? ""} onChange={event => setValue({ ...value, restrictions: event.target.value })} /></label>
        <p className="my-3 text-sm font-medium">Applicable products (no selection means all active loan products)</p>{products.map(product => <label key={product.id} className="mb-2 block text-sm"><input type="checkbox" checked={value.allowed_product_ids?.includes(product.id) ?? false} onChange={event => setValue({ ...value, allowed_product_ids: event.target.checked ? [...(value.allowed_product_ids ?? []), product.id] : value.allowed_product_ids?.filter(id => id !== product.id) })} /> {product.name}</label>)}
        <Link className="my-4 block text-primary underline" to="/commission-rules">Configure Partner Commission Overrides</Link><Button type="submit" loading={busy}>Save Partner Settings</Button>
      </fieldset>
    </form>}
    {value && <ProfileEditor value={value} onSaved={setValue} />}
  </SimplePageLayout>;
}

function ProfileEditor({ value, onSaved }: { value: Settings; onSaved: (value: Settings) => void }) {
  const [open, setOpen] = useState(false); const [name, setName] = useState(value.full_name); const [email, setEmail] = useState(value.email ?? ""); const [business, setBusiness] = useState(value.business_name ?? ""); const [reason, setReason] = useState(""); const [error, setError] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  return <div className="mt-5"><Button variant="secondary" onClick={() => { setName(value.full_name); setEmail(value.email ?? ""); setBusiness(value.business_name ?? ""); setReason(""); setError(null); setOpen(true); }}>Edit Permitted Account Details</Button>{open && <Modal open title="Edit Partner Profile" onClose={() => setOpen(false)}><ErrorBanner message={error} /><p className="mb-4 text-sm">The mobile identity and role remain unchanged. Changing name or email requires fresh KYC review before further referrals. Historical submissions and financial records are preserved.</p><form onSubmit={async event => { event.preventDefault(); setBusy(true); setError(null); try { const result = await apiRequest<Settings>(`/referral-partners/portal/profile/${value.id}`, { method: "PUT", body: JSON.stringify({ version: value.version, full_name: name, email: email || null, business_name: business || null, reason }) }); onSaved(result); setOpen(false); } catch (err) { setError(getErrorMessage(err)); } finally { setBusy(false); } }}><fieldset disabled={busy}><FormField label="Partner Full Name" required maxLength={200} value={name} onChange={event => setName(event.target.value)} /><FormField label="Partner Email (optional)" type="email" value={email} onChange={event => setEmail(event.target.value)} /><FormField label="Business Name (optional)" value={business} onChange={event => setBusiness(event.target.value)} /><FormField label="Profile Edit Reason" required minLength={3} maxLength={1000} value={reason} onChange={event => setReason(event.target.value)} /><Button type="submit" loading={busy}>Confirm Profile Update</Button></fieldset></form></Modal>}</div>;
}
