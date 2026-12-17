import { useState } from "react";
import { Button } from "@/components/buttons/Button";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { apiRequest } from "@/shared/api/client";
import { getErrorMessage } from "@/shared/api/errors";

interface Result {dry_run:boolean;total:number;counts:Record<string,number>;records:{id:string;version:number;result:string}[]}
export function CommissionReconciliation({onApplied}:{onApplied:()=>void}) {
  const [ids,setIds]=useState("");const [preview,setPreview]=useState<Result|null>(null);const [busy,setBusy]=useState(false);const [error,setError]=useState<string|null>(null);
  const run=async(apply:boolean)=>{setBusy(true);setError(null);try{const records=apply?preview?.records.map(row=>({id:row.id,version:row.version})):[...new Set(ids.split(/[\s,]+/).filter(Boolean))].map(id=>({id}));const result=await apiRequest<Result>("/referral-partners/portal/commission-reconciliation",{method:"POST",body:JSON.stringify({record_type:"application",records,apply})});setPreview(result);if(apply)onApplied();}catch(err){setError(getErrorMessage(err));}finally{setBusy(false);}};
  return <details className="my-4 rounded border border-border bg-card p-4"><summary className="cursor-pointer font-semibold">Reconcile missing commissions</summary><p className="my-3 text-sm">Review up to 100 canonical application database IDs. Existing financial history is preserved; missing confirmed evidence or contracts require review. Preview does not post earnings.</p><label className="block text-sm">Application database IDs<textarea className="my-2 block w-full rounded border border-border p-2" rows={3} value={ids} onChange={event=>{setIds(event.target.value);setPreview(null);}}/></label><ErrorBanner message={error}/><Button type="button" loading={busy} disabled={!ids.trim()} onClick={()=>void run(false)}>Preview reconciliation</Button>{preview&&<><p className="my-3 text-sm">{preview.dry_run?"Preview":"Applied"}: {preview.total} applications checked.</p><ul className="my-3 text-sm">{Object.entries(preview.counts).map(([reason,count])=><li key={reason}>{reason.replaceAll("_"," ")}: {count}</li>)}</ul>{preview.dry_run&&<Button type="button" loading={busy} variant="secondary" onClick={()=>void run(true)}>Apply reviewed reconciliation</Button>}</>}</details>;
}
