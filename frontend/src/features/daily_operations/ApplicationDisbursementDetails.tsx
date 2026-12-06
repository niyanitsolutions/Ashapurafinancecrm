import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { usePermissions } from "@/features/access_control/usePermissions";
import { apiRequest } from "@/shared/api/client";
import type { Row } from "./api";

export function ApplicationDisbursementDetails({applicationId}:{applicationId:string}) {
  const {can} = usePermissions();
  const allowed=can("daily_operations:follow-ups","view");
  const [row,setRow]=useState<Row | null>(null);
  const [error,setError]=useState(false);
  useEffect(()=>{
    if (!allowed) return;
    let active=true;
    void apiRequest<Row | null>(`/daily-operations/application-summary/${applicationId}`)
      .then(value=>{if(active){setRow(value);setError(false);}})
      .catch(()=>{if(active)setError(true);});
    return ()=>{active=false;};
  },[applicationId,allowed]);
  if (allowed && error) return <p role="alert" className="text-sm text-danger">Unable to load Daily Update disbursement details.</p>;
  if (!allowed || !row?.approved_amount) return null;
  const money=(value:unknown)=>Number(value).toLocaleString("en-IN",{style:"currency",currency:"INR"});
  return <section className="my-4 rounded-card border border-border bg-card p-4"><h3 className="font-semibold">Daily Update disbursement details</h3><dl className="mt-3 grid sm:grid-cols-2 gap-3 text-sm">
    <div><dt>Approved Bank Name</dt><dd>{String(row.approved_bank_name)}</dd></div>
    <div><dt>Approved Amount</dt><dd>{money(row.approved_amount)}</dd></div>
    <div><dt>Disbursed Amount</dt><dd>{money(row.disbursed_amount)}</dd></div>
    <div><dt>Disbursement Date</dt><dd>{String(row.disbursed_at)}</dd></div>
    <div><dt>Next Eligibility Date</dt><dd>{row.topup_enabled && row.topup_eligibility_date ? String(row.topup_eligibility_date) : "No Top-up"}</dd></div>
  </dl><Link className="mt-3 inline-block text-primary underline text-sm" to={`/daily-operations/follow-ups?record=${row.id}`}>View disbursement and follow-up history</Link></section>;
}
