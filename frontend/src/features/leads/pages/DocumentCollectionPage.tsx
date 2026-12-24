import { WhatsAppAction } from "@/components/buttons/WhatsAppAction";
import { StaffAddCustomer } from "@/features/customer/pages/StaffAddCustomer";
import { TransferTools, TransferRowAction } from "@/features/employee_transfers/TransferTools";
import { StaffApplicationDetailsPage } from "@/features/customer/pages/StaffApplicationDetailsPage";
import { useLocation } from "react-router-dom";
import { UpdateStageModal } from "@/features/leads/components/UpdateStageModal";
import { getLead, type LeadListItem } from "@/features/leads/api";
import { BulkUploadModal } from "@/features/bulk_import/BulkUploadModal";
import { GenerateLinkModal } from "@/features/leads/components/GenerateLinkModal";
import { MoveApplicationToLoanManagementModal } from "@/features/leads/components/MoveApplicationToLoanManagementModal";
import { DateInput } from "@/components/forms/DateInput";
import { Fragment, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Button } from "@/components/buttons/Button";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { Modal } from "@/components/overlays/Modal";
import { Pagination } from "@/components/tables/Pagination";
import { usePermissions } from "@/features/access_control/usePermissions";
import { deleteRecord } from "@/features/bin/api";
import { BulkAssignmentModal, type AssignmentResult } from "@/features/leads/components/BulkAssignmentModal";
import { apiRequest } from "@/shared/api/client";
import { formatISTDate } from "@/shared/dateFormat";
import { Icon } from "@/theme/icons";
import "./leads-reference.css";

