import { useEffect, useState } from "react";
import { Button } from "@/components/buttons/Button";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { useAuth } from "@/features/auth/useAuth";
import { apiRequest } from "@/shared/api/client";
import { getErrorMessage } from "@/shared/api/errors";

export interface PortalPolicy {
  show_approved_amount: boolean;
  show_disbursed_amount: boolean;
  selected_enabled: boolean;
  selected_ids: string[];
}
interface Settings { version: number; customer: PortalPolicy; partner: PortalPolicy }
interface Option { id: string; label: string; reference: string; mobile: string }
const endpoint = "/company-settings/financial-visibility";

function Selections({kind, policy, onChange}: {kind:"customer"|"partner";policy:PortalPolicy;onChange:(value:PortalPolicy)=>void}) {
  const [search,setSearch]=useState("");
  const [options,setOptions]=useState<Option[]>([]);
  const [selected,setSelected]=useState<Record<string,Option>>({});
  const [open,setOpen]=useState(false);
  const [loading,setLoading]=useState(false);
  const [error,setError]=useState<string|null>(null);
  useEffect(()=>{
    if(!policy.selected_ids.length)return;
    let active=true;
    const groups=Array.from({length:Math.ceil(policy.selected_ids.length/50)},(_,index)=>policy.selected_ids.slice(index*50,index*50+50));
    Promise.all(groups.map(ids=>apiRequest<Option[]>(`${endpoint}/options?kind=${kind}&ids=${encodeURIComponent(ids.join(","))}`))).then(parts=>parts.flat()).then(rows=>{if(active)setSelected(previous=>({...previous,...Object.fromEntries(rows.map(row=>[row.id,row]))}));}).catch(err=>{if(active)setError(getErrorMessage(err));});
    return()=>{active=false;};
  },[kind,policy.selected_ids]);
  useEffect(()=>{
    if(!policy.selected_enabled)return;
    let active=true;setLoading(true);setOptions([]);setError(null);
    const timer=setTimeout(()=>{apiRequest<Option[]>(`${endpoint}/options?kind=${kind}&search=${encodeURIComponent(search)}`).then(rows=>{if(active)setOptions(rows);}).catch(err=>{if(active)setError(getErrorMessage(err));}).finally(()=>{if(active)setLoading(false);});},200);
    return()=>{active=false;clearTimeout(timer);};
  },[kind,search,policy.selected_enabled]);
  return <div className="mt-4 min-w-0">
    <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={policy.selected_enabled} onChange={event=>onChange({...policy,selected_enabled:event.target.checked})}/>Allow selected {kind}s to see both Approved Amount and Disbursed Amount.</label>
    {policy.selected_enabled && <div className="mt-3">
      <label className="block text-sm">Search {kind}s<input role="combobox" aria-expanded={open} aria-controls={`${kind}-financial-options`} aria-autocomplete="list" className="mt-1 w-full rounded border border-border bg-card px-3 py-2" value={search} onFocus={()=>setOpen(true)} onKeyDown={event=>{if(event.key==="Enter")event.preventDefault();if(event.key==="Escape")setOpen(false);}} onChange={event=>{setSearch(event.target.value);setOpen(true);}} placeholder={`Search name, mobile or ${kind} reference`}/></label>
      {open && <div className="mt-1 max-h-56 overflow-y-auto rounded border border-border bg-card p-2" id={`${kind}-financial-options`} role="listbox" aria-label={`${kind} search results`} aria-multiselectable="true">
        {loading && <p role="status" className="p-2 text-sm">Searching…</p>}
        {!loading && options.length===0 && <p className="p-2 text-sm">No {kind}s available.</p>}
        {!loading && options.map(option=><button key={option.id} type="button" role="option" aria-selected={policy.selected_ids.includes(option.id)} className="block w-full rounded px-3 py-2 text-left text-sm hover:bg-primary/10" onClick={()=>{const included=policy.selected_ids.includes(option.id);setSelected(previous=>({...previous,[option.id]:option}));onChange({...policy,selected_ids:included?policy.selected_ids.filter(id=>id!==option.id):[...policy.selected_ids,option.id]});}}>{policy.selected_ids.includes(option.id)?"✓ ":""}{option.label}<span className="block text-xs text-text/60">{option.reference} · {option.mobile}</span></button>)}
      </div>}
      {open && <Button type="button" size="sm" variant="secondary" onClick={()=>setOpen(false)}>Close {kind} results</Button>}
    </div>}
    <div className="mt-3 flex flex-wrap gap-2" aria-label={`Selected ${kind}s`}>{policy.selected_ids.map(id=><span key={id} className="inline-flex max-w-full items-center gap-2 break-words rounded border border-primary/30 bg-primary/5 px-2 py-1 text-sm">{selected[id]?.label ?? "Unavailable record"}<button type="button" aria-label={`Remove ${selected[id]?.label ?? kind}`} onClick={()=>onChange({...policy,selected_ids:policy.selected_ids.filter(value=>value!==id)})}>×</button></span>)}</div>
    {!policy.selected_enabled && policy.selected_ids.length>0 && <p className="mt-2 text-xs text-text/60">Selections are saved but do not grant access while this exception is off.</p>}
    <ErrorBanner message={error}/>
  </div>;
}

