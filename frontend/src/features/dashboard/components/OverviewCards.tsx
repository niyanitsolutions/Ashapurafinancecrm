import { metricValue } from "../overviewFormat";
import { Link } from "react-router-dom";
import type { DashboardMetric } from "../analyticsApi";

export function OverviewCard({item,total,today,label,route,onSelect}:{item:DashboardMetric;total?:DashboardMetric;today?:DashboardMetric;label:string;route:string|null;onSelect:()=>void}){
  const names:Record<string,string>={leads_fresh:"Fresh Leads",document_collection:"Document Collection",leads_assigned_total:"Assigned",daily_total:"Daily Follow-up Data",daily_transferred:"Transferred",daily_reeligible:"Re-Eligible",daily_disburse:"Disburse",daily_rejected:"Rejected",daily_topup:"Top-up",daily_pending:"Follow-up Pending",daily_next:"Next Follow-up",daily_overdue:"Overdue Follow-up"};
  const name=names[item.key]??item.label;
  const balance=["commission_pending","commission_payable","commission_outstanding"].includes(item.key);
  const value=(metric?:DashboardMetric)=>metric?metricValue(metric):"Unavailable";
  return <article aria-label={name} className="min-w-0 rounded-xl border border-border bg-card p-4 shadow-sm">
    <h3 className="text-sm font-semibold text-text">{name}</h3>
    {balance?<><p className="mt-3 break-words text-xl font-bold">{metricValue(item)}</p><p className="mt-1 text-xs text-textSecondary">Current balance · selected ledger cohort · {item.unit}</p></>:<dl className="mt-3 grid grid-cols-3 gap-2 text-xs">
      {[["Total",total],[label,item],["Today",today]].map(([name,metric])=><div key={String(name)} className="min-w-0"><dt className="text-textSecondary">{String(name)}</dt><dd className="mt-1 break-words text-base font-bold tabular-nums" aria-label={`${item.label} ${name}: ${(metric as DashboardMetric|undefined)?.value ?? "Unavailable"}`}>{value(metric as DashboardMetric|undefined)}</dd></div>)}
    </dl>}
    <p className="mt-2 text-[11px] text-textSecondary">{item.unit}</p>
    {route?<Link aria-label={`View ${item.label} records`} to={route} className="mt-3 inline-flex min-h-9 items-center rounded-lg border border-primary/25 bg-primary/5 px-3 text-xs font-semibold text-primary-dark">View Records →</Link>:<button type="button" aria-label={`View ${item.label} records`} disabled={item.value==null} onClick={onSelect} className="mt-3 inline-flex min-h-9 items-center rounded-lg border border-primary/25 bg-primary/5 px-3 text-xs font-semibold text-primary-dark disabled:opacity-40">View Records →</button>}
    <details className="mt-2 text-[11px] text-textSecondary"><summary className="cursor-pointer">Definition &amp; source</summary><p className="mt-2 leading-relaxed">{item.definition}</p></details>
  </article>;
}
