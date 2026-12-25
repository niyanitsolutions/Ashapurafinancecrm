import { expect, it } from "vitest";
import { overviewRoute } from "./overviewNavigation";
import type { DashboardMetric } from "./analyticsApi";
const item=(key:string):DashboardMetric=>({key,label:key,value:1,unit:"records",definition:"",route:null});
it("carries supported employee IDs, record dates and status/workflow filters",()=>{
  const result=overviewRoute(item("daily_next"),{range:"all_time",employeeId:"employee-id"});
  expect(result).toBe("/daily-operations/follow-ups?employee=employee-id&status=NEXT+FOLLOW+UP");
  expect(overviewRoute(item("daily_reeligible"),{range:"all_time"})).toBe("/daily-operations/follow-ups?workflow=reeligible");
});
it("never sends invented lead or financial date filters",()=>{
  expect(overviewRoute(item("leads_fresh"),{range:"this_month",employeeId:"id"})).toBeNull();
  expect(overviewRoute(item("daily_disburse"),{range:"this_month"})).toBeNull();
  expect(overviewRoute(item("daily_total"),{range:"all_time",sourceId:"id"})).toBeNull();
});
