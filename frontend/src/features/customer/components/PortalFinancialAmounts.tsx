import { useFinancialPolicy } from "../financialPolicyContext";
import { formatISTDate } from "@/shared/dateFormat";
import type { PortalFinancialData } from "../api";

export function PortalFinancialAmounts({data}: {data:PortalFinancialData}) {
  const policy=useFinancialPolicy();
  if(data.approved_amount == null && data.disbursed_amount == null && !data.disbursed_at)return null;
  const money=(value:number)=>value.toLocaleString("en-IN",{style:"currency",currency:"INR"});
  return <dl className="my-4 grid gap-3 text-sm sm:grid-cols-3">
    {(!policy || policy.show_approved_amount) && data.approved_amount != null && <div><dt>Approved Amount</dt><dd>{money(data.approved_amount)}</dd></div>}
    {(!policy || policy.show_disbursed_amount) && data.disbursed_amount != null && <div><dt>Disbursed Amount</dt><dd>{money(data.disbursed_amount)}</dd></div>}
    {data.disbursed_at && <div><dt>Disbursement Date</dt><dd>{formatISTDate(data.disbursed_at)}</dd></div>}
  </dl>;
}
