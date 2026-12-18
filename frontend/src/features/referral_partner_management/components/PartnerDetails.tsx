import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Button, BUTTON_BASE_CLASSES, BUTTON_SIZE_CLASSES, BUTTON_VARIANT_CLASSES } from "@/components/buttons/Button";
import { Modal } from "@/components/overlays/Modal";
import { Pagination } from "@/components/tables/Pagination";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { apiRequest, apiRequestRaw } from "@/shared/api/client";
import { getErrorMessage } from "@/shared/api/errors";
import type { ReferralPartner } from "../api";
import { money, type FinancialRule, type Ledger } from "../financeApi";
import { getKyc, type KycRecord } from "../kycApi";
import { PrivateKycPreview } from "./PrivateKycPreview";

export const partnerLinkClass = `${BUTTON_BASE_CLASSES} ${BUTTON_SIZE_CLASSES.sm} ${BUTTON_VARIANT_CLASSES.secondary} no-underline`;
export function PartnerDetails({ partner, owner, onClose }: {partner:ReferralPartner;owner:boolean;onClose:()=>void}) {
  const [profile,setProfile]=useState(partner);
  const [settings,setSettings]=useState<Record<string,unknown>|null>(null);
  const [kyc,setKyc]=useState<KycRecord|null>(null);
  const [metrics,setMetrics]=useState<Record<string,unknown>|null>(null);
  const [rules,setRules]=useState<FinancialRule[]>([]); const [rulePage,setRulePage]=useState(1);const [ruleTotal,setRuleTotal]=useState(0);
  const [ledger,setLedger]=useState<Ledger[]>([]);const [ledgerPage,setLedgerPage]=useState(1);const [ledgerTotal,setLedgerTotal]=useState(0);
  const [errors,setErrors]=useState<string[]>([]); const [loading,setLoading]=useState(true);const [preview,setPreview]=useState<string|null>(null);
  useEffect(()=>{let active=true;setLoading(true);setErrors([]);
    const request=async<T,>(load:()=>Promise<T>,save:(value:T)=>void)=>{try{const value=await load();if(active)save(value);}catch(error){if(active)setErrors(current=>[...current,getErrorMessage(error)]);}};
    const jobs=[request(()=>apiRequest<ReferralPartner>(`/referral-partners/${partner.id}`),setProfile)];
    if(owner)jobs.push(request(()=>apiRequest<Record<string,unknown>>(`/referral-partners/portal/settings/${partner.id}`),setSettings),request(()=>getKyc(partner.id),setKyc),request(()=>apiRequest<Record<string,unknown>>(`/referral-partners/portal/metrics?partner_id=${partner.id}`),setMetrics));
    Promise.all(jobs).finally(()=>{if(active)setLoading(false);});return()=>{active=false;};
  },[partner.id,owner]);
  useEffect(()=>{if(!owner)return;let active=true;
    apiRequestRaw<FinancialRule[]>(`/referral-partners/portal/financial-rules?partner_id=${partner.id}&page=${rulePage}&page_size=20`).then(result=>{if(active){setRules(result.data??[]);setRuleTotal(result.meta?.pagination?.total??0);}}).catch(error=>{if(active)setErrors(current=>[...current,getErrorMessage(error)]);});
    return()=>{active=false;};
  },[owner,partner.id,rulePage]);
  useEffect(()=>{if(!owner)return;let active=true;
    apiRequestRaw<Ledger[]>(`/referral-partners/portal/ledger?partner_id=${partner.id}&page=${ledgerPage}&page_size=20`).then(result=>{if(active){setLedger(result.data??[]);setLedgerTotal(result.meta?.pagination?.total??0);}}).catch(error=>{if(active)setErrors(current=>[...current,getErrorMessage(error)]);});
    return()=>{active=false;};
  },[owner,partner.id,ledgerPage]);
  return <Modal open size="lg" title="Partner details" onClose={onClose}>
    {errors.map((error,index)=><ErrorBanner key={index} message={error}/>)}{loading&&<p role="status">Loading Partner details...</p>}
    <dl className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-2">{Object.entries({"Partner":profile.full_name,"Code":profile.partner_code,"Mobile":profile.mobile,"Email":profile.email,"Business":profile.business_name,"Status":profile.approval_status,"KYC":profile.kyc_status,"Created":new Date(profile.created_at).toLocaleString()}).map(([label,value])=><div key={label}><dt className="text-textSecondary">{label}</dt><dd>{value||"Not provided"}</dd></div>)}</dl>
    {owner&&<><section className="mt-5 border-t border-border pt-4"><h2 className="font-semibold">KYC and address</h2>{kyc&&<><p>{kyc.status}</p><dl className="grid gap-2 text-sm sm:grid-cols-2">{Object.entries(kyc.answers).map(([key,value])=><div key={key}><dt>{key.replaceAll("_"," ")}</dt><dd className="break-words">{typeof value==="object"?JSON.stringify(value):String(value??"Not provided")}</dd></div>)}</dl><div className="mt-3 flex flex-wrap gap-2">{kyc.documents.map(document=><Button key={document.id} size="sm" variant="secondary" onClick={()=>setPreview(document.id)}>View document</Button>)}</div></>}<Link className={`${partnerLinkClass} mt-3`} to={`/referral-partners/kyc-review?partner_id=${partner.id}`}>KYC Review</Link></section>
    <section className="mt-5 border-t border-border pt-4"><h2 className="font-semibold">Referral configuration</h2>{settings&&<dl className="space-y-2 text-sm">{["submission_mode","allowed_product_ids","restrictions","referral_activity_blocked","link_lifetime_days"].map(key=><div key={key}><dt>{key.replaceAll("_"," ")}</dt><dd className="break-words">{Array.isArray(settings[key])?(settings[key] as string[]).join(", ")||"All active products":String(settings[key]??"Not provided")}</dd></div>)}</dl>}<Link className={`${partnerLinkClass} mt-3`} to={`/referral-partners/${partner.id}/settings`}>Referral Settings</Link></section>
    <section className="mt-5 border-t border-border pt-4"><h2 className="font-semibold">Commission configurations - all versions</h2><div className="overflow-x-auto"><table className="w-full min-w-[650px] text-left text-sm"><thead><tr>{["Product","Type / Value","Version","Status","Effective dates"].map(label=><th className="p-2" key={label}>{label}</th>)}</tr></thead><tbody>{rules.map(rule=><tr key={rule.id} className="border-t border-border"><td className="p-2">{rule.product_name}</td><td className="p-2">{rule.calculation_type} / {rule.rate_or_amount}</td><td className="p-2">{rule.rule_version}</td><td className="p-2">{rule.status}</td><td className="p-2">{new Date(rule.effective_from).toLocaleString()} / {rule.superseded_at??rule.effective_until??"No end date"}</td></tr>)}</tbody></table></div>{!rules.length&&<p>No Partner-specific configurations.</p>}<Pagination page={rulePage} pageSize={20} totalItems={ruleTotal} totalPages={Math.max(1,Math.ceil(ruleTotal/20))} onPageChange={setRulePage}/><Link className={partnerLinkClass} to={`/commission-rules?partner_id=${partner.id}`}>Commission rules and defaults</Link></section>
    <section className="mt-5 border-t border-border pt-4"><h2 className="font-semibold">Commission summary and payment history</h2>{metrics&&<dl className="grid gap-3 sm:grid-cols-3">{Object.entries(metrics).filter(([key,value])=>key.endsWith("_minor")&&typeof value==="number").map(([key,value])=><div key={key}><dt className="text-sm">{key.replaceAll("_minor","").replaceAll("_"," ")}</dt><dd>{money(value as number)}</dd></div>)}</dl>}{ledger.map(entry=><details className="my-3 rounded-lg border border-border p-3" key={entry.id}><summary>{entry.application_code??entry.id} / {entry.payment_status_label??entry.status}</summary><p>{entry.product_name} / {entry.commission_status_label}</p>{entry.payments?.map(payment=><p className="break-words" key={payment.payment_id}>{payment.payment_date} / {money(payment.amount_minor)} / {payment.method} / {payment.reference}</p>)}</details>)}<Pagination page={ledgerPage} pageSize={20} totalItems={ledgerTotal} totalPages={Math.max(1,Math.ceil(ledgerTotal/20))} onPageChange={setLedgerPage}/></section></>}
    {preview&&<PrivateKycPreview id={preview} owner onClose={()=>setPreview(null)}/>}
  </Modal>;
}
