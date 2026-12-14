import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Button } from "@/components/buttons/Button";
import { FormField } from "@/components/forms/FormField";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { SimplePageLayout } from "@/components/layout/SimplePageLayout";
import { getFormDefinition, type FormDefinition } from "@/features/customer/api";
import { getErrorMessage } from "@/shared/api/errors";
import { createManualReferral, generateCustomerLink, listCustomerLinks, listReferrals, referralProducts, type PartnerLink, type PartnerReferral } from "../portalApi";

import { REFERRAL_RESTRICTION, usePartnerAccess } from "../partnerAccess";

export function PartnerReferralsPage() {
  const navigate = useNavigate();
  const { access, loading } = usePartnerAccess();
  const canCreate = access?.allowed === true;
  const path = useLocation().pathname;
  const isAdd = path.endsWith("add-customer"); const isLinks = path.endsWith("customer-links");
  const [error, setError] = useState<string | null>(null); const [message, setMessage] = useState(""); const [busy, setBusy] = useState(false);
  const [products, setProducts] = useState<{ id: string; name: string }[]>([]); const [product, setProduct] = useState("");
  const [form, setForm] = useState<FormDefinition | null>(null); const [data, setData] = useState<Record<string, unknown>>({});
  const [name, setName] = useState(""); const [mobile, setMobile] = useState(""); const [email, setEmail] = useState(""); const [consent, setConsent] = useState(false);
  const [key, setKey] = useState(() => crypto.randomUUID()); const [page, setPage] = useState(1); const [total, setTotal] = useState(0);
  const [rows, setRows] = useState<PartnerReferral[]>([]); const [links, setLinks] = useState<PartnerLink[]>([]); const [newLink, setNewLink] = useState("");
  const run = async (action: () => Promise<void>) => { setError(null); setMessage(""); setBusy(true); try { await action(); } catch (err) { setError(getErrorMessage(err)); } finally { setBusy(false); } };
  const refresh = async () => {
    if (isLinks) { const response = await listCustomerLinks(page); setLinks(response.data ?? []); setTotal(response.meta?.pagination?.total ?? 0); }
    else if (!isAdd) { const response = await listReferrals(page); setRows(response.data ?? []); setTotal(response.meta?.pagination?.total ?? 0); }
  };
  useEffect(() => { if (canCreate) referralProducts().then(setProducts).catch(err => setError(getErrorMessage(err))); }, [canCreate]);
  useEffect(() => { let current = true; if (product) getFormDefinition("loan", product).then(value => { if (current) setForm(value); }).catch(err => setError(getErrorMessage(err))); else setForm(null); return () => { current = false; }; }, [product]);
  useEffect(() => { void refresh().catch(err => setError(getErrorMessage(err))); }, [page, isLinks, isAdd]); // eslint-disable-line react-hooks/exhaustive-deps
  if ((isAdd || isLinks) && !canCreate) return <SimplePageLayout title={isAdd ? "Add Customer Referral" : "Generate Customer Link"}><p role="status" className="rounded-xl border border-warning/40 bg-warning/10 p-4">{loading ? "Checking Partner access..." : REFERRAL_RESTRICTION}</p>{!loading && access?.reason && <p className="mt-3 text-sm">{access.reason}</p>}<Link to="/referral-portal" className="mt-4 inline-block text-primary-dark underline">Return to Dashboard</Link></SimplePageLayout>;
  const productPicker = <label className="mb-4 block text-sm font-medium">Loan Product<select className="mt-2 block w-full rounded-lg border border-border bg-card p-3" value={product} onChange={event => { setProduct(event.target.value); setData({}); setKey(crypto.randomUUID()); }} required><option value="">Select a product</option>{products.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>;
  return <SimplePageLayout title={isAdd ? "Add Customer Referral" : isLinks ? "Generate Customer Link" : "My Referrals"} subtitle="Only active Partners with approved KYC and current agreements can submit referrals. Manual referrals always require your review.">
    {!canCreate && !isAdd && !isLinks && <p role="status" className="mb-4 rounded-lg border border-warning/40 bg-warning/10 p-4 text-sm">{REFERRAL_RESTRICTION} Historical referrals remain available below.</p>}
    <ErrorBanner message={error} />{message && <p role="status" className="my-3 text-success">{message}</p>}
    {isAdd && <form onSubmit={event => { event.preventDefault(); void run(async () => { const record = await createManualReferral({ request_key: key, full_name: name, mobile, email: email || undefined, product_id: product, customer_consent: consent, form_data: data }); navigate(`/referral-portal/applications/${record.id}`); }); }}>
      <fieldset disabled={busy}><div className="grid gap-3 md:grid-cols-2"><FormField label="Customer Name" required value={name} onChange={event => setName(event.target.value)} /><FormField label="Customer Mobile" type="tel" pattern="[6-9][0-9]{9}" required value={mobile} onChange={event => setMobile(event.target.value)} /><FormField label="Customer Email (optional)" type="email" value={email} onChange={event => setEmail(event.target.value)} />{productPicker}</div><label className="my-4 block text-sm"><input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)} required /> I have the customer's authorization to record and share this application with AFS.</label><Button type="submit" loading={busy} disabled={!form}>Save Customer Draft</Button></fieldset>
    </form>}
    {isLinks && <><form onSubmit={event => { event.preventDefault(); void run(async () => { const link = await generateCustomerLink(product); setNewLink(location.origin + link.path); await refresh(); }); }}>{productPicker}<Button type="submit" loading={busy} disabled={!product}>Generate Link</Button></form>{newLink && <div className="my-4 rounded-xl border border-border p-4"><p className="break-all text-sm">{newLink}</p><Button variant="secondary" onClick={() => run(async () => { await navigator.clipboard.writeText(newLink); setMessage("Link copied."); })}>Copy Link</Button><a className="ml-4 text-primary underline" href={`https://wa.me/?text=${encodeURIComponent(newLink)}`} target="_blank" rel="noreferrer">Share on WhatsApp</a></div>}<div className="my-4 space-y-2">{links.map(link => <p key={link.id} className="rounded-lg border border-border p-3 text-sm">{products.find(item => item.id === link.product_id)?.name ?? "Product unavailable"} · {link.status} · expires {link.expires_at} · {link.submission_mode.replaceAll("_", " ")}</p>)}</div></>}
    {!isAdd && !isLinks && <><div className="mb-4 flex flex-wrap gap-4">{canCreate && <><Link className="text-primary underline" to="/referral-portal/add-customer">Add Customer</Link><Link className="text-primary underline" to="/referral-portal/customer-links">Generate Customer Link</Link></>}<Link className="text-primary underline" to="/referral-portal/leads">Historical Lead Referrals</Link></div>{rows.length === 0 && !error && <p>No referrals yet.</p>}<div className="overflow-x-auto rounded-xl border border-border bg-card"><table className="w-full text-sm"><thead><tr>{["Customer", "Product", "Application", "Status", "Date", ""].map((label, index) => <th key={index} className="p-3 text-left">{label}</th>)}</tr></thead><tbody>{rows.map(row => <tr key={row.id} className="border-t border-border"><td className="p-3">{row.customer_name ?? "Name unavailable"}<span className="block text-xs text-text/60">{row.mobile}</span></td><td className="p-3">{row.product_name ?? "Unavailable product"}</td><td className="p-3">{row.application_code}</td><td className="p-3">{row.application_status?.replaceAll("_", " ")}</td><td className="p-3">{row.created_at}</td><td className="p-3"><Button size="sm" variant="secondary" disabled={busy} onClick={() => run(async () => { navigate(`/referral-portal/applications/${row.id}`); })}>View / Review</Button></td></tr>)}</tbody></table></div></>}
    {!isAdd && <div className="my-4 flex items-center gap-3"><Button variant="secondary" disabled={page === 1 || busy} onClick={() => setPage(page - 1)}>Previous</Button><span>Page {page}</span><Button variant="secondary" disabled={page * 20 >= total || busy} onClick={() => setPage(page + 1)}>Next</Button></div>}
  </SimplePageLayout>;
}
