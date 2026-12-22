import { ProductSchemaForm, RepeatableGroupsForm } from "@/components/forms/ProductSchemaForm";
import { validateFormData, applicationDobErrors } from "@/components/forms/fieldValidation";
import { useAuth } from "@/features/auth/useAuth";
import { pendingApplicationIntent } from "@/features/customer/applicationIntent";
import { usePortalRefresh } from "@/features/customer/usePortalRefresh";
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Button } from "@/components/buttons/Button";
import { FormField } from "@/components/forms/FormField";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { SimplePageLayout } from "@/components/layout/SimplePageLayout";
import { getFormDefinition, type FormDefinition } from "@/features/customer/api";
import { getErrorMessage } from "@/shared/api/errors";
import { createManualReferral, listReferrals, referralProducts, type PartnerReferral } from "../portalApi";

import { CustomerLinkManagement } from "../components/CustomerLinkManagement";
import { REFERRAL_RESTRICTION, usePartnerAccess } from "../partnerAccess";

export function PartnerReferralsPage() {
  const { userId } = useAuth();
  const navigate = useNavigate();
  const { access, loading } = usePartnerAccess();
  const canCreate = access?.allowed === true;
  const path = useLocation().pathname;
  const isAdd = path.endsWith("add-customer"); const isLinks = path.endsWith("customer-links");
  const [error, setError] = useState<string | null>(null); const [message, setMessage] = useState(""); const [busy, setBusy] = useState(false);
  const [products, setProducts] = useState<{ id: string; name: string }[]>([]); const [product, setProduct] = useState("");
  const [fieldErrors, setFieldErrors] = useState<Record<string,string>>({});
  const [form, setForm] = useState<FormDefinition | null>(null); const [data, setData] = useState<Record<string, unknown>>({});
  const [dob, setDob] = useState("");
  const [name, setName] = useState(""); const [mobile, setMobile] = useState(""); const [email, setEmail] = useState(""); const [consent, setConsent] = useState(false);
  const [page, setPage] = useState(1); const [total, setTotal] = useState(0);
  const [rows, setRows] = useState<PartnerReferral[]>([]);
  const run = async (action: () => Promise<void>) => { setError(null); setMessage(""); setBusy(true); try { await action(); } catch (err) { setError(getErrorMessage(err)); } finally { setBusy(false); } };
  const refresh = async () => {
    if (isLinks) return;
    else if (!isAdd) { const response = await listReferrals(page); setRows(response.data ?? []); setTotal(response.meta?.pagination?.total ?? 0); }
  };
  useEffect(() => { if (canCreate && !isLinks) referralProducts().then(setProducts).catch(err => setError(getErrorMessage(err))); }, [canCreate,isLinks]);
  useEffect(() => { let current = true; setForm(null); setFieldErrors({}); if (product) getFormDefinition("loan", product).then(value => { if (current) setForm(value); }).catch(err => setError(getErrorMessage(err))); else setForm(null); return () => { current = false; }; }, [product]);
  useEffect(() => { void refresh().catch(err => setError(getErrorMessage(err))); }, [page, isLinks, isAdd]); // eslint-disable-line react-hooks/exhaustive-deps
  usePortalRefresh(()=>{void refresh().catch(err=>setError(getErrorMessage(err)));},!isAdd && !isLinks);
  if (isLinks) return <CustomerLinkManagement/>;
  if ((isAdd || isLinks) && !canCreate) return <SimplePageLayout title={isAdd ? "Add Customer Referral" : "Generate Customer Link"}><p role="status" className="rounded-xl border border-warning/40 bg-warning/10 p-4">{loading ? "Checking Partner access..." : REFERRAL_RESTRICTION}</p>{!loading && access?.reason && <p className="mt-3 text-sm">{access.reason}</p>}<Link to="/referral-portal" className="mt-4 inline-block text-primary-dark underline">Return to Dashboard</Link></SimplePageLayout>;
  const productPicker = <label className="mb-4 block text-sm font-medium">Loan Product<select className="mt-2 block w-full rounded-lg border border-border bg-card p-3" value={product} onChange={event => { setProduct(event.target.value); setData({}); }} required><option value="">Select a product</option>{products.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>;
  return <SimplePageLayout title={isAdd ? "Add Customer Referral" : isLinks ? "Generate Customer Link" : "My Referrals"} subtitle="Only active Partners with approved KYC and current agreements can submit referrals. Manual referrals always require your review.">
    {!canCreate && !isAdd && !isLinks && <p role="status" className="mb-4 rounded-lg border border-warning/40 bg-warning/10 p-4 text-sm">{REFERRAL_RESTRICTION} Historical referrals remain available below.</p>}
    <ErrorBanner message={error} />{message && <p role="status" className="my-3 text-success">{message}</p>}
    {isAdd && <form onSubmit={event => { event.preventDefault(); if (!form) return; const validation = {...validateFormData(form.fields, data), ...applicationDobErrors(form, data)}; setFieldErrors(validation); if (Object.keys(validation).length) return; void run(async () => { const intent = await pendingApplicationIntent(`partner:${userId}:${product}:${mobile}`); const record = await createManualReferral({ request_key: intent.requestKey, full_name: name, mobile, email: email || undefined, date_of_birth: dob, product_id: product, customer_consent: consent, form_data: data }); navigate(`/referral-portal/applications/${record.id}`); intent.complete(); }); }}>
      <fieldset disabled={busy}><div className="grid gap-3 md:grid-cols-2"><FormField label="Customer Name" required value={name} onChange={event => setName(event.target.value)} /><FormField label="Customer Mobile" type="tel" pattern="[6-9][0-9]{9}" required value={mobile} onChange={event => setMobile(event.target.value)} /><FormField label="Customer Email (optional)" type="email" value={email} onChange={event => setEmail(event.target.value)} /><FormField label="Customer Date of Birth" type="date" required value={dob} onChange={event => setDob(event.target.value)} />{productPicker}</div><label className="my-4 block text-sm"><input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)} required /> I have the customer's authorization to record and share this application with AFS.</label>{form && <><ProductSchemaForm fields={form.fields} values={data} errors={fieldErrors} onChange={(key,value)=>setData(old=>({...old,[key]:value}))}/><RepeatableGroupsForm groups={form.repeatable_groups || []} values={data} errors={fieldErrors} onChange={(key,value)=>setData(old=>({...old,[key]:value}))}/></>}<Button type="submit" loading={busy} disabled={!form}>Save Customer Draft</Button></fieldset>
    </form>}
    {!isAdd && !isLinks && <><div className="mb-4 flex flex-wrap gap-4">{canCreate && <><Link className="text-primary underline" to="/referral-portal/add-customer">Add Customer</Link><Link className="text-primary underline" to="/referral-portal/customer-links">Generate Customer Link</Link></>}<Link className="text-primary underline" to="/referral-portal/leads">Historical Lead Referrals</Link></div>{rows.length === 0 && !error && <p>No referrals yet.</p>}<div className="overflow-x-auto rounded-xl border border-border bg-card"><table className="w-full text-sm"><thead><tr>{["Customer", "Product", "Application", "Status", "Date", ""].map((label, index) => <th key={index} className="p-3 text-left">{label}</th>)}</tr></thead><tbody>{rows.map(row => <tr key={row.id} className="border-t border-border"><td className="p-3">{row.customer_name ?? "Name unavailable"}<span className="block text-xs text-text/60">{row.mobile}</span></td><td className="p-3">{row.product_name ?? "Unavailable product"}</td><td className="p-3">{row.application_code}</td><td className="p-3">{row.application_status?.replaceAll("_", " ")}</td><td className="p-3">{row.created_at}</td><td className="p-3"><Button size="sm" variant="secondary" disabled={busy} onClick={() => run(async () => { navigate(`/referral-portal/applications/${row.id}`); })}>View / Review</Button></td></tr>)}</tbody></table></div></>}
    {!isAdd && <div className="my-4 flex items-center gap-3"><Button variant="secondary" disabled={page === 1 || busy} onClick={() => setPage(page - 1)}>Previous</Button><span>Page {page}</span><Button variant="secondary" disabled={page * 20 >= total || busy} onClick={() => setPage(page + 1)}>Next</Button></div>}
  </SimplePageLayout>;
}
