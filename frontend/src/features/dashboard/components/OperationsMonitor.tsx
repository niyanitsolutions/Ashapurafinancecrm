import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/buttons/Button";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { usePermissions } from "@/features/access_control/usePermissions";
import { useAuth } from "@/features/auth/useAuth";
import { useDashboardFilters } from "@/features/dashboard/DashboardFiltersContext";
import { apiBlob, apiRequest } from "@/shared/api/client";
import { formatISTDateTime } from "@/shared/dateFormat";

interface Summary {
  team_options?: { id: string; name: string }[];
  employee_options?: { id: string; name: string }[];
  disbursements?: { cases: number; transactions: number; amount: number };
  tabs: Record<string, number>; cohort_leads: number; definition: string;
  lead_ownership?: { assigned: number; unassigned: number };
  lead_cohort_stages?: Record<string, number>;
  followups: { overdue: number; today: number; upcoming: number };
  priorities: { id: string; name: string; reference: string; due_at: string; route: string }[];
  workload: { employee_id: string | null; employee: string; leads: number; stages: Record<string, number> }[];
  workload_total: number;
  applications?: { total: number; submitted: number; draft: number };
  daily_followups?: { total: number; overdue: number; priorities: { id: string; name: string; due_date: string; route: string }[] };
  recent_submissions?: { id: string; name: string; reference: string; submitted_at: string; route: string }[];
  assignment?: { enabled: boolean; pending: number; failures: number; total_assigned: number };
}
const tabPaths: Record<string, string> = { fresh: "/leads", my_leads: "/leads/my", document_collection: "/leads/document-collection", rejected: "/leads/rejected", assigned: "/leads/assigned" };
type DrillDown = { total: number; items: { id: string; code: string; can_open: boolean; stage?: string; status?: string; transactions?: number; amount?: number }[] };

