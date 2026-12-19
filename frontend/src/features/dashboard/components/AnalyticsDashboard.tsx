import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Button } from "@/components/buttons/Button";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { Modal } from "@/components/overlays/Modal";
import { useAuth } from "@/features/auth/useAuth";
import { Icon, type IconName } from "@/theme/icons";
import { useDashboardFilters, type DashboardRange } from "../DashboardFiltersContext";
import { getAnalytics, getDashboardEmployees, getDashboardRecords, getDashboardPerformance, type DashboardMetric, type DashboardSeries } from "../analyticsApi";
import { getErrorMessage } from "../errors";
import { formatINR, formatINRCompact } from "../format";
import { DonutChart } from "./DonutChart";

const RANGES: [DashboardRange, string][] = [
  ["today", "Today"], ["this_week", "This Week"], ["this_month", "This Month"],
  ["last_month", "Last Month"], ["last_3_months", "Last 3 Months"], ["last_6_months", "Last 6 Months"],
  ["this_year", "This Year"], ["all_time", "All Time"], ["custom", "Custom"],
  ["last_week", "Last Week"], ["last_1_year", "Last 1 Year"],
];
const TITLES: Record<string, [string, string]> = {
  leads: ["Lead pipeline", "Current stages within the selected creation-date cohort"],
  applications: ["Applications", "Independent applications with separate creation and submission dates"],
  daily: ["Daily operations", "Existing customer grouping, working-record and transfer rules"],
  loans: ["Loan performance", "Case lifecycle and actual recorded disbursements"],
  invoices: ["Invoice overview", "Invoice-date reporting, separate from cash receipts"],
  insurance: ["Insurance performance", "Current case stages and actual policy issue dates"],
  partners: ["Partner network", "Canonical referral applications, without adding legacy lead mappings"],
  commission: ["Commission & partner payments", "Stored financial events and clearly separated current ledger-cohort balances"],
  employee_approvals: ["Employee verification", "Owner review by profile submission date"],
};
const inputClass = "mt-1 min-h-10 w-full min-w-0 rounded-lg border border-border bg-card px-3 py-2 text-sm text-text focus:outline-primary";
const pretty = (text: string | null) => text ? text.replaceAll("_", " ") : "Unspecified";

function metricValue(item: DashboardMetric) {
  if (item.value == null) return "Unavailable";
  if (item.unit !== "INR") return typeof item.value === "number" ? item.value.toLocaleString("en-IN") : item.value;
  if (typeof item.value === "number") return formatINR(item.value);
  // Invoice amounts arrive as canonical decimal strings; do not round large
  // balances through a binary floating-point conversion just to format them.
  const negative = item.value.startsWith("-");
  const [whole, fraction] = item.value.replace(/^-/, "").split(".");
  return `${negative ? "-" : ""}₹${BigInt(whole).toLocaleString("en-IN")}${fraction ? `.${fraction}` : ""}`;
}