export function OwnerFinancialVisibilitySettings() {
  const [settings,setSettings]=useState<Settings|null>(null);
  const [error,setError]=useState<string|null>(null);
  const [busy,setBusy]=useState(false);
  const [saved,setSaved]=useState(false);
  const load=()=>{setError(null);apiRequest<Settings>(endpoint).then(setSettings).catch(err=>setError(getErrorMessage(err)));};
  useEffect(load,[]);
  return <section className="mb-6 rounded-card border border-border bg-card p-4 sm:p-6" aria-label="Financial Visibility Settings"><h2 className="text-lg font-semibold">Financial Visibility Settings</h2><ErrorBanner message={error}/>
    {!settings && <p role="status" className="mt-3 text-sm">Loading financial visibility settings…</p>}
    {settings && <form onSubmit={async event=>{event.preventDefault();if(busy)return;setBusy(true);setSaved(false);setError(null);try{setSettings(await apiRequest<Settings>(endpoint,{method:"PUT",body:JSON.stringify(settings)}));setSaved(true);}catch(err){setError(getErrorMessage(err));}finally{setBusy(false);}}}>
      <fieldset disabled={busy} className="mt-4 grid min-w-0 gap-6 lg:grid-cols-2">{(["customer","partner"] as const).map(kind=><section key={kind} className="min-w-0 rounded border border-border p-4" aria-label={`${kind === "customer"?"Customer":"Partner"} Portal Financial Visibility`}><h3 className="font-semibold">{kind === "customer"?"Customer":"Partner"} Portal Financial Visibility</h3><p className="my-3 text-sm text-text/60">Global visibility</p>
        <label className="mb-3 flex items-start gap-2 text-sm"><input type="checkbox" checked={settings[kind].show_disbursed_amount} onChange={event=>{setSaved(false);setSettings({...settings,[kind]:{...settings[kind],show_disbursed_amount:event.target.checked}});}}/>Show Disbursed Amount to all {kind}s.</label>
        <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={settings[kind].show_approved_amount} onChange={event=>{setSaved(false);setSettings({...settings,[kind]:{...settings[kind],show_approved_amount:event.target.checked}});}}/>Show Approved Amount to all {kind}s.</label>
        <Selections kind={kind} policy={settings[kind]} onChange={policy=>{setSaved(false);setSettings({...settings,[kind]:policy});}}/>
      </section>)}</fieldset><div className="mt-4 flex flex-wrap gap-3"><Button type="submit" loading={busy}>Save financial visibility</Button><Button type="button" variant="secondary" disabled={busy} onClick={()=>{setSaved(false);load();}}>Reload saved settings</Button></div>
    </form>}{saved && <p role="status" className="mt-3 text-sm text-success">Financial visibility settings saved.</p>}
  </section>;
}

export function FinancialVisibilitySettings() {
  const {role}=useAuth();
  return role==="owner"?<OwnerFinancialVisibilitySettings/>:null;
}
