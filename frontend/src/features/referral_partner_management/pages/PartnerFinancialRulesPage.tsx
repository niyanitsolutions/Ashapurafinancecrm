import { useEffect, useState } from "react";

import { Link, useSearchParams } from "react-router-dom";

import { MultiProductRules } from "../components/MultiProductRules";

import { Button } from "@/components/buttons/Button";

import { ErrorBanner } from "@/components/forms/ErrorBanner";

import { FormField } from "@/components/forms/FormField";

import { Modal } from "@/components/overlays/Modal";

import { Pagination } from "@/components/tables/Pagination";

import { SimplePageLayout } from "@/components/layout/SimplePageLayout";

import { apiRequest, apiRequestRaw } from "@/shared/api/client";

import { getErrorMessage } from "@/shared/api/errors";

import { financialRules, publishFinancialRule, type FinancialRule } from "../financeApi";



export function PartnerFinancialRulesPage({ owner = false }: { owner?: boolean }) {

  const [params] = useSearchParams();

  const initialPartnerId = params.get("partner_id") ?? "";

  const [multiOpen, setMultiOpen] = useState(false);

  const [selectedPartner, setSelectedPartner] = useState(initialPartnerId);

  const [groups, setGroups] = useState<{id:string|null;partner_name:string;partner_code:string;product_count:number;versions:number;statuses:string[]}[]>([]);

  const [search, setSearch] = useState(""); const [status, setStatus] = useState("");

  const [details, setDetails] = useState<string | null>(null); const [detailPage, setDetailPage] = useState(1);

  const [detailTotal, setDetailTotal] = useState(0); const [detailLoading, setDetailLoading] = useState(false);

  const [historic, setHistoric] = useState(false);

  const [rows, setRows] = useState<FinancialRule[]>([]); const [page, setPage] = useState(1); const [total, setTotal] = useState(0);

  const [replacing, setReplacing] = useState<FinancialRule | null>(null);

  const [error, setError] = useState<string | null>(null); const [loading, setLoading] = useState(true); const [open, setOpen] = useState(false); const [revision, setRevision] = useState(0);

  useEffect(() => {

    let active = true; setLoading(true); setError(null);

    const request = owner && !historic

      ? apiRequestRaw<typeof groups>(`/referral-partners/portal/financial-rules?grouped=true&page=${page}&page_size=20&search=${encodeURIComponent(search)}&status=${status}`)

      : financialRules(owner, page);

    request.then(result => { if (!active) return; if (owner && !historic) setGroups(result.data as typeof groups); else setRows(result.data as FinancialRule[]); setTotal(result.meta?.pagination?.total ?? 0); }).catch(err => { if(active) setError(getErrorMessage(err)); }).finally(() => { if(active) setLoading(false); });

    return () => {active = false;};

  }, [owner, page, revision, search, status, historic]);

  useEffect(() => {

    if (details === null) return;

    let active = true; setDetailLoading(true); setError(null);

    apiRequestRaw<FinancialRule[]>(`/referral-partners/portal/financial-rules?partner_id=${encodeURIComponent(details)}&page=${detailPage}&page_size=20`).then(result => {if(active) {setRows(result.data ?? []);setDetailTotal(result.meta?.pagination?.total ?? 0);}}).catch(err => {if(active)setError(getErrorMessage(err));}).finally(() => {if(active)setDetailLoading(false);});

    return () => {active=false;};

  }, [details, detailPage, revision]);

  const ruleTable = (items: FinancialRule[]) => <div className="overflow-x-auto rounded-xl border border-border"><table className="w-full min-w-[900px] text-left text-sm"><thead><tr>{["Partner / Code", "Product", "Type", "Value", "Version", "Effective dates", "Status", "Actions"].map(label => <th key={label} className="p-3">{label}</th>)}</tr></thead><tbody>{items.map(row => <tr key={row.id} className="border-t border-border"><td className="p-3">{row.partner_name ?? (row.partner_id ? "Unavailable Partner" : "All Partners")}<small className="block">{groups.find(group => group.id === row.partner_id)?.partner_code ?? row.partner_id ?? "Default"}</small></td><td className="p-3">{row.product_name ?? "All loan products"}</td><td className="p-3">{row.calculation_type}</td><td className="p-3">{row.rate_or_amount}{row.calculation_type === "percentage" ? "%" : " INR"}<small className="block">{row.amount_basis?.replaceAll("_", " ")}</small></td><td className="p-3">{row.rule_version}</td><td className="p-3">{new Date(row.effective_from).toLocaleString()}<span className="block">{row.superseded_at || row.effective_until ? new Date(row.superseded_at ?? row.effective_until!).toLocaleString() : "No end date"}</span></td><td className="p-3">{(row.superseded_at || row.effective_until) && new Date(row.superseded_at ?? row.effective_until!).getTime() <= Date.now() ? "Historical / " : ""}{row.status}</td><td className="p-3"><details><summary className="cursor-pointer rounded-lg border border-border px-3 py-2">View / History</summary><p className="my-2 whitespace-pre-wrap">{row.label} / {row.terms}</p>{owner && <Button size="sm" variant="secondary" onClick={() => { setReplacing(row); setOpen(true); }}>Create prospective replacement</Button>}</details></td></tr>)}</tbody></table></div>;

  return <SimplePageLayout title="Commission Rules" subtitle="Percentage commission uses the published approved or disbursed amount basis after confirmed disbursement. Partner overrides take precedence, then product-specific defaults. Each earning keeps its exact rule version.">

    <ErrorBanner message={error} />{owner && <div className="mb-4 flex flex-wrap items-center gap-3"><Button onClick={() => {setSelectedPartner(initialPartnerId);setMultiOpen(true);}}>Create Commission</Button><Button variant="secondary" onClick={() => {setHistoric(!historic);setPage(1);setDetails(null);}}>{historic ? "Commission Rules" : "Historic Management"}</Button><Button variant="secondary" onClick={() => {setReplacing(null);setOpen(true);}}>Configure default / single-product commission</Button><Link className="rounded-lg border border-border bg-card px-3 py-2 text-sm no-underline" to="/commission-rules/legacy">Historical rule management</Link></div>}

    {owner && !historic && <div className="mb-4 flex flex-wrap gap-3"><FormField label="Partner name or code" value={search} onChange={event => {setSearch(event.target.value);setPage(1);}}/><label>Status<select className="block rounded-lg border border-border p-2" value={status} onChange={event => {setStatus(event.target.value);setPage(1);}}><option value="">All versions</option><option value="active">Active</option><option value="inactive">Inactive</option></select></label></div>}

    {loading ? <p role="status">Loading rules...</p> : owner && !historic ? !groups.length ? <p>No commission rules match these filters.</p> : <div className="overflow-x-auto rounded-xl border border-border"><table className="w-full min-w-[650px] text-left text-sm"><thead><tr>{["Partner code", "Partner name", "Products", "Status", "Actions"].map(label => <th className="p-3" key={label}>{label}</th>)}</tr></thead><tbody>{groups.map(group => <tr key={group.id ?? "defaults"} className="border-t border-border"><td className="p-3">{group.partner_code}</td><td className="p-3">{group.partner_name}</td><td className="p-3">{group.product_count} products / {group.versions} versions</td><td className="p-3">{group.statuses.join(" / ")}</td><td className="p-3"><div className="flex flex-wrap gap-2"><Button size="sm" variant="secondary" onClick={() => {setDetails(group.id ?? "defaults");setDetailPage(1);}}>View</Button>{group.id && <Button size="sm" onClick={() => {setSelectedPartner(group.id!);setMultiOpen(true);}}>Create Commission</Button>}</div></td></tr>)}</tbody></table></div> : rows.length ? owner ? ruleTable(rows) : <div className="space-y-4">{rows.map(row => <article key={row.id} className="rounded-card border border-border bg-card p-4"><h2 className="font-semibold">{row.label} · Version {row.rule_version}</h2><p className="my-2 text-sm">{row.partner_name ?? (row.partner_id ? "Unavailable Partner" : "All Partners")} · {row.product_name ?? (row.product_id ? "Unavailable product" : "All loan products")}</p><p>{row.rate_or_amount}{row.calculation_type === "percentage" ? `% of ${row.amount_basis === "approved_amount" ? "Approved Amount" : "Disbursed Amount"}` : " INR once per case under an approved fixed contract"}</p><p className="my-2 text-sm">{new Date(row.effective_from).toLocaleString()} — {row.superseded_at ? new Date(row.superseded_at).toLocaleString() : row.effective_until ? new Date(row.effective_until).toLocaleString() : "No end date"} · {row.status}</p><p className="whitespace-pre-wrap text-sm">{row.terms}</p>{owner && <Button size="sm" variant="secondary" onClick={() => { setReplacing(row); setOpen(true); }}>Create prospective replacement</Button>}</article>)}</div> : <p>No event-based commission rules have been published.</p>}

    {details !== null && <Modal open size="lg" title="Partner commission configurations and history" onClose={() => setDetails(null)}>{detailLoading ? <p role="status">Loading configurations...</p> : <>{ruleTable(rows)}<Pagination page={detailPage} pageSize={20} totalItems={detailTotal} totalPages={Math.max(1,Math.ceil(detailTotal/20))} onPageChange={setDetailPage}/></>}</Modal>}

    <Pagination page={page} pageSize={20} totalItems={total} totalPages={Math.max(1, Math.ceil(total / 20))} onPageChange={setPage} />

    {multiOpen && <MultiProductRules partnerId={selectedPartner} onClose={() => setMultiOpen(false)} onSaved={() => { setMultiOpen(false); setRevision(value => value + 1); }} />}

    {open && <RuleWizard initialPartnerId={initialPartnerId} prior={replacing} onClose={() => setOpen(false)} onSaved={() => { setOpen(false); setRevision(value => value + 1); }} />}

  </SimplePageLayout>;

}



