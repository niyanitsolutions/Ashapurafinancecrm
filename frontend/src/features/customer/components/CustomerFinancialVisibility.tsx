import { useEffect, useState } from "react";
import { Button } from "@/components/buttons/Button";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { apiRequest } from "@/shared/api/client";
import { getErrorMessage } from "@/shared/api/errors";

interface Settings {version:number;show_approved_amount:boolean;show_disbursed_amount:boolean}

export function CustomerFinancialVisibility({applicationId,applicationVersion,onSaved}:{applicationId:string;applicationVersion:number;onSaved:()=>void}) {
  const [settings,setSettings]=useState<Settings|null>(null);
  const [error,setError]=useState<string|null>(null);
  const [busy,setBusy]=useState(false);
  const [saved,setSaved]=useState(false);
  const url=`/applications/${applicationId}/customer-financial-visibility`;
  useEffect(()=>{let active=true;setSettings(null);setError(null);apiRequest<Settings>(url).then(value=>{if(active)setSettings(value);}).catch(err=>{if(active)setError(getErrorMessage(err));});return()=>{active=false;};},[url,applicationVersion]);
  return <section className="my-4 rounded-card border border-border bg-card p-4" aria-label="Customer Portal Financial Visibility"><h3 className="font-semibold">Customer Portal Financial Visibility</h3><ErrorBanner message={error}/>{settings && <form onSubmit={async event=>{event.preventDefault();setBusy(true);setError(null);setSaved(false);try{const next=await apiRequest<Settings>(url,{method:"PUT",body:JSON.stringify({version:settings.version,show_approved_amount:settings.show_approved_amount,show_disbursed_amount:settings.show_disbursed_amount})});setSettings(next);setSaved(true);onSaved();}catch(err){setError(getErrorMessage(err));}finally{setBusy(false);}}}><fieldset disabled={busy} className="mt-3 flex flex-wrap items-center gap-4"><label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={settings.show_approved_amount} onChange={event=>{setSaved(false);setSettings({...settings,show_approved_amount:event.target.checked});}}/>Show Approved Amount in Customer Portal</label><label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={settings.show_disbursed_amount} onChange={event=>{setSaved(false);setSettings({...settings,show_disbursed_amount:event.target.checked});}}/>Show Disbursed Amount in Customer Portal</label><Button type="submit" loading={busy}>Save visibility</Button></fieldset></form>}{saved && <p role="status" className="mt-3 text-sm text-success">Customer financial visibility saved.</p>}</section>;
}