export function OperationsMonitor() {
  const { isOwner, can } = usePermissions();
  const { userId } = useAuth();
  const { filters } = useDashboardFilters();
  const [employee, setEmployee] = useState("");
  const [stage, setStage] = useState("");
  const [teamLead, setTeamLead] = useState("");
  const [leadBucket, setLeadBucket] = useState("");
  const [detailPage, setDetailPage] = useState(1);
  const [exportError, setExportError] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const [page, setPage] = useState(1);
  const params = new URLSearchParams({ range: filters.range, page: String(page) });
  if (filters.startDate) params.set("start_date", filters.startDate);
  if (filters.endDate) params.set("end_date", filters.endDate);
  if (filters.productCategory) params.set("product_category", filters.productCategory);
  if (filters.sourceId) params.set("source_id", filters.sourceId);
  if (employee) params.set("employee", employee);
  if (stage) params.set("stage", stage);
  if (teamLead) params.set("team_lead", teamLead);
  const detailParams = new URLSearchParams(params);
  detailParams.set("lead_bucket", leadBucket);
  detailParams.set("page", String(detailPage));
  const leadDetails = useQuery({
    queryKey: ["operations-lead-records", userId, detailParams.toString()],
    queryFn: () => apiRequest<{ lead_records?: DrillDown; application_records?: DrillDown; disbursement_records?: DrillDown }>(`/dashboard/operations?${detailParams}`),
    enabled: !!leadBucket && can("leads:leads", "view"),
  });
  const query = useQuery({ queryKey: ["operations-monitor", userId, params.toString()], queryFn: () => apiRequest<Summary>(`/dashboard/operations?${params}`), enabled: can("leads:leads", "view"), refetchInterval: 30000 });
  const employees = useQuery({ queryKey: ["monitor-employees", userId], queryFn: () => apiRequest<{ employees: { id: string; name: string }[] }>("/leads/auto-assignment"), enabled: isOwner });
  if (!can("leads:leads", "view")) return null;
  const data = query.data;
  const records = leadDetails.data?.lead_records ?? leadDetails.data?.application_records ?? leadDetails.data?.disbursement_records;
  const recordPath = leadBucket === "disbursements" ? "/loan-management/cases" : leadBucket.startsWith("applications_") ? "/applications" : "/leads";
  const openRecords = (bucket: string) => { setLeadBucket(bucket); setDetailPage(1); };
  const exportPermission = leadBucket === "disbursements" ? "loan_management:applications" :
    leadBucket.startsWith("applications_") ? "customer:customers" : "leads:leads";
  async function exportCurrentPage() {
    setExporting(true);
    setExportError(null);
    try {
      const params = new URLSearchParams(detailParams);
      params.set("export_page", "true");
      const file = await apiBlob(`/dashboard/operations?${params}`);
      const url = URL.createObjectURL(file);
      const link = document.createElement("a");
      link.href = url;
      link.download = "team-operations-page.csv";
      link.click();
      URL.revokeObjectURL(url);
    } catch (error) {
      setExportError(error instanceof Error ? error.message : "Could not export this page.");
    } finally {
      setExporting(false);
    }
  }
  return <section className="space-y-4 rounded-card border border-border bg-card p-4 sm:p-6" aria-label="CRM operations">
    <div className="flex flex-wrap items-center justify-between gap-3"><h3 className="font-semibold">{isOwner ? "Team operations" : "My work and priorities"}</h3>{isOwner && <Link className="text-sm text-primary underline" to="/settings/auto-assignment">Auto Assignment Settings</Link>}</div>
    <div className="flex flex-wrap gap-3">
      {(!!data?.team_options?.length || !!teamLead) && <label className="grid gap-1 text-sm">Reporting team
        <select className="rounded-lg border border-border bg-card p-2" value={teamLead}
          onChange={event => { setTeamLead(event.target.value); setEmployee(""); setPage(1); }}>
          <option value="">All authorized teams</option>
          {data?.team_options?.map(team => <option key={team.id} value={team.id}>{team.name}</option>)}
        </select>
      </label>}
      {(isOwner || !!data?.employee_options?.length || !!employee) && <label className="grid gap-1 text-sm">Employee<select className="rounded-lg border border-border bg-card p-2" value={employee} onChange={event => { setEmployee(event.target.value); setPage(1); setDetailPage(1); }}><option value="">All authorized employees</option>{(isOwner ? employees.data?.employees : data?.employee_options)?.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}</select></label>}
      <label className="grid gap-1 text-sm">Lead stage<select className="rounded-lg border border-border bg-card p-2" value={stage} onChange={event => { setStage(event.target.value); setPage(1); }}><option value="">All stages</option>{["fresh", "assigned", "document_collection", "loan_management", "rejected"].map(value => <option key={value} value={value}>{value.replaceAll("_", " ")}</option>)}</select></label>
    </div>
    <ErrorBanner message={query.error?.message ?? employees.error?.message ?? null} />
    {query.isLoading && <p role="status">Loading operational monitoring…</p>}
    {data && <>
      {data.disbursements && <button type="button" onClick={() => openRecords("disbursements")} className="block w-full rounded-card border border-border p-3 text-left">
        <span className="block font-medium">Confirmed loan disbursements</span>
        <span>{data.disbursements.cases} cases · {data.disbursements.transactions} transactions · {data.disbursements.amount.toLocaleString("en-IN", {style:"currency",currency:"INR"})}</span>
      </button>}
      {data.applications && <div className="flex flex-wrap gap-2">
        <Button variant="secondary" size="sm" onClick={() => openRecords("applications_all")}>{data.applications.total} total applications</Button>
        <Button variant="secondary" size="sm" onClick={() => openRecords("applications_submitted")}>{data.applications.submitted} submitted applications</Button>
        <Button variant="secondary" size="sm" onClick={() => openRecords("applications_draft")}>{data.applications.draft} draft applications</Button>
      </div>}
      <p className="text-xs text-textSecondary">{data.definition} Application counts use creation date and product; lead-source and stage filters apply to leads only.</p>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">{Object.entries(data.tabs).filter(([key]) => tabPaths[key]).map(([key, value]) => <Link key={key} to={tabPaths[key]} className="rounded-lg border border-border p-3 text-sm"><span className="capitalize">{key.replaceAll("_", " ")}</span><strong className="block text-xl">{value}</strong></Link>)}</div>
      {data.assignment && <p className="text-sm">Rotation {data.assignment.enabled ? "enabled" : "paused"} · {data.assignment.total_assigned} automatic assignments recorded · <Link className="text-primary underline" to="/settings/auto-assignment">{data.assignment.pending} waiting / {data.assignment.failures} needing attention</Link></p>}
      <div className="grid gap-6 lg:grid-cols-2"><div><h4 className="mb-2 font-medium">Scheduled lead follow-ups</h4><div className="mb-3 flex flex-wrap gap-2">{(["overdue", "today", "upcoming"] as const).map(bucket => <Button key={bucket} variant="secondary" size="sm" onClick={() => openRecords(`followups_${bucket}`)}>{data.followups[bucket]} {bucket}</Button>)}</div>
        <ul className="space-y-2 text-sm">{data.priorities.map(row => <li key={row.id}><Link className="text-primary underline" to={row.route}>{row.name} · {row.reference}</Link><span className="block text-xs text-textSecondary">{formatISTDateTime(row.due_at)}</span></li>)}</ul>{!data.priorities.length && <p className="text-sm text-textSecondary">No overdue or today's scheduled lead follow-ups.</p>}
      </div><div><h4 className="mb-2 font-medium">Recent submitted applications</h4>{data.applications ? <p className="mb-3 text-sm">{data.applications.submitted} submitted · {data.applications.draft} drafts in selected creation period</p> : <p className="text-sm text-textSecondary">Customer viewing permission is required.</p>}
        <ul className="space-y-2 text-sm">{data.recent_submissions?.map(row => <li key={row.id}><Link className="text-primary underline" to={row.route}>{row.name} ? {row.reference}</Link><span className="block text-xs text-textSecondary">{formatISTDateTime(row.submitted_at)}</span></li>)}</ul>{data.applications && !data.recent_submissions?.length && <p className="text-sm text-textSecondary">No submitted applications in this period.</p>}
      </div></div>
      {data.daily_followups && <div><h4 className="mb-2 font-medium">Daily Follow-up workspace</h4>
        <p className="mb-2 text-sm">{data.daily_followups.total} current records &middot; <Link className="text-primary underline" to="/daily-operations/follow-ups?overdue=true">{data.daily_followups.overdue} overdue</Link></p>
        <p className="mb-2 text-xs text-textSecondary">Uses current Daily Follow-up rules and employee scope across all dates and products. Open Daily Update for its full filters.</p>
        <ul className="space-y-2 text-sm">{data.daily_followups.priorities.map(row => <li key={row.id}><Link className="text-primary underline" to={row.route}>{row.name} &middot; Open daily follow-up</Link></li>)}</ul>
      </div>}
      <h4 className="font-medium">Lead workload in selected period ({data.cohort_leads})</h4>
      {data.lead_ownership && <div className="flex flex-wrap gap-2">
        {Object.entries({ all: data.cohort_leads, ...data.lead_ownership }).map(([bucket, count]) =>
          <Button key={bucket} variant="secondary" size="sm" onClick={() => { setLeadBucket(bucket); setDetailPage(1); }}>{count} {bucket === "all" ? "Leads" : bucket}</Button>
        )}
        {data.lead_cohort_stages && Object.entries({
          fresh: "fresh",
          assigned: "in assigned stage",
          document_collection: "document collection pending",
          rejected: "rejected",
          loan_management: "document collection completed",
        }).map(([stage, label]) =>
          <Button key={`stage_${stage}`} variant="secondary" size="sm" onClick={() => { setLeadBucket(`stage_${stage}`); setDetailPage(1); }}>
            {data.lead_cohort_stages?.[stage] ?? 0} {label}
          </Button>
        )}
      </div>}
      {leadBucket && <section aria-label="Filtered operations records" className="space-y-2 rounded border border-border p-3">
        <Button variant="secondary" size="sm" onClick={() => setLeadBucket("")}>Close records</Button>
        {(isOwner || can(exportPermission, "export")) && <Button variant="secondary" size="sm"
          disabled={exporting || leadDetails.isFetching || !records?.items.length} onClick={() => void exportCurrentPage()}>Export current page CSV</Button>}
        <ErrorBanner message={exportError}/>
        <ErrorBanner message={leadDetails.error?.message ?? null}/>
        {leadDetails.isFetching && <p role="status">Loading records…</p>}
        {records && <>
          <p>{records.total} records</p>
          <ul>{records.items.map(row => <li key={row.id}>
            {row.can_open ? <Link className="text-primary underline" to={`${recordPath}/${row.id}`}>{row.code}</Link> : row.code}
            {(row.stage || row.status) && <> · {row.stage ?? row.status}</>}
            {row.amount !== undefined && <> · {row.transactions} transactions · {row.amount.toLocaleString("en-IN", {style:"currency",currency:"INR"})}</>}
          </li>)}</ul>
          {!records.items.length && <p>No records on this page.</p>}
          <div className="flex gap-2">
            <Button size="sm" disabled={detailPage === 1} onClick={() => setDetailPage(detailPage - 1)}>Previous records</Button>
            <Button size="sm" disabled={detailPage * 20 >= records.total} onClick={() => setDetailPage(detailPage + 1)}>Next records</Button>
          </div>
        </>}
      </section>}
      <div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead><tr>{["Employee", "Leads", "Fresh", "Assigned stage", "Document Collection", "Rejected"].map(label => <th key={label} className="whitespace-nowrap border-b border-border p-2">{label}</th>)}</tr></thead><tbody>{data.workload.map(row => <tr key={row.employee_id ?? "unassigned"}><td className="p-2">{row.employee}</td><td className="p-2">{row.leads}</td>{["fresh", "assigned", "document_collection", "rejected"].map(key => <td key={key} className="p-2">{row.stages[key] ?? 0}</td>)}</tr>)}</tbody></table></div>
      {!data.workload.length && <p className="text-sm text-textSecondary">No leads match these filters.</p>}
      <div className="flex items-center gap-3"><Button variant="secondary" size="sm" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous workload</Button><span className="text-sm">Page {page}</span><Button variant="secondary" size="sm" disabled={page * 20 >= data.workload_total} onClick={() => setPage(page + 1)}>Next workload</Button></div>
    </>}
  </section>;
}