function RuleWizard({ prior, initialPartnerId, onClose, onSaved }: { prior: FinancialRule | null; initialPartnerId: string; onClose: () => void; onSaved: () => void }) {

  const [key] = useState(() => crypto.randomUUID()); const [step, setStep] = useState(1); const [busy, setBusy] = useState(false); const [error, setError] = useState<string | null>(null);

  const [partners, setPartners] = useState<{ id: string; full_name: string }[]>([]); const [products, setProducts] = useState<{ id: string; name: string }[]>([]);

  const [label, setLabel] = useState(prior?.label ?? ""); const [partner, setPartner] = useState(prior?.partner_id ?? initialPartnerId); const [product, setProduct] = useState(prior?.product_id ?? "");

  const [type, setType] = useState(prior?.calculation_type ?? "percentage"); const [rate, setRate] = useState(prior?.rate_or_amount ?? ""); const [fixed, setFixed] = useState(false);

  const [basis,setBasis]=useState(prior?.amount_basis ?? "disbursed_amount");

  const [status, setStatus] = useState("active");

  const [from, setFrom] = useState(""); const [until, setUntil] = useState(""); const [minimum, setMinimum] = useState(""); const [maximum, setMaximum] = useState(""); const [terms, setTerms] = useState(prior?.terms ?? "");

  const selectedPartnerId = prior?.partner_id ?? initialPartnerId;

  useEffect(() => { Promise.all([apiRequest<{ id: string; full_name: string }[]>("/referral-partners?page_size=100"), apiRequest<{ id: string; name: string }[]>("/loan-products?page_size=100")]).then(async ([p, products]) => { if (selectedPartnerId && !p.some(item => item.id === selectedPartnerId)) p = [...p, await apiRequest<{ id: string; full_name: string }>(`/referral-partners/${encodeURIComponent(selectedPartnerId)}`)]; setPartners(p); setProducts(products); }).catch(err => setError(getErrorMessage(err))); }, [selectedPartnerId]);

  return <Modal open title={`Commission Rule — ${step === 1 ? "Scope" : step === 2 ? "Contract" : "Review and Publish"}`} onClose={onClose}>

    <ErrorBanner message={error} /><form onSubmit={async event => { event.preventDefault(); if (step < 3) { setStep(step + 1); return; } setBusy(true); setError(null); try { await publishFinancialRule({ request_key: key, label, partner_id: partner || null, product_id: product || null, calculation_type: type, amount_basis:basis, rate_or_amount: rate, fixed_contract_approved: fixed, effective_from: new Date(from).toISOString(), effective_until: until ? new Date(until).toISOString() : null, minimum_amount: minimum || null, maximum_amount: maximum || null, terms, status, supersedes_id: prior?.id ?? null }); onSaved(); } catch (err) { setError(getErrorMessage(err)); } finally { setBusy(false); } }}>

      <fieldset disabled={busy}>{step === 1 && <><FormField label="Rule Name" required maxLength={200} value={label} onChange={event => setLabel(event.target.value)} /><label className="my-3 block">Applicable Partner<select disabled={!!prior} value={partner} onChange={event => setPartner(event.target.value)} className="block w-full rounded border border-border p-2"><option value="">All Partners</option>{partners.map(p => <option key={p.id} value={p.id}>{p.full_name}</option>)}</select></label><label className="my-3 block">Loan Product<select disabled={!!prior} value={product} onChange={event => setProduct(event.target.value)} className="block w-full rounded border border-border p-2"><option value="">All Products</option>{products.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label></>}

      {step === 2 && <><label className="my-3 block">Published Status<select className="block w-full rounded border border-border p-2" value={status} onChange={event => setStatus(event.target.value)}><option value="active">Active</option><option value="inactive">Inactive (a replacement retires the prior version prospectively)</option></select></label><label className="my-3 block">Calculation Type<select value={type} onChange={event => setType(event.target.value as "percentage" | "flat")} className="block w-full rounded border border-border p-2"><option value="percentage">Percentage</option><option value="flat">Fixed Amount</option></select></label><label className="my-3 block">Commission Calculation Amount Basis<select className="block w-full rounded border border-border p-2" value={basis} onChange={event=>setBasis(event.target.value as "approved_amount"|"disbursed_amount")}><option value="approved_amount">Approved Amount</option><option value="disbursed_amount">Disbursed Amount</option></select></label><FormField label="Rate / Amount" type="number" required min="0.0001" step="0.0001" max={type === "percentage" ? 100 : undefined} value={rate} onChange={event => setRate(event.target.value)} />{type === "flat" && <label className="my-3 block"><input type="checkbox" required checked={fixed} onChange={event => setFixed(event.target.checked)} /> The approved contract explicitly permits a fixed amount once per case.</label>}<FormField label="Effective From" type="datetime-local" required value={from} onChange={event => setFrom(event.target.value)} /><FormField label="Effective Until (optional)" type="datetime-local" value={until} onChange={event => setUntil(event.target.value)} /><FormField label="Minimum Commission per Event (optional)" type="number" min="0" step="0.01" value={minimum} onChange={event => setMinimum(event.target.value)} /><FormField label="Maximum Commission per Event (optional)" type="number" min="0" step="0.01" value={maximum} onChange={event => setMaximum(event.target.value)} /><label className="my-3 block">Terms and Conditions<textarea required minLength={3} maxLength={4000} value={terms} onChange={event => setTerms(event.target.value)} className="block w-full rounded border border-border p-2" /></label></>}

      {step === 3 && <div className="mb-5 space-y-3 text-sm"><p>{label}: {rate}{type === "percentage" ? "%" : " INR once per case"}</p><p>Scope: {partners.find(item=>item.id===partner)?.full_name ?? (partner?"Unavailable Partner":"All Partners")} / {products.find(item=>item.id===product)?.name ?? (product?"Unavailable product":"All loan products")}</p><p>Effective: {from} — {until || "No end date"}</p><p>Trigger: confirmed eligible disbursement. Basis: {basis === "approved_amount" ? "Approved Amount (earned once per application)" : "Disbursed Amount (per confirmed tranche)"}.</p><p className="whitespace-pre-wrap">{terms}</p><p>Publishing preserves existing earning snapshots. Overlapping active periods will be rejected.</p></div>}

      <div className="mt-5 flex gap-3">{step > 1 && <Button type="button" variant="secondary" onClick={() => setStep(step - 1)}>Back</Button>}<Button type="submit" loading={busy}>{step === 3 ? "Confirm and Publish Version" : "Continue"}</Button></div></fieldset>

    </form>

  </Modal>;

}
