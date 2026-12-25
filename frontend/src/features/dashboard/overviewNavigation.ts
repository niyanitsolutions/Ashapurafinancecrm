import type { DashboardAnalytics, DashboardMetric } from "./analyticsApi";
import type { DashboardFilters } from "./DashboardFiltersContext";

export function overviewRoute(item: DashboardMetric, filters: DashboardFilters, report?: DashboardAnalytics): string | null {
  // Lead lists do not consume dashboard date/employee parameters. Use the existing
  // accurately filtered matching-records view rather than a misleading module link.
  if (!item.key.startsWith("daily_")) return null;
  if(["daily_disburse","daily_transferred"].includes(item.key) && filters.range !== "all_time") return null;
  const params = new URLSearchParams();
  if (filters.employeeId) params.set("employee", filters.employeeId);
  if (report?.period_bounds?.start_date) params.set("date_from", report.period_bounds.start_date);
  if (report?.period_bounds?.end_date) params.set("date_to", report.period_bounds.end_date);
  const workflows: Record<string,string>={daily_reeligible:"reeligible",daily_disburse:"disburse",daily_topup:"topup"};
  if(workflows[item.key]) params.set("workflow",workflows[item.key]);
  if(item.key==="daily_pending") params.set("status","FOLLOW UP PENDING");
  if(item.key==="daily_next") params.set("status","NEXT FOLLOW UP");
  if(item.key==="daily_overdue") params.set("overdue","true");
  const path=item.key==="daily_transferred"?"/daily-operations/transferred":item.key==="daily_rejected"?"/daily-operations/rejected":"/daily-operations/follow-ups";
  // Product/source filtering is not consumed by the Daily page. Preserve it in
  // the existing dashboard drill-down instead of dropping a selected constraint.
  if(filters.sourceId||filters.productCategory)return null;
  return `${path}?${params}`;
}
