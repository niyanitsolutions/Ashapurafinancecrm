import { useEffect, useState } from "react";
import { Button } from "@/components/buttons/Button";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { FormField } from "@/components/forms/FormField";
import { Modal } from "@/components/overlays/Modal";
import { apiRequest } from "@/shared/api/client";
import { getErrorMessage } from "@/shared/api/errors";

interface Terms {
  request_key: string; product_id: string; calculation_type: string; amount_basis: string;
  rate_or_amount: string; fixed_contract_approved: boolean; effective_from: string;
  effective_until: string; minimum_amount: string; maximum_amount: string; status: string;
}
const freshTerms = (product_id: string): Terms => ({ request_key: crypto.randomUUID(), product_id, calculation_type: "percentage", amount_basis: "disbursed_amount", rate_or_amount: "", fixed_contract_approved: false, effective_from: "", effective_until: "", minimum_amount: "", maximum_amount: "", status: "active" });

export function MultiProductRules({ partnerId, onClose, onSaved }: { partnerId: string; onClose: () => void; onSaved: () => void }) {
  const [partners, setPartners] = useState<{ id: string; full_name: string }[]>([]);
  const [products, setProducts] = useState<{ id: string; name: string }[]>([]);
  const [partner, setPartner] = useState(partnerId);
  const [label, setLabel] = useState(""); const [terms, setTerms] = useState("");
  const [rows, setRows] = useState<Terms[]>([]); const [review, setReview] = useState(false);
  const [busy, setBusy] = useState(false); const [error, setError] = useState<string | null>(null);
  useEffect(() => { let active = true; Promise.all([
    apiRequest<{ id: string; full_name: string }[]>("/referral-partners?page_size=100"),
    apiRequest<{ id: string; name: string }[]>("/loan-products?page_size=100"),
  ]).then(async ([p, items]) => { if (partnerId && !p.some(item => item.id === partnerId)) p = [...p, await apiRequest<{ id: string; full_name: string }>(`/referral-partners/${encodeURIComponent(partnerId)}`)]; if (active) { setPartners(p); setProducts(items); } }).catch(err => { if (active) setError(getErrorMessage(err)); }); return () => { active = false; }; }, [partnerId]);
  const change = (id: string, patch: Partial<Terms>) => { setRows(current => current.map(row => row.product_id === id ? { ...row, ...patch } : row)); setReview(false); };
  return <Modal open title={review ? "Review product contracts" : "Create product contracts"} onClose={onClose}>
    <ErrorBanner message={error} /><form onSubmit={async event => {
      event.preventDefault(); if (!rows.length) { setError("Select at least one product."); return; }
      if (!review) { setReview(true); return; }
      setBusy(true); setError(null);
      try { await apiRequest("/referral-partners/portal/financial-rules/batch", { method: "POST", body: JSON.stringify({ rules: rows.map(row => ({ ...row, label, terms, partner_id: partner || null, effective_from: new Date(row.effective_from).toISOString(), effective_until: row.effective_until ? new Date(row.effective_until).toISOString() : null, minimum_amount: row.minimum_amount || null, maximum_amount: row.maximum_amount || null })) }) }); onSaved(); }
      catch (err) { setError(getErrorMessage(err)); } finally { setBusy(false); }
    }}><fieldset disabled={busy} className="min-w-0">
      {!review && <><FormField required label="Rule name" value={label} onChange={event => setLabel(event.target.value)} maxLength={200} />
        <label className="my-3 block">Partner<select aria-label="Partner" value={partner} onChange={event => setPartner(event.target.value)} className="block w-full rounded border border-border p-2"><option value="">All Partners</option>{partners.map(item => <option key={item.id} value={item.id}>{item.full_name}</option>)}</select></label>
        <fieldset className="my-3 space-y-2"><legend>Select products</legend>{products.map(product => <label key={product.id} className="block"><input type="checkbox" checked={rows.some(row => row.product_id === product.id)} onChange={event => setRows(current => event.target.checked ? [...current, freshTerms(product.id)] : current.filter(row => row.product_id !== product.id))} /> {product.name}</label>)}</fieldset>
        {rows.map(row => <fieldset key={row.product_id} className="my-4 min-w-0 rounded-card border border-border p-3"><legend className="font-semibold">{products.find(product => product.id === row.product_id)?.name}</legend>
          <label className="my-2 block">Calculation Type<select className="block w-full rounded border border-border p-2" value={row.calculation_type} onChange={event => change(row.product_id, { calculation_type: event.target.value })}><option value="percentage">Percentage</option><option value="flat">Fixed Amount</option></select></label>
          <label className="my-2 block">Calculation Basis<select className="block w-full rounded border border-border p-2" value={row.amount_basis} onChange={event => change(row.product_id, { amount_basis: event.target.value })}><option value="disbursed_amount">Disbursed Amount</option><option value="approved_amount">Approved Amount</option></select></label>
          <FormField label="Rate / Amount" required type="number" min="0.0001" step="0.0001" max={row.calculation_type === "percentage" ? 100 : undefined} value={row.rate_or_amount} onChange={event => change(row.product_id, { rate_or_amount: event.target.value })} />
          {row.calculation_type === "flat" && <label className="my-2 block"><input type="checkbox" required checked={row.fixed_contract_approved} onChange={event => change(row.product_id, { fixed_contract_approved: event.target.checked })} /> Contract permits a fixed amount once per case.</label>}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2"><FormField label="Effective From" type="datetime-local" required value={row.effective_from} onChange={event => change(row.product_id, { effective_from: event.target.value })} /><FormField label="Effective Until" type="datetime-local" value={row.effective_until} onChange={event => change(row.product_id, { effective_until: event.target.value })} /><FormField label="Minimum Commission" type="number" min="0" step="0.01" value={row.minimum_amount} onChange={event => change(row.product_id, { minimum_amount: event.target.value })} /><FormField label="Maximum Commission" type="number" min="0" step="0.01" value={row.maximum_amount} onChange={event => change(row.product_id, { maximum_amount: event.target.value })} /></div>
          <label className="my-2 block">Status<select className="block w-full rounded border border-border p-2" value={row.status} onChange={event => change(row.product_id, { status: event.target.value })}><option value="active">Active</option><option value="inactive">Inactive</option></select></label>
        </fieldset>)}<label className="my-3 block">Terms and Conditions<textarea required minLength={3} maxLength={4000} className="block w-full rounded border border-border p-2" value={terms} onChange={event => setTerms(event.target.value)} /></label></>}
      {review && <div className="space-y-3 text-sm"><p className="font-semibold">{label} / {partners.find(item => item.id === partner)?.full_name ?? (partner ? "Partner unavailable" : "All Partners")}</p>{rows.map(row => <article key={row.product_id} className="rounded border border-border p-3"><h3>{products.find(item => item.id === row.product_id)?.name}</h3><p>{row.rate_or_amount}{row.calculation_type === "percentage" ? "%" : " INR fixed"} / {row.amount_basis.replaceAll("_", " ")} / {row.status}</p><p>{row.effective_from} to {row.effective_until || "No end date"}</p><p>Minimum: {row.minimum_amount || "None"}; maximum: {row.maximum_amount || "None"}</p></article>)}<p className="whitespace-pre-wrap">{terms}</p><p>Each product creates an independent rule version. All selected contracts publish together. Existing earnings remain unchanged.</p></div>}
      <div className="mt-4 flex flex-wrap gap-3">{review && <Button variant="secondary" onClick={() => setReview(false)}>Back</Button>}<Button type="submit" loading={busy}>{review ? "Confirm and Publish" : "Review contracts"}</Button></div>
    </fieldset></form>
  </Modal>;
}
