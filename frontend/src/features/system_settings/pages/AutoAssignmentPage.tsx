import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/buttons/Button";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { SimplePageLayout } from "@/components/layout/SimplePageLayout";
import { Modal } from "@/components/overlays/Modal";
import { usePermissions } from "@/features/access_control/usePermissions";
import { apiRequest } from "@/shared/api/client";
import { formatISTDateTime } from "@/shared/dateFormat";
import type { AssignmentResult } from "@/features/leads/components/BulkAssignmentModal";
import { DocumentRedistribution } from "./DocumentRedistribution";

interface Employee { id: string; name: string; active: boolean }
interface Settings { enabled: boolean; employee_ids: string[]; version: number; employees: Employee[] }
interface Draft { enabled: boolean; employee_ids: string[]; version: number }
interface Decision { id: string; eligible: boolean; reasons: string[]; identity?: { user_id: string | null; login_linked: boolean; login_available: boolean; employee_active: boolean; verification_status: string } }
interface Assignment { record_id: string; collection: string; reference?: string; employee_id: string; at: string; sequence: number }
interface Stream { sequence: number; next_employee_id: string | null; stored_next_employee_id: string | null; employees: Decision[]; last_assignment: Assignment | null; legacy_pending: boolean; continuation?: string }
interface Status {
  enabled: boolean; saved_pool: string[]; settings_version: number; checked_at: string;
  engine_version: string; database_scope: string; snapshot_consistent: boolean;
  configuration_errors?: string[];
  health: { state: string; transactions: string }; queues: { new: number; historical: number };
  streams: { fresh_leads: Stream; document_collection: Stream };
}
interface Pending { items: { id: string; collection: string; error: string | null; route: string; queue?: string }[]; total: number }
interface HistoryItem { id: string; event_type: string; created_at: string; employee_name?: string; metadata?: { collection?: string; record_id?: string; lead_id?: string; application_id?: string; reference?: string; stream?: string; sequence?: number; decision?: { skipped: Decision[] } } }
interface History { items: HistoryItem[]; total: number }
const base = "/leads/auto-assignment";
const card = "rounded-card border border-border bg-card p-4 sm:p-5";
const reasons: Record<string, string> = {
  employee_unavailable: "Employee record unavailable", employee_inactive: "Employee is inactive",
  login_unavailable: "Active login required", employee_login_required: "Employee login required",
  login_not_linked: "No linked login account", employee_access_disabled: "Employee login access is disabled",
  employee_identity_conflict: "Employee/login identity mapping requires review", login_identity_invalid: "Login identity is invalid",
  employee_role_unavailable: "Employee role access is unavailable",
  product_module_view_required: "Required product module access is missing for this scope",
  fresh_view_required: "Fresh Leads viewing access is missing for this scope",
  document_collection_view_required: "Document Collection viewing access is missing for this scope",
  customer_view_required: "Customer viewing access is missing for this scope",
  unsupported_product_category: "Unsupported product category",
};
function explain(codes: string[]) { return codes.map(code => reasons[code] ?? code.replaceAll("_", " ")).join("; "); }
function assignmentError(code: string | null) {
  return code ? ({ no_eligible_employee: "No eligible employee; check access in the diagnostic cards.",
    transactions_required: "Assignment requires a transaction-capable database.",
    assignment_disabled: "Automatic assignment is paused.",
    assignment_unavailable: "Assignment service unavailable; review before retrying.",
    invalid_saved_pool: "Last attempt: invalid saved employee pool. Review current settings before retrying.",
    legacy_cursor_review_required: "The legacy rotation has no verified last receipt. Owner review is required.",
    legacy_assignment_review_required: "Historical operation requires explicit review.",
    record_changed: "Record changed; review its current owner before retrying.",
  }[code] ?? "Assignment requires review.") : "Awaiting explicit review";
}
function Badge({ children, warning = false }: { children: React.ReactNode; warning?: boolean }) {
  return <span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-medium ${warning ? "bg-amber-50 text-amber-900" : "bg-background text-textSecondary"}`}>{children}</span>;
}

export function AutoAssignmentPage() {
  const { isOwner } = usePermissions();
  const client = useQueryClient();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [page, setPage] = useState(1);
  const [historyPage, setHistoryPage] = useState(1);
  const [kind, setKind] = useState("all");
  const [category, setCategory] = useState("loan");
  const [scopeDraft, setScopeDraft] = useState({ branch_id: "", department_id: "" });
  const [scope, setScope] = useState(scopeDraft);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [retryPreview, setRetryPreview] = useState<AssignmentResult | null>(null);
  const [retryRecords, setRetryRecords] = useState<{ id: string; collection: string }[]>([]);
  const [retryResult, setRetryResult] = useState<AssignmentResult | null>(null);
  const settings = useQuery({ queryKey: ["auto-assignment"], queryFn: () => apiRequest<Settings>(base), enabled: isOwner });
  const context = new URLSearchParams({ product_category: category });
  if (scope.branch_id) context.set("branch_id", scope.branch_id);
  if (scope.department_id) context.set("department_id", scope.department_id);
  const status = useQuery({ queryKey: ["auto-assignment", "status", category, scope], queryFn: () => apiRequest<Status>(`${base}/status?${context}`), enabled: isOwner, refetchInterval: 15000 });
  const pending = useQuery({ queryKey: ["auto-assignment", "pending", kind, page], queryFn: () => apiRequest<Pending>(`${base}/pending?page=${page}&kind=${kind}`), enabled: isOwner });
  const history = useQuery({ queryKey: ["auto-assignment", "history", historyPage], queryFn: () => apiRequest<History>(`${base}/history?page=${historyPage}`), enabled: isOwner });
  const value = draft ?? settings.data;
  const dirty = !!draft && (draft.enabled !== settings.data?.enabled || JSON.stringify(draft.employee_ids) !== JSON.stringify(settings.data?.employee_ids));
  const live = status.data?.settings_version === settings.data?.version ? status.data : undefined;
  const employeeName = (id?: string | null) => !id ? "Not available" : settings.data?.employees.find(row => row.id === id)?.name ?? `Employee ${id}`;
  const update = (changes: Partial<Draft>) => { if (value) setDraft({ enabled: value.enabled, employee_ids: value.employee_ids, version: value.version, ...changes }); };
  function move(index: number, offset: number) {
    if (!value) return;
    const order = [...value.employee_ids];
    [order[index], order[index + offset]] = [order[index + offset], order[index]];
    update({ employee_ids: order });
  }
  async function action(work: () => Promise<unknown>, message: string) {
    setBusy(true); setError(null); setNotice("");
    try { await work(); setNotice(message); await client.invalidateQueries({ queryKey: ["auto-assignment"] }); }
    catch (err) { setError(err instanceof Error ? err.message : "Unable to update assignment."); }
    finally { setBusy(false); }
  }
  async function preview(records: { id: string; collection: string }[]) {
    await action(async () => {
      const result = await apiRequest<AssignmentResult>(`${base}/bulk-retry`, { method: "POST", body: JSON.stringify({ records }) });
      setRetryRecords(records); setRetryPreview(result);
    }, "Retry preview ready. No assignment has been changed.");
  }
  function eligibility(id: string, stream: keyof Status["streams"]) {
    const decision = live?.streams[stream].employees.find(row => row.id === id);
    return decision ? decision.eligible ? "Eligible" : explain(decision.reasons) : "Eligibility not verified";
  }
  function identity(id: string) {
    const account = live?.streams.fresh_leads.employees.find(row => row.id === id)?.identity;
    if (!account) return <p className="mt-2 text-xs text-textSecondary">Login and verification: not verified</p>;
    return <div className="mt-2 space-y-1 text-xs text-textSecondary">
      <p>Employee state: {account.employee_active ? "Active" : "Inactive or unavailable"}</p>
      <p>Login account: {account.login_linked ? "Linked" : "Not linked"} · {account.login_available ? "Available" : "Unavailable"}</p>
      <p>Verification: {account.verification_status.replaceAll("_", " ")}</p>
    </div>;
  }
  const last = live ? Object.values(live.streams).map(row => row.last_assignment).filter((row): row is Assignment => !!row).sort((a, b) => b.at.localeCompare(a.at))[0] : undefined;

  if (!isOwner) return <SimplePageLayout title="Auto Assignment Settings"><p>Only an Owner can manage automatic assignment.</p></SimplePageLayout>;
  return <SimplePageLayout title="Auto Assignment Settings" subtitle="One saved employee order. Two independent rotations. Existing owners stay in place.">
    <div className="min-w-0 space-y-5">
      <DocumentRedistribution employeeName={id => employeeName(id)} />
      <ErrorBanner message={error ?? (settings.error ?? pending.error ?? history.error)?.message ?? null} />
      {status.error && <ErrorBanner message={`Assignment status unavailable: ${status.error.message}. Saved settings do not confirm service health.`} />}
      {live?.configuration_errors?.map(code => <ErrorBanner key={code} message={code === "duplicate_employee_ids" ? "The saved employee pool contains duplicate IDs. Deselect the repeated employee, select them once, and save. Automatic allocation is paused for this invalid pool; existing owners and cursors are preserved." : "A legacy rotation position has no verifiable last assignment receipt. Owner review is required. Existing ownership and sequence are preserved; no next employee is guessed."} />)}
      {notice && <p role="status" className="rounded-lg border border-border bg-card p-3 text-sm text-success">{notice}</p>}
      {settings.isLoading && <p role="status">Loading assignment settings...</p>}
      <section aria-label="Automatic assignment status" className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <div className={card}><p className="text-xs uppercase tracking-wide text-textSecondary">Saved state</p><p className="mt-2 text-xl font-semibold">{settings.data ? settings.data.enabled ? "Enabled" : "Paused" : "Not loaded"}</p><p className="mt-1 text-xs text-textSecondary">{settings.data ? `Settings version ${settings.data.version}` : "Waiting for the backend"}</p></div>
        <div className={card}><p className="text-xs uppercase tracking-wide text-textSecondary">Saved rotation order</p><p className="mt-2 break-words text-sm font-semibold">{settings.data?.employee_ids.map(employeeName).join(" / ") || "No employees selected"}</p><p className="mt-1 text-xs text-textSecondary">Changes below apply only after saving.</p></div>
        <div className={card}><p className="text-xs uppercase tracking-wide text-textSecondary">Last automatic assignment</p><p className="mt-2 text-sm font-semibold">{last ? employeeName(last.employee_id) : live ? "No recorded assignment" : "Not verified"}</p><p className="mt-1 text-xs text-textSecondary">{last ? formatISTDateTime(last.at) : "Based on persisted assignment receipts"}</p></div>
        <div className={card}><p className="text-xs uppercase tracking-wide text-textSecondary">Assignment service</p><p className="mt-2 text-lg font-semibold">{live ? ({ ready: "Ready", paused: "Paused", attention: "Needs review", unavailable: "Unavailable" }[live.health.state] ?? "Unknown") : "Not verified"}</p><p className="mt-1 text-xs text-textSecondary">Transactions: {live?.health.transactions ?? "not verified"}</p></div>
      </section>

      <section aria-labelledby="pool-heading" className={card}>
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3"><div><h2 id="pool-heading" className="text-lg font-semibold">Ordered employee pool</h2><p className="mt-1 text-sm text-textSecondary">Selection is not eligibility. Check each employee's access for the intake context below.</p></div><Badge warning={dirty}>{dirty ? "Unsaved changes" : "Saved settings"}</Badge></div>
        {value && <form className="space-y-5" onSubmit={event => {
          event.preventDefault(); void action(async () => {
            const saved = await apiRequest<Draft>(base, { method: "PUT", body: JSON.stringify({ enabled: value.enabled, employee_ids: value.employee_ids, version: value.version }) });
            if (saved) client.setQueryData<Settings>(["auto-assignment"], current => current ? { ...current, ...saved } : current);
            setDraft(null);
          }, "Assignment settings saved.");
        }}>
          <label className="flex items-center gap-2 text-sm font-medium"><input type="checkbox" checked={value.enabled} disabled={busy} onChange={event => update({ enabled: event.target.checked })} /> Enable automatic assignment</label>
          <div className="grid gap-5 lg:grid-cols-2">
            <fieldset className="min-w-0 space-y-2"><legend className="mb-2 text-sm font-medium">Add or remove employees</legend>
              {settings.data?.employees.map(employee => <label key={employee.id} className="flex min-w-0 items-center gap-3 rounded-lg border border-border p-3 text-sm">
                <input type="checkbox" aria-label={employee.name} checked={value.employee_ids.includes(employee.id)} disabled={busy || (!employee.active && !value.employee_ids.includes(employee.id))} onChange={event => update({ employee_ids: event.target.checked ? [...value.employee_ids, employee.id] : value.employee_ids.filter(id => id !== employee.id) })} />
                <span className="min-w-0 flex-1 break-words font-medium">{employee.name}</span><Badge warning={!employee.active}>{employee.active ? "Active" : "Inactive"}</Badge>
              </label>)}
              {!settings.data?.employees.length && <p className="text-sm text-textSecondary">No employee accounts are available.</p>}
            </fieldset>
            <div className="min-w-0"><h3 className="mb-2 text-sm font-medium">Rotation order {dirty ? "to save" : "saved"}</h3><ol className="space-y-2">
              {value.employee_ids.map((id, index) => <li key={value.employee_ids.indexOf(id) === index ? id : `${id}:duplicate:${index}`} className="rounded-lg border border-border p-3">
                <div className="flex flex-wrap items-center gap-2"><span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-orange-50 text-sm font-semibold text-orange-800">{index + 1}</span><span className="min-w-0 flex-1 break-words text-sm font-semibold">{employeeName(id)}</span>
                  <Button size="sm" variant="secondary" aria-label={`Move ${employeeName(id)} up`} disabled={busy || index === 0} onClick={() => move(index, -1)}>Up</Button><Button size="sm" variant="secondary" aria-label={`Move ${employeeName(id)} down`} disabled={busy || index === value.employee_ids.length - 1} onClick={() => move(index, 1)}>Down</Button>
                </div>
                {identity(id)}
                <p className="mt-2 text-xs text-textSecondary">Fresh Leads: {eligibility(id, "fresh_leads")}</p><p className="mt-1 text-xs text-textSecondary">Document Collection: {eligibility(id, "document_collection")}</p>
                {!settings.data?.employee_ids.includes(id) && <p className="mt-1 text-xs text-textSecondary">Not in the saved pool yet. Eligibility will be verified after saving.</p>}
              </li>)}
            </ol>{!value.employee_ids.length && <p className="rounded-lg border border-dashed border-border p-4 text-sm text-textSecondary">Select employees to build the rotation order.</p>}
            </div>
          </div>
          <div className="flex flex-wrap gap-2 border-t border-border pt-4"><Button type="submit" disabled={busy}>Save settings</Button><Button variant="secondary" disabled={busy || !draft} onClick={() => setDraft(null)}>Discard changes</Button></div>
        </form>}
      </section>

      <section aria-labelledby="rotation-heading" className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3"><div><h2 id="rotation-heading" className="text-lg font-semibold">Independent rotation status</h2><p className="mt-1 text-sm text-textSecondary">These cards use saved settings, not unsaved selections.</p></div><Button variant="secondary" size="sm" onClick={() => void client.invalidateQueries({ queryKey: ["auto-assignment"] })}>Refresh diagnostics</Button></div>
        <div className={card}><label className="block text-sm font-medium" htmlFor="assignment-product">Eligibility context</label><select id="assignment-product" className="mt-2 min-h-10 max-w-full rounded-lg border border-border bg-card p-2 text-sm" value={category} onChange={event => setCategory(event.target.value)}><option value="loan">Loan products</option><option value="insurance">Insurance products</option></select>
          <p className="mt-2 text-xs text-textSecondary">Eligibility uses the existing product module and workflow access rules. Unscoped intake is shown by default; records with a branch or department are evaluated in their own scope.</p>
          <details className="mt-3 text-sm"><summary className="cursor-pointer font-medium">Check a branch or department scope</summary><div className="mt-3 grid gap-3 sm:grid-cols-3"><label className="min-w-0">Branch ID<input className="mt-1 w-full rounded-lg border border-border p-2" value={scopeDraft.branch_id} onChange={event => setScopeDraft({ ...scopeDraft, branch_id: event.target.value })} /></label><label className="min-w-0">Department ID<input className="mt-1 w-full rounded-lg border border-border p-2" value={scopeDraft.department_id} onChange={event => setScopeDraft({ ...scopeDraft, department_id: event.target.value })} /></label><Button variant="secondary" className="self-end" onClick={() => setScope(scopeDraft)}>Apply context</Button></div></details>
          {live && <p className="mt-3 break-words text-xs text-textSecondary">Checked {formatISTDateTime(live.checked_at)}. {live.snapshot_consistent ? "Consistent backend snapshot." : "Snapshot not verified."} Topology checked; no write probe performed.</p>}
        </div>
        <div className="grid gap-3 lg:grid-cols-2">{(["fresh_leads", "document_collection"] as const).map(stream => {
          const data = live?.streams[stream];
          return <article key={stream} aria-label={stream === "fresh_leads" ? "Fresh Leads rotation" : "Document Collection rotation"} className={card}>
            <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold">{stream === "fresh_leads" ? "Fresh Leads" : "Document Collection"}</h3><Badge>Independent cursor</Badge></div>
            <p className="mt-4 text-xs text-textSecondary">{settings.data?.enabled ? "Next eligible employee" : "Next eligible after resume"}</p><p className="mt-1 text-xl font-semibold">{data ? data.next_employee_id ? employeeName(data.next_employee_id) : "No available assignee" : "Not verified"}</p>
            <dl className="mt-4 grid grid-cols-2 gap-3 border-t border-border pt-3 text-sm"><div><dt className="text-xs text-textSecondary">Last assigned</dt><dd className="mt-1 break-words">{data?.last_assignment ? employeeName(data.last_assignment.employee_id) : "No recorded assignment"}</dd></div><div><dt className="text-xs text-textSecondary">Committed position</dt><dd className="mt-1">{data?.sequence ?? "Not verified"}</dd></div></dl>
            {data?.last_assignment && <p className="mt-3 break-all text-xs text-textSecondary">{data.last_assignment.reference} / {formatISTDateTime(data.last_assignment.at)}</p>}
            {data?.legacy_pending && <p className="mt-3 text-sm text-amber-900">Legacy operation needs review before the next allocation.</p>}
            {data?.continuation === "verified_last_owner" && <p className="mt-3 text-xs text-textSecondary">Continuing after the verified last automatic owner. The committed position is preserved.</p>}
            {data?.employees.filter(row => !row.eligible).map(row => <p key={row.id} className="mt-3 rounded-lg bg-amber-50 p-3 text-xs text-amber-900">{employeeName(row.id)} is skipped: {explain(row.reasons)}. Selection does not change access.</p>)}
          </article>;
        })}</div>
        {live && <p className="break-all text-xs text-textSecondary">Backend: {live.engine_version} / Company database: {live.database_scope} / Saved settings version: {live.settings_version}</p>}
      </section>

      <section aria-labelledby="pending-heading" className={card}>
        <h2 id="pending-heading" className="font-semibold">Unassigned intake for review ({pending.data?.total ?? 0})</h2><p className="mt-2 text-sm text-textSecondary">New marked operations can be recovered by the service. Historical or unmarked intake is never swept into automatic retry; preview and confirm it explicitly.</p>
        <div className="my-4 flex flex-wrap gap-2">{[["all", "All intake"], ["new", `New awaiting assignment (${live?.queues.new ?? "-"})`], ["historical", `Historical / unmarked (${live?.queues.historical ?? "-"})`]].map(([id, label]) => <Button key={id} size="sm" variant={kind === id ? "primary" : "secondary"} aria-pressed={kind === id} onClick={() => { setKind(id); setPage(1); }}>{label}</Button>)}</div>
        <Button disabled={busy || !settings.data?.enabled || !pending.data?.items.length} onClick={() => void preview(pending.data!.items.map(({ id, collection }) => ({ id, collection })))}>Preview retry for this page</Button>
        {retryResult && <div role="status" className="mt-3 text-sm"><p>Successfully assigned: {retryResult.assigned} / Skipped: {retryResult.skipped} / Failed: {retryResult.failed}</p><ul>{retryResult.results.filter(row => row.status !== "assigned").map(row => <li key={`${row.collection}:${row.id}`} className="break-all">{row.id}: {row.reason}</li>)}</ul></div>}
        <div className="mt-4 space-y-3">{pending.data?.items.map(row => <div key={`${row.collection}:${row.id}`} className="flex min-w-0 flex-wrap items-center gap-3 border-t border-border pt-3 text-sm"><Link className="min-w-0 flex-1 break-all font-medium text-primary-dark underline" to={row.route}>Open {row.collection === "leads" ? "lead" : "application"} {row.id}</Link><Badge>{row.queue === "new" ? "New awaiting assignment" : "Historical / unmarked"}</Badge><span className="basis-full text-xs text-textSecondary">{assignmentError(row.error)}</span><Button size="sm" disabled={busy || !settings.data?.enabled} onClick={() => void preview([{ id: row.id, collection: row.collection }])}>Preview retry</Button></div>)}</div>
        {!pending.isLoading && !pending.data?.items.length && <p className="mt-4 text-sm text-textSecondary">No unassigned intake in this view.</p>}
        <div className="mt-4 flex flex-wrap items-center gap-3"><Button variant="secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button><span className="text-sm">Page {page}</span><Button variant="secondary" disabled={page * 20 >= (pending.data?.total ?? 0)} onClick={() => setPage(page + 1)}>Next</Button></div>
      </section>
      {retryPreview && <Modal open title="Confirm unassigned intake retry" onClose={() => { if (!busy) setRetryPreview(null); }}><div className="space-y-4 text-sm"><p>{retryPreview.eligible} eligible / {retryPreview.skipped} skipped / {retryPreview.failed} failed. Confirm assigning these original records using the saved rotation, including any historical rows selected.</p><ul>{retryPreview.results.map(row => <li key={`${row.collection}:${row.id}`} className="break-all">{row.id}: {row.reason}</li>)}</ul><div className="flex flex-wrap gap-2"><Button disabled={busy || !retryPreview.eligible} onClick={() => void action(async () => { setRetryResult(await apiRequest<AssignmentResult>(`${base}/bulk-retry`, { method: "POST", body: JSON.stringify({ records: retryRecords, preview_id: retryPreview.preview_id }) })); setRetryPreview(null); }, "Retry finished. Review the individual results.")}>Confirm retry</Button><Button variant="secondary" disabled={busy} onClick={() => setRetryPreview(null)}>Cancel</Button></div></div></Modal>}

      <section aria-labelledby="activity-heading" className={card}>
        <h2 id="activity-heading" className="font-semibold">Recent assignment activity</h2><p className="mt-1 text-xs text-textSecondary">Persisted assignment history. Existing records are not rebalanced.</p>
        <div className="mt-4 hidden grid-cols-6 gap-3 border-b border-border pb-2 text-xs font-medium text-textSecondary md:grid"><span>Record ID</span><span>Module</span><span>Reference</span><span>Assigned employee</span><span>Assignment time</span><span>Type</span></div>
        {history.data?.items.map(row => {
          const metadata = row.metadata;
          const id = metadata?.record_id ?? metadata?.lead_id ?? metadata?.application_id;
          const application = metadata?.collection === "applications" || !!metadata?.application_id;
          const automatic = row.event_type === "crm_auto_assigned";
          const module = metadata?.stream === "document_collection" ? "Document Collection" : metadata?.stream === "fresh_leads" ? "Fresh Leads" : application ? "Applications" : "Leads";
          return <div key={row.id} className="grid min-w-0 gap-2 border-b border-border py-3 text-sm md:grid-cols-6 md:gap-3"><div className="min-w-0 break-all">{id ? <Link className="font-medium text-primary-dark underline" to={`${application ? "/applications" : "/leads"}/${id}`}>{id}</Link> : "No record reference"}</div><p>{module}</p><p className="break-all">{metadata?.reference ?? id ?? "Not recorded"}</p><p className="break-words">{row.employee_name ?? "Not recorded"}</p><p className="text-xs">{formatISTDateTime(row.created_at)}</p><div><Badge>{automatic ? "Automatic" : "Manual"}</Badge>{metadata?.decision?.skipped.map(item => <p key={item.id} className="mt-2 text-xs text-textSecondary">Skipped {employeeName(item.id)}: {explain(item.reasons)}</p>)}</div></div>;
        })}
        {!history.data?.items.length && <p className="mt-4 text-sm text-textSecondary">No assignment events yet.</p>}
        <div className="mt-4 flex flex-wrap items-center gap-3"><Button variant="secondary" disabled={historyPage === 1} onClick={() => setHistoryPage(historyPage - 1)}>Previous history</Button><span className="text-sm">Page {historyPage}</span><Button variant="secondary" disabled={historyPage * 20 >= (history.data?.total ?? 0)} onClick={() => setHistoryPage(historyPage + 1)}>Next history</Button></div>
      </section>
    </div>
  </SimplePageLayout>;
}