type Filters = Record<string, string>;
interface Group { submission_source?: string; id: string; name: string; customer_code?: string; mobile?: string; application_count: number; latest_submission?: string; primary?: Application | null }
interface Application { id: string; record_kind?: string; lead_id?: string; lead_code?: string; application_code: string; customer_code?: string; product_name: string; product_category?: string; status: string; assigned_to_name?: string; submitted_at?: string; created_at?: string; source_name?: string; submission_source?: string; customer_status?: string; customer_name?: string; mobile?: string }
interface Page<T> { items: T[]; total: number; page: number; page_size: number }
const base = "/leads/document-collection";
const dimensionLabels: Record<string, string> = { assigned_to: "Assigned To", assigned_by: "Assigned By", product_id: "Product", source_id: "Source", branch_id: "Branch", follow_up_status: "Follow-up status", bank_id: "Bank / NBFC" };
const dateLabels: Record<string, string> = { created_from: "Created from", follow_up_from: "Next follow-up from", follow_up_until: "Next follow-up until" };
const filterKeys = new Set(["search", ...Object.keys(dimensionLabels), ...Object.keys(dateLabels), "follow_up_employee", "application_status", "document_status", "customer_status", "product_category", "overdue", "customer_id"]);
const compactHeadings: Record<string,string> = {"Application / Lead Code":"App / Lead code","Customer Name":"Customer","Application Status":"App status","Customer Account Status":"Account status"};
const columns = ["", "Application / Lead Code", "Customer Name", "Mobile", "Source", "Product", "Assigned To", "Application Status", "Customer Account Status", "Created On", "Actions"];
function Status({ value, account=false }: { value?: string; account?: boolean }) { return <span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ${account && value === "draft" ? "bg-purple-50 text-purple-700" : value === "submitted" ? "bg-blue-50 text-blue-700" : value === "active" ? "bg-green-50 text-green-700" : "bg-orange-50 text-orange-800"}`}>{value === "draft" ? (account ? "Draft" : "Pending") : value ? value.charAt(0).toUpperCase()+value.slice(1) : "Not recorded"}</span>; }
function sourceName(app?: Application & { referred_by?: string; partner_reference?: string; submission_mode?: string }) {
  if (app?.referred_by) return ["Referral Partner", app.referred_by, app.partner_reference, app.submission_mode?.replaceAll("_", " ")].filter(Boolean).join(" · ");
  return (app?.submission_source === "qr_customer" ? "QR Customer" : null) || app?.source_name || (app?.submission_source && app.submission_source !== "unknown" ? app.submission_source.replaceAll("_", " ") : "Not recorded");
}
const cell = "px-3 py-2.5 align-middle break-words";
function recordViewUrl(app: Application, search: string, canViewApplication: boolean): string | null {
  if (app.record_kind === "lead") return `/leads/${app.id}`;
  if (canViewApplication) return `/leads/document-collection?${new URLSearchParams({...Object.fromEntries(new URLSearchParams(search)), application: app.id})}`;
  // Lead-only viewers keep their existing scoped Lead view; application/KYC data
  // continues to require the separate Customer View grant enforced by its APIs.
  return app.lead_id ? `/leads/${app.lead_id}` : null;
}

function RecordCells({ app, group, canViewApplication }: { app?: Application | null; group: Group; canViewApplication: boolean }) { const location=useLocation();const viewUrl=app ? recordViewUrl(app,location.search,canViewApplication) : null;return <>
  <td className={`${cell} whitespace-nowrap`}>{app?.id ? viewUrl ? <Link className="font-medium text-primary hover:underline" to={viewUrl}>{app.application_code}</Link> : <span className="font-medium text-primary">{app.application_code}</span> : group.customer_code ? <Link className="font-medium text-primary hover:underline" to={`/leads/document-collection?customer_id=${encodeURIComponent(group.id)}&expand=${encodeURIComponent(group.id)}`}>{group.customer_code}</Link> : "Not recorded"}{app?.id && group.customer_code && <Link className="mt-1 block text-xs text-textSecondary hover:underline" to={`/leads/document-collection?customer_id=${encodeURIComponent(group.id)}&expand=${encodeURIComponent(group.id)}`}>{group.customer_code}</Link>}</td>
  <td className={`${cell} font-semibold`}>{app?.customer_name || group.name}</td><td className={`${cell} whitespace-nowrap`}>{app?.mobile || group.mobile || "Not recorded"}</td>
  <td className={cell}><span className="inline-flex max-w-full whitespace-normal rounded-full bg-blue-50 px-2 py-0.5 text-xs capitalize text-blue-700">{app ? sourceName(app) : group.application_count === 0 && group.submission_source === "qr_customer" ? "QR Customer" : "Per application"}</span></td>
  <td className={`${cell}`}>{app?.product_name || (group.application_count ? "See applications" : "Not recorded")}</td><td className={cell}>{app ? app.assigned_to_name || "Unassigned" : group.application_count ? "Per application" : "Unassigned"}</td><td className={cell}>{app || !group.application_count ? <Status value={app?.status} /> : <span className="text-xs text-textSecondary">Per application</span>}</td><td className={cell}><Status account value={app?.customer_status || group.primary?.customer_status} /></td>
  <td className={`${cell} whitespace-nowrap`}>{app?.created_at ? formatISTDate(app.created_at) : group.application_count ? "See applications" : "Not recorded"}</td>
</>; }


function ApplicationActions({ app, group, owner, onDelete, onChanged }: {app: Application; group: Group; owner: boolean; onDelete: (id: string) => void; onChanged: (notice?: string) => void}) {
  const { can } = usePermissions();
  const location=useLocation();
  const viewUrl=recordViewUrl(app,location.search,can("customer:customers","view"));
  const [link,setLink] = useState<Application | null>(null);
  const [move,setMove] = useState<Application | null>(null);
  const [updating,setUpdating] = useState<LeadListItem | null>(null);
  const [error,setError] = useState<string | null>(null);
  return <><ErrorBanner message={error} /><div className="lead-row-actions flex flex-nowrap items-center gap-1"><TransferRowAction entity={app.record_kind === "lead" ? "lead" : "application"} recordId={app.id} code={app.application_code} />{can("leads:leads", "view") && viewUrl && <Link className="leads-icon-action leads-view-action" title="View" aria-label="View" to={viewUrl}><Icon name="eye" /></Link>}
      {app.lead_id && can("leads:leads", "edit") && <><Button title="Update" aria-label="Update" className="leads-icon-action" size="sm" variant="secondary" onClick={async () => { try { setUpdating(await getLead(app.lead_id!)); } catch(err) { setError(err instanceof Error ? err.message : "Unable to load Lead update."); } }}><Icon name="edit" /></Button><details className="relative"><summary title="More actions" className="leads-icon-action cursor-pointer"><span aria-hidden="true">•••</span><span className="sr-only">More</span></summary><div className="absolute right-0 z-20 mt-1 flex min-w-36 flex-col gap-2 rounded-lg border border-border bg-card p-2 shadow-card"><Link className="text-xs text-primary underline" to={`/leads/${app.lead_id}`} state={{ startEditing: true }}>Edit Lead</Link><Button size="sm" variant="secondary" onClick={()=>setLink(app)}>Generate Link</Button></div></details></>}
      {!app.lead_id && app.product_category === "loan" && can("leads:leads", "edit") && <Button title="Update" aria-label="Update" className="leads-icon-action" size="sm" variant="secondary" onClick={() => setMove(app)}><Icon name="edit" /></Button>}
      <WhatsAppAction mobile={app.mobile || group.mobile} />
      {owner && app.record_kind !== "lead" && <Button title="Delete application" className="leads-icon-action leads-delete-action" size="sm" variant="danger" aria-label="Delete application" onClick={() => onDelete(app.id)}><Icon name="trash" /></Button>}
      </div>
    {link?.lead_id && <GenerateLinkModal leadId={link.lead_id} leadCode={link.lead_code || link.application_code} onClose={() => setLink(null)} />}
    {updating && <UpdateStageModal lead={updating} onClose={() => setUpdating(null)} onChanged={notice => { setUpdating(null); onChanged(notice); }} />}
    {move && <MoveApplicationToLoanManagementModal lead={{ application_id: move.id, lead_code: move.application_code }} onClose={() => setMove(null)} onChanged={notice => { setMove(null); onChanged(notice); }} />}
  </>;
}
const widths = [30, 120, 112, 104, 86, 96, 94, 82, 84, 88, 220];
function ColumnWidths() { return <colgroup>{widths.map((width,i) => <col key={i} style={{width}} />)}</colgroup>; }

const control = "w-full rounded-lg border border-border bg-card px-3 py-2 text-sm";

function Applications({ group, query, selected, toggle, onDelete, owner, onChanged, canViewApplication }: { group: Group; query: string; selected: Set<string>; toggle: (id: string) => void; onDelete: (id: string) => void; owner: boolean; onChanged: (notice?: string) => void; canViewApplication: boolean }) {
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Page<Application> | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    const request = new AbortController();
    setData(null); setError(null);
    apiRequest<Page<Application>>(`${base}/grouped?${query}&group_key=${encodeURIComponent(group.id)}&page=${page}&page_size=25`, { signal: request.signal })
      .then(result => { if (active) setData(result); }).catch(err => { if (active) setError(err.message); });
    return () => { active = false; request.abort(); };
  }, [group.id, page, query]);
  return <div role="region" aria-label={`Applications for ${group.name}`} className="space-y-3 border-t border-border bg-background py-3">
    <ErrorBanner message={error} />
    {!data && !error && <p role="status">Loading applications...</p>}
    <div className="leads-table-scroll overflow-x-auto"><table className="w-full table-fixed min-w-[1116px] text-left text-sm"><ColumnWidths /><tbody>
    {data?.items.map((app, i) => <tr key={app.id} className={`border-t border-border ${selected.has(app.id) ? "leads-selected-row" : page === 1 && i === 0 ? "bg-primary/5" : "bg-card"}`}>
      <td className={cell}>{owner && app.record_kind !== "lead" && <input aria-label={`Select ${app.application_code}`} type="checkbox" checked={selected.has(app.id)} onChange={() => toggle(app.id)} />}</td>
      <RecordCells app={app} group={group} canViewApplication={canViewApplication} />
      <td className={cell}><ApplicationActions app={app} group={group} owner={owner} onDelete={onDelete} onChanged={onChanged} /></td>
    </tr>)}
    </tbody></table></div>
    {data && <Pagination page={page} totalPages={Math.max(1, Math.ceil(data.total / 25))} totalItems={data.total} pageSize={25} onPageChange={setPage} itemLabel="applications" />}
  </div>;
}

export function DocumentCollectionPage() {
  const [addingCustomer,setAddingCustomer]=useState(false);
  const { isOwner, can } = usePermissions();
  const [followupNotice,setFollowupNotice]=useState("");
  const [bulk,setBulk] = useState(false);
  const [params, setParams] = useSearchParams();
  const page = Math.max(1, Number(params.get("page")) || 1);
  const pageSize = [10,25,50,100,200].includes(Number(params.get("page_size"))) ? Number(params.get("page_size")) : 200;
  const applied = Object.fromEntries([...params].filter(([key]) => filterKeys.has(key)));
  const [draft, setDraft] = useState<Filters>(applied);
  const [options, setOptions] = useState<Record<string, { value: string; label: string }[]>>({});
  const [optionsLoading,setOptionsLoading] = useState(true);
  const [optionsError,setOptionsError] = useState<string | null>(null);
  const [optionsRevision,setOptionsRevision] = useState(0);
  const [initialRequestSettled,setInitialRequestSettled] = useState(false);
  const [data, setData] = useState<Page<Group> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [visited, setVisited] = useState<Set<string>>(new Set());
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [assign, setAssign] = useState(false);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState<AssignmentResult | null>(null);
  const query = new URLSearchParams(applied).toString();
  const focusedGroup = params.get("expand");
  const selectedApplication = params.get("application");
  const closeApplication = () => {setOpen(new Set());const next=new URLSearchParams(params);next.delete("application");setParams(next);};
  useEffect(()=>{if(!selectedApplication)setOpen(new Set());},[selectedApplication]);
  useEffect(() => {
    const text = draft.search || "";
    const timer = setTimeout(() => {
      const current = Object.fromEntries(new URLSearchParams(query));
      if (text !== (current.search || "")) {
        if (text) current.search = text; else delete current.search;
        setParams({ ...current, page: "1", page_size: String(pageSize) });
      }
    },350);
    return () => clearTimeout(timer);
  },[draft.search,query,pageSize,setParams]);
  useEffect(() => { setDraft(Object.fromEntries(new URLSearchParams(query))); },[query]);
  useEffect(() => {
    // Filter choices need a separate full-cohort read; prioritise the first page.
    if (!initialRequestSettled) return;
    let active = true;
    const request = new AbortController();
    setOptionsLoading(true); setOptionsError(null);
    apiRequest<typeof options>(`${base}/filter-options`, { signal: request.signal }).then(value => { if(active) setOptions(value); })
      .catch(err => { if(active) setOptionsError(err instanceof Error ? err.message : "Unable to load filter choices."); })
      .finally(() => { if(active) setOptionsLoading(false); });
    return () => { active = false; request.abort(); };
  }, [optionsRevision, initialRequestSettled]);
  useEffect(() => {
    let active = true;
    const request = new AbortController();
    setData(null); setError(null); setOpen(new Set(focusedGroup ? [focusedGroup] : [])); setVisited(new Set(focusedGroup ? [focusedGroup] : []));
    apiRequest<Page<Group>>(`${base}/grouped?${query}&page=${page}&page_size=${pageSize}`, { signal: request.signal })
      .then(rows => { if (active) setData(rows); }).catch(err => { if (active) setError(err.message); })
      .finally(() => { if (active) setInitialRequestSettled(true); });
    return () => { active = false; request.abort(); };
  }, [query, page, pageSize, revision, focusedGroup]);
  useEffect(() => { setSelected(new Set()); },[query,page,pageSize]);
  function navigate(changes: Filters) { setParams({ ...applied, page: String(page), page_size: String(pageSize), ...changes }); }
  const update = (key: string, value: string) => setDraft(old => ({ ...old, [key]: value }));
  const toggle = (id: string) => setSelected(old => { const next = new Set(old); if (next.has(id)) next.delete(id); else if (next.size < 100) next.add(id); return next; });
  return <div className="leads-reference-page leads-document-collection"><TransferTools toolbarTargetId="collection-transfer-toolbar" onTransferred={()=>setRevision(value=>value+1)}><section className="leads-page-content space-y-4 p-4 sm:p-6 lg:p-8">
    <div className="leads-toolbar-card">
    <div className="leads-page-heading flex flex-wrap items-center justify-between gap-3"><div className="flex items-center gap-3"><span className="leads-heading-icon"><Icon name="documents" /></span><div><h2 className="text-xl font-semibold">Document Collection</h2><p className="mt-0.5 text-sm text-textSecondary">Manage and collect required documents from customers for loan processing.</p></div></div>{can("leads:leads","create") && <div className="leads-heading-actions flex gap-3"><Button variant="secondary" icon={<Icon name="upload" className="h-4 w-4" />} onClick={() => setBulk(true)}>Bulk Upload</Button>{can("customer:customers","create") && can("customer:customers","view") && <Button onClick={()=>setAddingCustomer(true)}>+ Add Customer</Button>}</div>}</div>
    {bulk && <BulkUploadModal kind="leads" onClose={() => setBulk(false)} onImported={() => { setBulk(false); setRevision(v => v+1); }} />}
    <ErrorBanner message={error || optionsError} />
    {error && <Button variant="secondary" onClick={() => setRevision(value => value + 1)}>Retry loading customers</Button>}
    {optionsError && <Button variant="secondary" onClick={() => setOptionsRevision(value => value + 1)}>Retry filter choices</Button>}
    {followupNotice && <p role="status" className="text-sm text-success">{followupNotice}</p>}
    <form className="leads-collection-filters" onSubmit={e => { e.preventDefault(); setParams({ ...Object.fromEntries(Object.entries(draft).filter(([,v]) => v)), page: "1", page_size: String(pageSize) }); }}>
      <div className="leads-filter-row">
      <label className="leads-search"><span className="sr-only">Search customers and applications</span><Icon name="search" /><input className={control} type="search" placeholder="Name, mobile, email, Customer ID, Application ID or Lead code" value={draft.search || ""} onChange={e => update("search", e.target.value)} /></label>
      {[["product_id","Product","All Products"],["source_id","Source","All Sources"]].map(([key,label,placeholder]) => <select key={key} aria-label={label} disabled={optionsLoading} className={control} value={draft[key] || ""} onChange={e => update(key,e.target.value)}><option value="">{placeholder}</option>{(options[key] || []).map(option => <option key={option.value} value={option.value}>{option.label}</option>)}</select>)}
      <select aria-label="Application status" className={control} value={draft.application_status || ""} onChange={e => update("application_status",e.target.value)}><option value="">App Status: All</option><option value="draft">Pending</option><option value="submitted">Submitted</option></select>
      <select aria-label="Customer account status" className={control} value={draft.customer_status || ""} onChange={e => update("customer_status",e.target.value)}><option value="">Account Status: All</option><option value="active">Active</option><option value="inactive">Inactive</option><option value="draft">Draft</option><option value="not_recorded">Not recorded</option></select>
      <Button type="submit" icon={<Icon name="filter" className="h-4 w-4" />}>Apply Filters</Button><Button aria-label="Clear Filters" variant="secondary" icon={<Icon name="re-eligible" className="h-4 w-4" />} onClick={() => { setDraft({}); setParams({ page: "1", page_size: String(pageSize) }); }}>Clear</Button>
      </div>
      <details><summary className="cursor-pointer font-medium">Advanced filters</summary>{optionsLoading && <p role="status" className="mt-2 text-sm text-textSecondary">Loading filter choices...</p>}<div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {Object.entries(dimensionLabels).filter(([key]) => key !== "product_id" && key !== "source_id").map(([key,label]) => <label key={key} className="text-sm">{label}<select aria-label={label} disabled={optionsLoading} className={control} value={draft[key] || ""} onChange={e => update(key,e.target.value)}><option value="">All</option>{key === "assigned_to" && <option value="__unassigned__">Unassigned</option>}{(options[key] || []).map(option => <option key={String(option.value)} value={String(option.value)}>{String(option.label)}</option>)}</select></label>)}
        <label className="text-sm">Follow-up employee<select aria-label="Follow-up employee" disabled={optionsLoading} className={control} value={draft.follow_up_employee || ""} onChange={e => update("follow_up_employee",e.target.value)}><option value="">All</option>{(options.follow_up_employee || options.assigned_to || []).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}</select></label>
        {Object.entries(dateLabels).map(([key,label]) => <label key={key} className="text-sm">{label}<DateInput className={control} value={draft[key] || ""} onChange={e => update(key,e.target.value)} /></label>)}
        <label className="text-sm">Documents<select aria-label="Documents" className={control} value={draft.document_status || ""} onChange={e => update("document_status",e.target.value)}>{["", "pending", "submitted", "verified", "rejected", "missing"].map(value => <option key={value} value={value}>{value || "All documents"}</option>)}</select></label>
        <label className="text-sm">Product category<select aria-label="Product category" className={control} value={draft.product_category || ""} onChange={e => update("product_category",e.target.value)}><option value="">All</option><option value="loan">Loan</option><option value="insurance">Insurance</option></select></label>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={draft.overdue === "true"} onChange={e => update("overdue", e.target.checked ? "true" : "")} />Overdue follow-ups</label>
      </div></details>
      {Object.values(applied).filter(Boolean).length > 0 && <p className="text-sm text-textSecondary">{Object.values(applied).filter(Boolean).length} active filters</p>}
    </form>
    </div>
    <div className="leads-bulk-toolbar">
    {isOwner && selected.size > 0 && <div className="leads-selection-bar flex flex-wrap items-center gap-3"><span>{selected.size} Applications selected (maximum 100)</span><Button icon={<Icon name="employees" className="h-4 w-4" />} onClick={() => setAssign(true)}>Assign Selected</Button><Button variant="ghost" icon={<Icon name="trash" className="h-4 w-4" />} onClick={() => setSelected(new Set())}>Clear Selection</Button></div>}
    <div id="collection-transfer-toolbar" className="leads-collection-transfer-slot" />
    </div>
    {result && <div role="status"><p>Assigned: {result.assigned} | Skipped: {result.skipped} | Failed: {result.failed}</p><ul className="text-sm">{result.results.filter(row => row.status !== "assigned").map(row => <li key={row.id} className="break-all">{row.id}: {row.reason}</li>)}</ul></div>}
    {!data && !error && <p role="status">Loading customers...</p>}
    <div className="leads-table-card overflow-hidden rounded-card border border-border bg-card"><div className="leads-table-scroll overflow-x-auto"><table aria-label="Document Collection customers" className="w-full table-fixed min-w-[1116px] text-left text-sm"><ColumnWidths />
      <thead className="bg-background text-xs uppercase text-textSecondary"><tr>{columns.map((name,i) => <th key={i} scope="col" aria-label={compactHeadings[name] ? name : undefined} title={name || "Select"} className="px-3 py-2.5 font-semibold tracking-wide">{compactHeadings[name] || name || <span className="sr-only">Select</span>}</th>)}</tr></thead><tbody>
      {data?.items.map(group => <Fragment key={group.id}>
        <tr data-customer-group={group.id} className={`border-t border-border hover:bg-background/50 ${group.primary?.id && selected.has(group.primary.id) ? "leads-selected-row" : ""}`}>
          <td className={cell}>{isOwner && <input aria-label={`Select ${group.name}`} type="checkbox" disabled={group.application_count !== 1 || !group.primary?.id || group.primary.record_kind === "lead"} title={group.application_count !== 1 ? "Expand to select individual applications" : undefined} checked={Boolean(group.primary?.id && selected.has(group.primary.id))} onChange={() => { if(group.primary?.id) toggle(group.primary.id); }} />}</td>
          <RecordCells app={group.application_count > 1 ? undefined : group.primary} group={group} canViewApplication={can("customer:customers","view")} />
          <td className={cell}>{(group.application_count !== 1 || !group.primary) && <WhatsAppAction mobile={group.mobile} />}{group.application_count > 1 ? <><Button className="!min-h-8 !px-2 !py-1 !text-xs" variant="secondary" size="sm" aria-expanded={open.has(group.id)} aria-controls={`applications-${group.id}`} onClick={() => { setVisited(old => new Set([...old, group.id])); setOpen(old => { const next = new Set(old); if(next.has(group.id)) next.delete(group.id); else next.add(group.id); return next; }); }}>{open.has(group.id) ? "Collapse" : "Expand"}</Button><span className="mt-1 block text-xs text-textSecondary">{group.application_count} Applications</span></> : group.primary && <ApplicationActions app={group.primary} group={group} owner={isOwner} onDelete={setDeleting} onChanged={notice => {setRevision(v => v+1);if(notice)setFollowupNotice(notice);}} />}{group.latest_submission && <small className="mt-1 block text-textSecondary">Latest submitted {formatISTDate(group.latest_submission)}</small>}</td>
        </tr>
        {group.application_count > 1 && visited.has(group.id) && <tr hidden={!open.has(group.id)} id={`applications-${group.id}`}><td colSpan={11} className="p-0"><Applications canViewApplication={can("customer:customers","view")} group={group} query={query} selected={selected} toggle={toggle} owner={isOwner} onDelete={setDeleting} onChanged={notice => {setRevision(v => v+1);if(notice)setFollowupNotice(notice);}} /></td></tr>}
      </Fragment>)}
      </tbody></table></div></div>
    {data && data.total === 0 && <p>No matching customers or applications.</p>}
    {data && <Pagination page={page} totalPages={Math.max(1,Math.ceil(data.total / pageSize))} totalItems={data.total} pageSize={pageSize} onPageChange={p => navigate({ page: String(p) })} onPageSizeChange={size => navigate({ page: "1", page_size: String(size) })} pageSizeOptions={[10,25,50,100,200]} itemLabel="customers" />}
    {addingCustomer && <Modal open size="lg" title="Add Customer" onClose={()=>setAddingCustomer(false)}><StaffAddCustomer onCreated={(id,canView=true)=>{setAddingCustomer(false);setRevision(v=>v+1);if(canView){const next=new URLSearchParams(params);next.set("application",id);setParams(next);}else setFollowupNotice("Application created. Ownership follows the saved assignment settings; only its authorized owner can open the application.");}}/></Modal>}
    {selectedApplication && <Modal open size="lg" title="Application details" onClose={closeApplication}><StaffApplicationDetailsPage applicationIdOverride={selectedApplication} onClose={closeApplication} onFollowupSaved={()=>{setFollowupNotice("Application linked to Daily Update.");setRevision(v=>v+1);closeApplication();}} onApplicationSaved={()=>setRevision(v=>v+1)} /></Modal>}
    {assign && <BulkAssignmentModal collection="applications" ids={[...selected]} onClose={() => setAssign(false)} onDone={r => { setResult(r); setAssign(false); setSelected(new Set(r.results.filter(row => row.status !== "assigned").map(row => row.id))); setRevision(v => v + 1); }} />}
    {deleting && <Modal open title="Delete application?" onClose={() => { if (!busy) setDeleting(null); }}><p className="mb-4 text-sm">Move this application to Bin. Its Customer and other applications remain intact. Recovery follows the existing retention policy.</p><div className="flex gap-3"><Button variant="danger" loading={busy} onClick={async () => { setBusy(true); try { await deleteRecord("applications",deleting); setDeleting(null); setRevision(v => v+1); } catch(err) { setError(err instanceof Error ? err.message : "Deletion failed."); } finally { setBusy(false); } }}>Confirm Delete</Button><Button variant="secondary" disabled={busy} onClick={() => setDeleting(null)}>Cancel</Button></div></Modal>}
  </section></TransferTools></div>;
}