function Metric({ item, onSelect }: { item: DashboardMetric; onSelect: () => void }) {
  const icon: IconName = item.key.startsWith("leads") ? "leads" : item.key.startsWith("daily") ? "clock" : item.key.startsWith("loan") ? "loan" : item.key.startsWith("commission") ? "commission" : item.key.startsWith("partner") ? "referral" : item.key.startsWith("invoice") ? "documents" : "applications";
  return <article className="min-w-0 rounded-xl border border-border bg-card p-4 shadow-sm transition-shadow hover:shadow-card">
    <div className="flex items-start justify-between gap-2"><p className="text-xs font-medium text-textSecondary">{item.label}</p><span className="rounded-lg bg-primary/10 p-1.5 text-primary-dark"><Icon name={icon} className="h-4 w-4" /></span></div>
    <p className="mt-2 break-words text-2xl font-bold tracking-tight text-text" aria-label={`${item.label}: ${item.value == null ? "Unavailable" : item.value}`}>
      {item.value == null ? <span className="text-base text-textSecondary">Unavailable</span> : metricValue(item)}
    </p><p className="mt-1 text-2xs text-textSecondary">{item.unit}</p>
    {item.comparison && <p className="mt-2 text-2xs text-textSecondary" title={item.comparison.label}>Previous period: {item.comparison.value.toLocaleString("en-IN")}{item.comparison.value > 0 && typeof item.value === "number" ? ` · ${((item.value - item.comparison.value) / item.comparison.value * 100).toFixed(1)}%` : ""}</p>}
    <button type="button" onClick={onSelect} disabled={item.value == null} className="mt-3 inline-flex min-h-9 items-center rounded-lg border border-primary/25 bg-primary/5 px-3 text-xs font-semibold text-primary-dark hover:bg-primary/10 disabled:opacity-40" aria-label={`View ${item.label} records`}>View records →</button>
    <details className="mt-3 text-xs text-textSecondary"><summary className="cursor-pointer font-medium text-text">Definition &amp; source</summary><p className="mt-2 leading-relaxed">{item.definition}</p>
      {item.route && <Link className="mt-3 inline-flex min-h-9 items-center rounded-lg border border-border px-3 font-medium text-text hover:bg-background" to={item.route}>Open module</Link>}
    </details>
  </article>;
}

function Trend({ items, title, onSelect }: { items: DashboardSeries[]; title: string; onSelect: (start: string, end: string) => void }) {
  const values = new Map(items.map(item => [item._id!, item.count]));
  const start = items[0]?._id;
  const end = items.at(-1)?._id;
  const precision = start?.length ?? 10;
  const series: { label: string; value: number; start: string; end: string }[] = [];
  if (start && end) {
    const date = new Date(start + (precision === 4 ? "-01-01" : precision === 7 ? "-01" : "") + "T00:00:00Z");
    while (date.toISOString().slice(0, precision) <= end) {
      const label = date.toISOString().slice(0, precision);
      const first = date.toISOString().slice(0, 10);
      if (precision === 4) date.setUTCFullYear(date.getUTCFullYear() + 1);
      else if (precision === 7) date.setUTCMonth(date.getUTCMonth() + 1);
      else date.setUTCDate(date.getUTCDate() + 1);
      series.push({ label, value: values.get(label) ?? 0, start: first, end: new Date(date.getTime() - 86400000).toISOString().slice(0, 10) });
      if (label === end) break;
    }
  }
  const max = Math.max(1, ...series.map(item => item.value));
  const points = series.map((item, index) => ({ ...item, x: 28 + index / Math.max(1, series.length - 1) * 540, y: 140 - item.value / max * 110 }));
  return <div className="min-w-0 rounded-xl border border-border bg-card p-4"><h4 className="text-sm font-semibold text-text">{title}</h4><p className="mt-1 text-xs text-textSecondary">{precision === 4 ? "Yearly" : precision === 7 ? "Monthly" : "Daily"} buckets · IST · select a point to filter</p>
    {points.length ? <><svg viewBox="0 0 600 170" className="mt-4 h-auto w-full text-primary" aria-label={title} role="group"><title>{title}: record counts</title>{[30, 85, 140].map(y => <line key={y} x1="28" x2="568" y1={y} y2={y} className="stroke-border" strokeWidth="1" />)}<polyline points={points.map(point => `${point.x},${point.y}`).join(" ")} fill="none" stroke="currentColor" strokeWidth="2.5" />{points.map(point => <g key={point.label} role="button" tabIndex={0} aria-label={`Filter to ${point.label}: ${point.value} records`} className="cursor-pointer focus:outline-primary" onClick={() => onSelect(point.start, point.end)} onKeyDown={event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onSelect(point.start, point.end); } }}><circle cx={point.x} cy={point.y} r="7" fill="transparent" /><circle cx={point.x} cy={point.y} r="3" fill="currentColor" /><title>{point.label}: {point.value}</title></g>)}<text x="28" y="162" className="fill-textSecondary text-[10px]">{start}</text><text x="568" y="162" textAnchor="end" className="fill-textSecondary text-[10px]">{end}</text></svg><details className="mt-2 text-xs text-textSecondary"><summary className="cursor-pointer">View time-series values</summary><ul className="mt-2 max-h-48 overflow-auto">{series.map(item => <li key={item.label} className="flex justify-between gap-4 py-1"><span>{item.label}</span><span>{item.value.toLocaleString("en-IN")}</span></li>)}</ul></details></> : <p className="py-8 text-center text-sm text-textSecondary">No activity in this period.</p>}
  </div>;
}

