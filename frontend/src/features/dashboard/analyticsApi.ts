import { apiRequest } from "@/shared/api/client";
import type { DashboardFilters } from "./DashboardFiltersContext";

export interface DashboardMetric {
  key: string; label: string; value: number | string | null; unit: string; definition: string; route: string | null;
  comparison?: { value: number; label: string };
}
export interface DashboardSeries { _id: string | null; count: number }
export interface DashboardActivity {
  id: string; at: string; actor_ref?: string | null; actor: string; event: string;
  module: string; reference?: string | null; route: string | null;
}
export interface DashboardSection {
  available?: boolean;
  cards: DashboardMetric[]; notes?: string[]; stages?: DashboardSeries[];
  statuses?: DashboardSeries[]; trend?: DashboardSeries[];
  sources?: DashboardSeries[];
  priorities?: { id: string; name: string; due_date: string; status: string }[];
  activities?: DashboardActivity[];
  kyc?: DashboardSeries[];
  top_partners?: { partner_id: string; name?: string | null; reference?: string | null; amount: string }[];
}
export interface DashboardAnalytics {
  generated_at: string; range: string; employee_id: string | null;
  sections: Record<string, DashboardSection>; navigation_note: string;
  periods?: {total:Record<string,DashboardSection>;today:Record<string,DashboardSection>};
  period_bounds?: {start_date?:string;end_date?:string};
  status_labels?: Record<string,string>;
  source_options?: { id: string; label: string }[];
}
export function dashboardParams(filters: DashboardFilters) {
  const params = new URLSearchParams({ range: filters.range });
  if (filters.range === "custom") {
    if (filters.startDate) params.set("start_date", filters.startDate);
    if (filters.endDate) params.set("end_date", filters.endDate);
  }
  if (filters.employeeId) params.set("employee", filters.employeeId);
  if (filters.productCategory) params.set("product_category", filters.productCategory);
  if (filters.sourceId) params.set("source_id", filters.sourceId);
  return params;
}
export const getOverview = (filters: DashboardFilters) => apiRequest<DashboardAnalytics>(`/dashboard/overview?${dashboardParams(filters)}`);
export const getAnalytics = (filters: DashboardFilters) => apiRequest<DashboardAnalytics>(`/dashboard/analytics?${dashboardParams(filters)}`);
export interface DashboardRecords {
  items: { id: string; reference: string; name?: string | null; status?: string | null; route: string | null }[];
  total: number; page: number; page_size: number;
}
export const getDashboardRecords = (filters: DashboardFilters, metric: string, page: number, partner?: string, stage?: string) => {
  const params = dashboardParams(filters);
  params.set("metric", metric); params.set("page", String(page));
  if (partner) params.set("partner", partner);
  if (stage) params.set("stage", stage);
  return apiRequest<DashboardRecords>(`/dashboard/analytics/records?${params}`);
};
export interface DashboardPerformance {
  items: ({ employee_id: string; name: string } & Record<string, number | string | null>)[];
  columns: { key: string; label: string }[]; total: number; page: number; page_size: number; note: string;
  activities?: DashboardActivity[];
}
export const getDashboardPerformance = (filters: DashboardFilters, page: number, sort: string, descending: boolean, compact = false) => {
  const params = dashboardParams(filters);
  if(compact) params.set("compact","true");
  params.set("page", String(page)); params.set("sort", sort); params.set("descending", String(descending));
  return apiRequest<DashboardPerformance>(`/dashboard/analytics/performance?${params}`);
};
export const getDashboardEmployees = (search: string, page: number) => apiRequest<{
  items: { id: string; name: string; status?: string | null }[]; total: number; page: number; page_size: number;
}>(`/dashboard/analytics/employees?${new URLSearchParams({ search, page: String(page) })}`);