export function AnalyticsDashboard() {
  const { role, userId } = useAuth();
  const { filters: storedFilters, setFilters, setSources } = useDashboardFilters();
  const filters = role === "owner" ? storedFilters : { ...storedFilters, employeeId: undefined };
  const [employeeSearch, setEmployeeSearch] = useState("");
  const [employeePage, setEmployeePage] = useState(1);
  const [selectedName, setSelectedName] = useState("");
  const [selectedMetric, setSelectedMetric] = useState<DashboardMetric | null>(null);
  const [selectedPartner, setSelectedPartner] = useState<string>();
  const [selectedStage, setSelectedStage] = useState<string>();
  const [recordPaging, updateRecordPaging] = useState({ key: "", page: 1 });
  const [performancePaging, setPerformancePaging] = useState({ key: "", page: 1 });
  const [performanceSort, setPerformanceSort] = useState("name");
  const [performanceDescending, setPerformanceDescending] = useState(false);
  const filterKey = JSON.stringify(filters);
  const recordPage = recordPaging.key === filterKey ? recordPaging.page : 1;
  const setRecordPage = (value: number | ((previous: number) => number)) => updateRecordPaging({ key: filterKey, page: typeof value === "function" ? value(recordPage) : value });
  const performancePage = performancePaging.key === filterKey ? performancePaging.page : 1;
  const performanceNext = (page: number) => setPerformancePaging({ key: filterKey, page });
  const validDates = filters.range !== "custom" || Boolean(filters.startDate && filters.endDate && filters.startDate <= filters.endDate);
  const report = useQuery({ queryKey: ["dashboard-analytics", userId, role, filters], queryFn: () => getAnalytics(filters), enabled: validDates, staleTime: 30_000 });
  const employees = useQuery({ queryKey: ["dashboard-employee-options", userId, role, employeeSearch, employeePage], queryFn: () => getDashboardEmployees(employeeSearch, employeePage), enabled: role === "owner", staleTime: 60_000 });
  const records = useQuery({ queryKey: ["dashboard-records", userId, role, filters, selectedMetric?.key, recordPage, selectedPartner, selectedStage], queryFn: () => getDashboardRecords(filters, selectedMetric!.key, recordPage, selectedPartner, selectedStage), enabled: Boolean(selectedMetric) && validDates, staleTime: 30_000 });
  const performance = useQuery({ queryKey: ["dashboard-performance", userId, role, filters, performancePage, performanceSort, performanceDescending], queryFn: () => getDashboardPerformance(filters, performancePage, performanceSort, performanceDescending), enabled: validDates, staleTime: 30_000 });
  useEffect(() => {
    setSources(report.data?.source_options ?? []);
  }, [report.data, setSources]);
  const change = (patch: Partial<typeof filters>) => setFilters({ ...filters, ...patch });
  const activities = [...(performance.data?.activities ?? []), ...(report.data?.sections.commission?.activities ?? [])].sort((a, b) => Date.parse(b.at) - Date.parse(a.at) || a.id.localeCompare(b.id)).slice(0, 20);
  const alertKeys = new Set(["daily_overdue", "daily_due_today", "daily_transfer_pending", "employee_pending", "partners_kyc_pending", "commission_exceptions", "invoices_overdue"]);
  const alerts = Object.values(report.data?.sections ?? {}).flatMap(section => section.cards).filter(item => alertKeys.has(item.key) && item.value != null && Number(item.value) > 0);
  return <div className="min-w-0 space-y-6 p-4 sm:p-6 lg:p-8">
    <div className="flex flex-wrap items-end justify-between gap-3"><div><p className="text-xs font-semibold uppercase tracking-widest text-primary-dark">Business intelligence</p><h1 className="mt-1 text-2xl font-bold text-text sm:text-3xl">Business overview</h1><p className="mt-2 text-sm text-textSecondary">One period. Your authorized business data.</p></div><Button variant="secondary" disabled={!validDates || report.isFetching || performance.isFetching} onClick={() => { void report.refetch(); void performance.refetch(); }}>Refresh dashboard</Button></div>
    <section aria-label="Dashboard filters" className="rounded-xl border border-border bg-card p-4 shadow-sm"><div className="grid min-w-0 grid-cols-2 gap-3 xl:grid-cols-4">
      <label className="min-w-0 text-xs font-medium text-textSecondary">Date range<select aria-label="Date range" className={inputClass} value={filters.range} onChange={e => change({ range: e.target.value as DashboardRange })}>{RANGES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      {role === "owner" ? <>
        <label className="min-w-0 text-xs font-medium text-textSecondary">Employee<select aria-label="Employee" className={inputClass} value={filters.employeeId ?? ""} onChange={e => { change({ employeeId: e.target.value || undefined }); setSelectedName(e.target.selectedOptions[0].text); }}><option value="">All Employees</option>{filters.employeeId && !employees.data?.items.some(item => item.id === filters.employeeId) && <option value={filters.employeeId}>{selectedName || "Selected employee"}</option>}{employees.data?.items.map(item => <option key={item.id} value={item.id}>{item.name}{item.status && item.status !== "active" ? ` (${item.status})` : ""}</option>)}</select></label>
        <details className="col-span-2 self-end rounded-lg border border-border p-2.5 text-xs text-textSecondary"><summary className="cursor-pointer font-medium text-text">Find employee{employees.data ? ` · ${employees.data.total} profiles` : ""}</summary><label className="mt-3 block">Search employee names<input className={inputClass} value={employeeSearch} placeholder="Type a name" onChange={e => { setEmployeeSearch(e.target.value); setEmployeePage(1); }} /></label><p className="mt-2">Includes existing historical employee profiles.</p>{employees.data && employees.data.total > 50 && <div className="mt-2 flex gap-2"><button type="button" disabled={employeePage === 1} onClick={() => setEmployeePage(p => p - 1)} className="rounded border border-border px-2 py-1 disabled:opacity-40">Previous employees</button><button type="button" disabled={employeePage * 50 >= employees.data.total} onClick={() => setEmployeePage(p => p + 1)} className="rounded border border-border px-2 py-1 disabled:opacity-40">More employees</button></div>}</details>
      </> : <p className="self-end rounded-lg bg-primary/5 p-3 text-sm text-text">Your own permitted assignments</p>}
      {filters.range === "custom" && <><label className="text-xs font-medium text-textSecondary">From date<input type="date" className={inputClass} value={filters.startDate ?? ""} onChange={e => change({ startDate: e.target.value })} /></label><label className="text-xs font-medium text-textSecondary">To date<input type="date" className={inputClass} min={filters.startDate} value={filters.endDate ?? ""} onChange={e => change({ endDate: e.target.value })} /></label></>}
    </div><p className="mt-3 text-xs text-textSecondary">Dates use Asia/Kolkata. Each metric states its business date and unit. Product/source filters remain available in the header.</p>
      {!validDates && <p role="alert" className="mt-2 text-sm text-danger">Choose both dates with the end date on or after the start date.</p>}
      {employees.error && <ErrorBanner message="Employee options could not be loaded. Refresh or try again." />}
    </section>
    {report.error && <ErrorBanner message={getErrorMessage(report.error)} />}
    {report.isFetching && <p role="status" className="text-sm text-textSecondary">{report.data ? "Refreshing dashboard…" : "Loading business overview…"}</p>}
    {validDates && report.data && <>
      <p className="text-xs text-textSecondary">Updated {new Date(report.data.generated_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST</p>
      <section aria-label="Attention required" className="rounded-xl border border-primary/20 bg-card p-4"><div className="flex items-center gap-2"><Icon name="alert-triangle" className="h-5 w-5 text-primary-dark" /><h2 className="text-lg font-bold text-text">Attention required</h2></div><p className="mt-1 text-xs text-textSecondary">Current authorized actions within the selected business-date cohorts.</p>{alerts.length ? <div className="mt-3 grid gap-2 sm:grid-cols-2 xl:grid-cols-3">{alerts.map(item => <button key={item.key} type="button" aria-label={`Review ${item.label}`} className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-3 text-left text-sm hover:bg-primary/5" onClick={() => { setSelectedStage(undefined); setSelectedPartner(undefined); setSelectedMetric(item); setRecordPage(1); }}><span className="text-text">{item.label}</span><span className="font-bold text-primary-dark">{metricValue(item)} →</span></button>)}</div> : <p className="mt-3 text-sm text-textSecondary">No matching alerts in the available reports.</p>}</section>
      {Object.entries(report.data.sections).map(([key, section]) => <section key={key} aria-labelledby={`dashboard-${key}`} className="space-y-3"><div><h2 id={`dashboard-${key}`} className="text-lg font-bold text-text">{TITLES[key]?.[0] ?? pretty(key)}</h2><p className="mt-1 text-xs text-textSecondary">{TITLES[key]?.[1]}</p></div>
        {section.available === false && <p role="alert" className="rounded-lg border border-warning/30 bg-warning/5 p-3 text-sm text-text">This report is unavailable. No approximate values are shown.{key === "commission" && role === "owner" && <Link className="ml-2 font-semibold text-primary-dark underline" to="/referral-partners/reports">Open Owner financial reports</Link>}</p>}
        <div className="grid min-w-0 gap-3 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4">{section.cards.map(item => <Metric key={item.key} item={item} onSelect={() => { setSelectedStage(undefined); setSelectedPartner(undefined); setSelectedMetric(item); setRecordPage(1); }} />)}</div>
        {(section.statuses || section.stages || section.trend) && <div className="grid min-w-0 gap-3 xl:grid-cols-2">
          {(section.statuses || section.stages) && <div className="min-w-0 overflow-hidden rounded-xl border border-border bg-card p-4"><h3 className="mb-4 text-sm font-semibold text-text">{key === "leads" ? "Persisted lead stages · leads only" : key === "daily" ? "Follow-up status mix" : "Status distribution"}</h3>{key === "leads" ? <div className="space-y-4">{section.stages?.map(item => <button type="button" key={item._id} disabled={!item._id || !["fresh", "assigned", "document_collection", "rejected", "loan_management"].includes(item._id)} className="block w-full text-left disabled:cursor-default" onClick={() => { const source = section.cards.find(card => card.key === "leads_total"); if (source && item._id) { setSelectedMetric({ ...source, label: `${pretty(item._id)} lead stage` }); setSelectedPartner(undefined); setSelectedStage(item._id); setRecordPage(1); } }}><span className="flex justify-between gap-2 text-xs"><span className="font-medium capitalize">{pretty(item._id)}</span><span>{item.count.toLocaleString("en-IN")} · {(item.count / Math.max(1, ...section.stages!.map(stage => stage.count), section.stages!.reduce((sum, stage) => sum + stage.count, 0)) * 100).toFixed(1)}%</span></span><span className="mt-2 block h-2 rounded-full bg-primary/10"><span className="block h-2 rounded-full bg-primary" style={{ width: `${item.count / Math.max(1, ...section.stages!.map(stage => stage.count)) * 100}%` }} /></span></button>)}<p className="text-2xs text-textSecondary">Shares use one lead cohort. Customer-grouped Document Collection and applications are separate units.</p></div> : <DonutChart data={(section.statuses ?? section.stages ?? []).map(item => ({ label: pretty(item._id), value: item.count }))} />}</div>}
          {section.trend && <Trend title={key === "loans" ? "Disbursed case activity" : "Record activity"} items={section.trend} onSelect={(startDate, endDate) => change({ range: "custom", startDate, endDate })} />}
        </div>}
        {section.sources && <div className="rounded-xl border border-border bg-card p-4"><h3 className="mb-4 text-sm font-semibold text-text">Largest lead sources</h3><DonutChart data={section.sources.map(item => ({ label: pretty(item._id), value: item.count }))} /></div>}
        {section.kyc && section.kyc.length > 0 && <div className="rounded-xl border border-border bg-card p-4"><h3 className="mb-4 text-sm font-semibold text-text">Current KYC status · registration cohort</h3><DonutChart data={section.kyc.map(item => ({ label: pretty(item._id), value: item.count }))} /></div>}
        {section.top_partners && <div className="rounded-xl border border-border bg-card p-4"><h3 className="text-sm font-semibold text-text">Top partners · current earned balance of matching ledger cohort</h3><p className="mt-1 text-xs text-textSecondary">Largest 10. Select a Partner to inspect their matching financial ledgers.</p><div className="mt-4 space-y-3">{section.top_partners.map(partner => <button type="button" key={partner.partner_id} onClick={() => { setSelectedStage(undefined); setSelectedPartner(partner.partner_id); setRecordPage(1); setSelectedMetric({ key: "commission_outstanding", label: `${partner.name || partner.reference || "Partner"} ledger cohort`, value: partner.amount, unit: "INR", definition: "Matching financial ledgers", route: null }); }} className="block w-full rounded-lg p-2 text-left hover:bg-background"><span className="flex flex-wrap justify-between gap-2 text-xs"><span className="font-medium text-text">{partner.name || partner.reference || "Partner"}</span><span className="font-semibold text-text">{metricValue({ key: "", label: "", value: partner.amount, unit: "INR", definition: "", route: null })}</span></span><span className="mt-2 block h-2 rounded-full bg-primary/10"><span className="block h-2 rounded-full bg-primary" style={{ width: `${Math.max(0, Number(partner.amount)) / Math.max(1, ...section.top_partners!.map(item => Number(item.amount))) * 100}%` }} /></span></button>)}{section.top_partners.length === 0 && <p className="py-4 text-sm text-textSecondary">No matching financial ledgers.</p>}</div></div>}
        {section.priorities && section.priorities.length > 0 && <div className="rounded-xl border border-border bg-card p-4"><h3 className="text-sm font-semibold text-text">Overdue priorities</h3><ul className="mt-2 divide-y divide-border">{section.priorities.map(item => <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm"><div><p className="font-medium text-text">{item.name}</p><p className="text-xs text-textSecondary">Due {new Date(item.due_date).toLocaleDateString("en-IN", { timeZone: "Asia/Kolkata" })} · {item.status}</p></div><Link className="rounded-lg border border-border px-3 py-2 font-medium text-text" to={`/daily-operations/follow-ups?record=${item.id}`}>Open follow-up</Link></li>)}</ul></div>}
        {section.notes?.map(note => <p key={note} className="text-xs leading-relaxed text-textSecondary">{note}</p>)}
      </section>)}
      {Object.keys(report.data.sections).length === 0 && <p className="rounded-xl border border-border bg-card p-8 text-sm text-textSecondary">No dashboard sections are available under your current permissions.</p>}
      <p className="rounded-xl border border-border bg-card p-4 text-xs leading-relaxed text-textSecondary">{report.data.navigation_note}</p>
    </>}
    {validDates && <section aria-label="Employee performance" className="min-w-0 rounded-xl border border-border bg-card p-4">
      <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="text-lg font-bold text-text">Employee performance</h2><div className="flex flex-wrap items-center gap-2"><label className="text-xs text-textSecondary">Sort employees<select className={inputClass} value={performanceSort} onChange={e => { setPerformanceSort(e.target.value); performanceNext(1); }}><option value="name">Employee name</option>{performance.data?.columns.filter(column => ["leads", "followups", "disbursed_cases", "disbursed_amount"].includes(column.key)).map(column => <option key={column.key} value={column.key}>{column.label}</option>)}</select></label><Button variant="secondary" size="sm" onClick={() => { setPerformanceDescending(value => !value); performanceNext(1); }}>{performanceDescending ? "Descending" : "Ascending"}</Button></div></div>
      {performance.error && <ErrorBanner message={getErrorMessage(performance.error)} />}
      {performance.isFetching && <p role="status" className="py-3 text-xs text-textSecondary">Loading employee performance…</p>}
      {performance.data && <><div className="mt-4 max-w-full overflow-x-auto"><table className="w-full border-collapse text-left text-xs"><caption className="sr-only">Employee metrics for the selected dashboard filters</caption><thead><tr className="border-b border-border bg-background"><th className="whitespace-nowrap px-3 py-3">Employee</th>{performance.data.columns.map(column => <th key={column.key} className="max-w-40 px-3 py-3 text-right font-medium text-textSecondary">{column.label}</th>)}</tr></thead><tbody>{performance.data.items.map(row => <tr key={row.employee_id} className="border-b border-border last:border-0"><th className="whitespace-nowrap px-3 py-3 font-semibold">{role === "owner" ? <button type="button" className="text-primary-dark hover:underline" onClick={() => { change({ employeeId: row.employee_id }); setSelectedName(row.name); }}>{row.name}</button> : row.name}</th>{performance.data!.columns.map(column => <td key={column.key} className="whitespace-nowrap px-3 py-3 text-right tabular-nums">{row[column.key] == null ? "Unavailable" : column.key === "disbursed_amount" ? formatINR(Number(row[column.key])) : Number(row[column.key]).toLocaleString("en-IN")}</td>)}</tr>)}</tbody></table></div><p className="mt-3 text-xs leading-relaxed text-textSecondary">{performance.data.note}</p><div className="mt-3 flex flex-wrap items-center justify-between gap-2"><p className="text-xs text-textSecondary">{performance.data.total} employees · page {performancePage}</p><div className="flex gap-2"><Button variant="secondary" size="sm" disabled={performancePage === 1 || performance.isFetching} onClick={() => performanceNext(performancePage - 1)}>Previous employees page</Button><Button variant="secondary" size="sm" disabled={performancePage * 20 >= performance.data.total || performance.isFetching} onClick={() => performanceNext(performancePage + 1)}>Next employees page</Button></div></div></>}
    </section>}
    {validDates && performance.data?.columns.some(column => column.key === "disbursed_cases") && <section aria-label="Employee disbursement charts" className="grid min-w-0 gap-3 xl:grid-cols-2">
      <div className="min-w-0 rounded-xl border border-border bg-card p-4"><h2 className="text-base font-bold text-text">Employee disbursements · current table page</h2><p className="mt-1 text-xs text-textSecondary">Actual Loan Case counts and amounts. Uses the employee table's filters, sort and pagination.</p><div className="mt-4 space-y-4">{performance.data.items.filter(row => Number(row.disbursed_cases) > 0).map(row => <div key={row.employee_id}><div className="flex flex-wrap justify-between gap-2 text-xs"><span className="font-medium">{row.name}</span><span>{Number(row.disbursed_cases).toLocaleString("en-IN")} cases · {row.disbursed_amount == null ? "Amount unavailable" : formatINR(Number(row.disbursed_amount))}</span></div><div className="mt-2 h-2 rounded-full bg-primary/10"><div className="h-2 rounded-full bg-primary" style={{ width: `${Number(row.disbursed_cases) / Math.max(1, ...performance.data!.items.map(item => Number(item.disbursed_cases))) * 100}%` }} /></div></div>)}{!performance.data.items.some(row => Number(row.disbursed_cases) > 0) && <p className="py-6 text-sm text-textSecondary">No disbursed employee cases on this table page.</p>}</div></div>
      <div className="min-w-0 overflow-hidden rounded-xl border border-border bg-card p-4"><h2 className="mb-4 text-base font-bold text-text">Disbursed amount distribution · current table page</h2>{performance.data.items.some(row => row.disbursed_amount == null) ? <p className="text-sm text-textSecondary">Distribution unavailable: a matching employee has cases with incomplete amounts.</p> : <DonutChart formatValue={formatINRCompact} data={performance.data.items.filter(row => Number(row.disbursed_amount) > 0).map(row => ({ label: row.name, value: Number(row.disbursed_amount) }))} />}</div>
    </section>}
    {validDates && (report.data || performance.data) && <section aria-label="Recent activity" className="rounded-xl border border-border bg-card p-4"><h2 className="text-lg font-bold text-text">Recent activity</h2><p className="mt-1 text-xs text-textSecondary">Latest 20 authorized events by event date. Employee accounts see their own actions. Notes, documents and raw audit metadata are excluded.</p><ol className="mt-4 divide-y divide-border">{activities.map(event => <li key={event.id} className="flex flex-wrap items-start justify-between gap-3 py-3"><div className="min-w-0"><p className="text-sm font-medium text-text">{pretty(event.event)}</p><p className="mt-1 break-words text-xs text-textSecondary">{event.module} · {event.actor} · {event.reference || "Record reference unavailable"}</p><time className="mt-1 block text-2xs text-textSecondary" dateTime={event.at}>{new Date(event.at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST</time></div>{event.route && <Link className="rounded-lg border border-border px-3 py-2 text-xs font-medium text-text" to={event.route}>Open activity record</Link>}</li>)}</ol>{activities.length === 0 && <p className="py-6 text-sm text-textSecondary">No matching activity.</p>}</section>}
    <Modal open={Boolean(selectedMetric)} onClose={() => setSelectedMetric(null)} title={selectedMetric ? `${selectedMetric.label}: matching records` : "Matching records"} description="Uses the current dashboard date, employee and other filters. Record links open existing CRM detail views." size="lg">
      {records.isFetching && <p role="status" className="py-4 text-sm text-textSecondary">Loading matching records…</p>}
      {records.error && <ErrorBanner message={getErrorMessage(records.error)} />}
      {records.data && <><p className="mb-3 text-xs text-textSecondary">{records.data.total} matching records · page {records.data.page}</p><ul className="divide-y divide-border">{records.data.items.map(item => <li key={item.id} className="flex flex-wrap items-center justify-between gap-3 py-3"><div className="min-w-0"><p className="break-all text-sm font-semibold text-text">{item.name || item.reference}</p><p className="break-all text-xs text-textSecondary">{item.reference} · {pretty(item.status ?? null)}</p></div>{item.route && <Link className="rounded-lg border border-border px-3 py-2 text-sm font-medium text-text" to={item.route} onClick={() => setSelectedMetric(null)}>Open record</Link>}</li>)}</ul>{records.data.items.length === 0 && <p className="py-6 text-sm text-textSecondary">No matching records.</p>}<div className="mt-4 flex justify-end gap-2"><Button size="sm" variant="secondary" disabled={recordPage === 1 || records.isFetching} onClick={() => setRecordPage(p => p - 1)}>Previous</Button><Button size="sm" variant="secondary" disabled={recordPage * 20 >= records.data.total || records.isFetching} onClick={() => setRecordPage(p => p + 1)}>Next</Button></div></>}
    </Modal>
  </div>;
}
