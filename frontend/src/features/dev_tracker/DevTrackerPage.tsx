import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { Button } from "@/components/buttons/Button";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { FormField } from "@/components/forms/FormField";
import { SelectField } from "@/components/forms/SelectField";
import { TextareaField } from "@/components/forms/TextareaField";
import { SimplePageLayout } from "@/components/layout/SimplePageLayout";
import { Drawer } from "@/components/overlays/Drawer";
import { Modal } from "@/components/overlays/Modal";
import { Pagination } from "@/components/tables/Pagination";
import { usePermissions } from "@/features/access_control/usePermissions";
import { useAuth } from "@/features/auth/useAuth";
import { formatISTDate, formatISTDateTime } from "@/shared/dateFormat";
import { Icon } from "@/theme/icons";
import * as api from "./api";
import type { Person, Stage, StageType, Task } from "./api";

const stageEntries = Object.entries(api.stages) as [StageType, string][];
const date = (value: string | null) => value ? formatISTDate(value) : "—";
const iso = (value: string | null) => value?.slice(0, 10) ?? "";
const message = (error: unknown) => error instanceof Error ? error.message : "Unable to save. Please retry.";
const successful = (status: string) => ["Completed", "Approved"].includes(status);
const canStage = (can: (key: string, action: string) => boolean, type: StageType) => can(`dev_tracker:${type}`, type.endsWith("approval") ? "approve" : "edit");
const palette: Record<string, string> = {
  "Not Started": "bg-gray-100 text-gray-700", Pending: "bg-gray-100 text-gray-700",
  "In Progress": "bg-blue-50 text-blue-700", Completed: "bg-green-50 text-green-800", Approved: "bg-green-50 text-green-800",
  Failed: "bg-red-50 text-red-700", Rejected: "bg-red-50 text-red-700", "On Hold": "bg-orange-50 text-orange-800",
  "Pending Approval": "bg-orange-50 text-orange-800",
};
function Badge({ status }: { status: string }) { return <span className={`inline-block rounded-full px-2.5 py-1 text-xs font-medium ${palette[status] ?? palette.Pending}`}>{status}</span>; }

export function DevTrackerPage() {
  const { can, loading } = usePermissions();
  const { userId } = useAuth();
  const cache = useQueryClient();
  const [params, setParams] = useSearchParams();
  const allowed = !loading && can("dev_tracker:tasks", "view");
  const query = params.toString();
  const tasks = useQuery({ queryKey: ["dev-tracker", userId, query], queryFn: () => api.listTasks(query), enabled: allowed, retry: false });
  const [taskForm, setTaskForm] = useState<Task | "new" | null>(null);
  const [stageForm, setStageForm] = useState<{ task: Task; stage: Stage } | null>(null);
  const employees = useQuery({ queryKey: ["dev-tracker-people", userId], queryFn: api.people, enabled: allowed && !!stageForm, retry: false });
  const [panel, setPanel] = useState<{ task: Task; stage?: Stage } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const [includeHistory, setIncludeHistory] = useState(false);
  const refresh = () => cache.invalidateQueries({ queryKey: ["dev-tracker"] });
  function filter(key: string, value: string) { const next = new URLSearchParams(params); if (value) next.set(key, value); else next.delete(key); if (key === "developer_name") next.delete("developer_id"); if (key !== "page") next.delete("page"); setParams(next); }
  const page = Math.max(1, Number(params.get("page")) || 1);
  const size = Math.max(1, Number(params.get("page_size")) || 20);
  async function download(format: "xlsx" | "pdf") {
    setExporting(true); setError(null);
    try { await api.exportTasks(query, format, includeHistory); } catch (caught) { setError(message(caught)); } finally { setExporting(false); }
  }
  return <SimplePageLayout title="Dev Tracker" subtitle="Track development tasks, testing, approvals and final delivery." actions={allowed && <>
    {can("dev_tracker:tasks", "export") && <div className="flex flex-wrap items-center gap-2"><label className="text-xs"><input type="checkbox" checked={includeHistory} onChange={event => setIncludeHistory(event.target.checked)} /> Include comments &amp; activity</label><Button variant="secondary" disabled={exporting} onClick={() => void download("xlsx")}>Export Excel</Button><Button variant="secondary" disabled={exporting} onClick={() => void download("pdf")}>Export PDF</Button></div>}
    {can("dev_tracker:tasks", "create") && <Button icon={<Icon name="plus" />} onClick={() => setTaskForm("new")}>Add Item</Button>}
  </>}>
    <ErrorBanner message={error ?? (tasks.error ? message(tasks.error) : employees.error ? message(employees.error) : null)} />
    {loading ? <p role="status">Loading permissions…</p> : !allowed ? <p role="alert">Dev Tracker access is not granted.</p> : <>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">{[["total", "Total Tasks"], ["in_progress", "In Progress"], ["pending_approval", "Pending Approval"], ["overdue", "Overdue"], ["completed", "Completed"]].map(([key, label]) => <article key={key} className="rounded-xl border border-border bg-card p-5"><p className="text-sm text-textSecondary">{label}</p><p aria-label={label + " count"} className="mt-2 text-3xl font-semibold">{tasks.data ? tasks.data.summary[key] ?? 0 : "—"}</p></article>)}</div>
      <div className="mt-5 rounded-xl border border-border bg-card p-4">
        <div aria-label="Task views" className="mb-4 flex flex-wrap gap-2">{[["all", "All", "total"], ["in_progress", "In Progress", "in_progress"], ["pending", "Pending", "pending"], ["completed", "Completed", "completed"]].map(([tab, label, count]) => <Button key={tab} variant={(params.get("tab") ?? "all") === tab ? "primary" : "secondary"} aria-pressed={(params.get("tab") ?? "all") === tab} onClick={() => filter("tab", tab)}>{label} ({tasks.data?.summary[count] ?? 0})</Button>)}</div>
        <div className="grid gap-x-4 sm:grid-cols-2 lg:grid-cols-3"><FormField label="Search task name" value={params.get("search") ?? ""} onChange={event => filter("search", event.target.value)} /><FormField label="Developer" type="text" maxLength={200} placeholder="Type a full or partial name" value={params.get("developer_name") ?? tasks.data?.items.find(task => task.developer_id === params.get("developer_id"))?.developer_name ?? ""} onChange={event => filter("developer_name", event.target.value)} /><SelectField label="Overall task status" value={params.get("status") ?? ""} options={[{ value: "", label: "All statuses" }, ...api.overallStatuses.map(value => ({ value, label: value }))]} onChange={event => filter("status", event.target.value)} /><FormField label="Due date from" type="date" value={params.get("date_from") ?? ""} onChange={event => filter("date_from", event.target.value)} /><FormField label="Due date to" type="date" value={params.get("date_to") ?? ""} onChange={event => filter("date_to", event.target.value)} /><label className="flex min-h-10 items-center gap-2"><input type="checkbox" checked={params.get("overdue") === "true"} onChange={event => filter("overdue", event.target.checked ? "true" : "")} /> Overdue only</label></div>
        <Button variant="ghost" onClick={() => setParams({})}>Clear filters</Button>
      </div>
      {tasks.isFetching && <p role="status" className="my-4">Loading development tasks…</p>}
      {tasks.isError && <Button variant="secondary" onClick={() => void tasks.refetch()}>Retry loading tasks</Button>}
      <div className="mt-5 max-w-full overflow-x-auto rounded-xl border border-border bg-card"><table className="w-full min-w-[1350px] text-left text-sm"><thead className="bg-background"><tr>{["#", "Name", ...Object.values(api.stages), "Actions"].map(label => <th key={label} scope="col" className="px-4 py-4 font-semibold">{label}</th>)}</tr></thead><tbody>{tasks.data?.items.map((task, index) => <tr key={task.id} className="border-t border-border align-top"><td className="p-4">{(page - 1) * size + index + 1}</td><td className="max-w-[240px] p-4"><p className="break-words font-semibold">{task.name}</p><p className="my-2 text-xs text-textSecondary">{task.developer_name || "Unassigned"}</p><Badge status={task.overall_status} /></td>{stageEntries.map(([type, label]) => {
        const stage = task.stages.find(item => item.type === type);
        return <td key={type} className="p-4">{stage && <div className="space-y-2"><Badge status={stage.status} /><p className="text-xs text-textSecondary">Due: {date(stage.due_date)}</p><p className="text-xs text-textSecondary">Done: {date(stage.completed_date)}</p><button type="button" className="flex min-h-10 items-center gap-1 rounded-lg border border-border px-2 text-xs hover:bg-background" aria-label={`${label} comments for ${task.name}`} onClick={() => setPanel({ task, stage })}><Icon name="chat" className="h-4 w-4" />Comments: {stage.comment_count}</button>{canStage(can, type) && <Button size="sm" variant="secondary" aria-label={`Edit ${label} for ${task.name}`} onClick={() => setStageForm({ task, stage })}>{type.endsWith("approval") ? "Review" : "Update"}</Button>}</div>}</td>;
      })}<td className="space-y-2 p-4"><Button size="sm" variant="secondary" onClick={() => setPanel({ task })}>Activity</Button>{can("dev_tracker:tasks", "edit") && <Button size="sm" variant="secondary" onClick={() => setTaskForm(task)}>Edit task</Button>}</td></tr>)}</tbody></table>{tasks.data?.total === 0 && <p className="p-8 text-center text-textSecondary">No development tasks match these filters.</p>}</div>
      <Pagination page={page} pageSize={size} totalItems={tasks.data?.total ?? 0} totalPages={Math.max(1, Math.ceil((tasks.data?.total ?? 0) / size))} onPageChange={value => filter("page", String(value))} onPageSizeChange={value => filter("page_size", String(value))} />
    </>}
    {taskForm && <TaskForm record={taskForm === "new" ? undefined : taskForm} onClose={() => setTaskForm(null)} onSaved={() => { setTaskForm(null); void refresh(); }} />}
    {stageForm && <StageForm {...stageForm} people={employees.data ?? []} onClose={() => setStageForm(null)} onSaved={() => { setStageForm(null); void refresh(); }} />}
    {panel && <HistoryPanel key={`${panel.task.id}:${panel.stage?.type ?? "activity"}`} task={panel.task} stage={panel.stage} writable={can("dev_tracker:comments", "create")} onClose={() => setPanel(null)} onComment={() => void refresh()} />}
  </SimplePageLayout>;
}

function TaskDueDate({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  const container = useRef<HTMLDivElement>(null);
  return <div ref={container} className="relative">
    <FormField label={label} type="date" className="pr-14" value={value} onChange={event => onChange(event.target.value)} />
    <div className="absolute right-1 top-8 flex h-9 w-10 items-center justify-center rounded-md text-primary focus-within:ring-2 focus-within:ring-primary/30">
      <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M16 3v4M8 3v4M3 11h18" /></svg>
      <input type="date" aria-label={`Select ${label} from calendar`} title={`Select ${label} from calendar`} value={value} className="absolute inset-0 h-full w-full cursor-pointer opacity-0" onClick={event => event.currentTarget.showPicker?.()} onChange={event => {
        container.current?.querySelector<HTMLInputElement>('input[type="text"]')?.setCustomValidity("");
        onChange(event.target.value);
      }} />
    </div>
  </div>;
}

function TaskForm({ record, onClose, onSaved }: { record?: Task; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState(record?.name ?? ""); const [description, setDescription] = useState(record?.description ?? "");
  const [developer, setDeveloper] = useState(record?.developer_name ?? ""); const [dates, setDates] = useState<Record<string, string>>({});
  const [key] = useState(() => crypto.randomUUID()); const [busy, setBusy] = useState(false); const lock = useRef(false); const [error, setError] = useState<string | null>(null);
  async function submit(event: FormEvent) { event.preventDefault(); if (lock.current) return; lock.current = true; setBusy(true); setError(null); try {
    await api.saveTask({ name, description, developer_name: developer, ...(record ? { version: record.version } : { request_key: key, due_dates: Object.fromEntries(Object.entries(dates).map(([type, value]) => [type, value || null])) }) }, record?.id); onSaved(); } catch (caught) { setError(message(caught)); } finally { lock.current = false; setBusy(false); } }
  return <Modal solid open title={record ? "Edit development task" : "Add development task"} size="lg" onClose={() => { if (!busy) onClose(); }}><form onSubmit={submit}><ErrorBanner message={error} /><FormField label="Task Name" required maxLength={200} value={name} onChange={event => setName(event.target.value)} /><TextareaField label="Description" value={description} maxLength={10000} onChange={event => setDescription(event.target.value)} /><FormField label="Assigned Developer / Responsible Person" type="text" maxLength={200} autoComplete="off" placeholder="Type any developer or responsible person name" value={developer} onChange={event => setDeveloper(event.target.value)} />{!record && <div className="grid gap-x-4 sm:grid-cols-2">{stageEntries.map(([type, label]) => <TaskDueDate key={type} label={`${label} Due Date`} value={dates[type] ?? ""} onChange={value => setDates(old => ({ ...old, [type]: value }))} />)}</div>}<div className="flex flex-wrap gap-3"><Button variant="secondary" disabled={busy} onClick={onClose}>Cancel</Button><Button type="submit" loading={busy}>Save task</Button></div></form></Modal>;
}

function StageForm({ task, stage, people, onClose, onSaved }: { task: Task; stage: Stage; people: Person[]; onClose: () => void; onSaved: () => void }) {
  const [status, setStatus] = useState(stage.status); const [due, setDue] = useState(iso(stage.due_date)); const [completed, setCompleted] = useState(iso(stage.completed_date)); const [responsible, setResponsible] = useState(stage.responsible_id ?? ""); const [clear, setClear] = useState(false);
  const [busy, setBusy] = useState(false); const lock = useRef(false); const [error, setError] = useState<string | null>(null);
  async function submit(event: FormEvent) { event.preventDefault(); if (lock.current) return; lock.current = true; setBusy(true); setError(null); try { await api.saveStage(task.id, stage.type, { status, due_date: due || null, completed_date: completed || null, responsible_id: responsible || null, clear_completed_date: clear, version: stage.version }); onSaved(); } catch (caught) { setError(message(caught)); } finally { lock.current = false; setBusy(false); } }
  return <Modal solid open title={`Edit ${api.stages[stage.type]}`} description={task.name} onClose={() => { if (!busy) onClose(); }}><form onSubmit={submit}><ErrorBanner message={error} /><SelectField label="Status" options={api.statuses.map(value => ({ value, label: value }))} value={status} onChange={event => setStatus(event.target.value)} /><FormField label="Due Date" type="date" value={due} onChange={event => setDue(event.target.value)} /><FormField label="Completed Date" type="date" required={successful(status)} value={completed} onChange={event => setCompleted(event.target.value)} /><SelectField label="Responsible Person" value={responsible} options={[{ value: "", label: "Unassigned" }, ...people.map(person => ({ value: person.id, label: person.name }))]} onChange={event => setResponsible(event.target.value)} />{stage.completed_date && <label className="mb-4 flex items-center gap-2 text-sm"><input type="checkbox" checked={clear} onChange={event => { setClear(event.target.checked); setCompleted(event.target.checked ? "" : iso(stage.completed_date)); }} /> Explicitly clear the saved completion date</label>}<div className="flex flex-wrap gap-3"><Button variant="secondary" disabled={busy} onClick={onClose}>Cancel</Button><Button loading={busy} type="submit">Save stage</Button></div></form></Modal>;
}

function HistoryPanel({ task, stage, writable, onClose, onComment }: { task: Task; stage?: Stage; writable: boolean; onClose: () => void; onComment: () => void }) {
  const [page, setPage] = useState(1); const [text, setText] = useState(""); const [key, setKey] = useState(() => crypto.randomUUID()); const [busy, setBusy] = useState(false); const lock = useRef(false); const [error, setError] = useState<string | null>(null);
  const { userId } = useAuth();
  const history = useQuery<api.Timeline<api.Comment | api.Activity>>({ queryKey: ["dev-tracker-history", userId, task.id, stage?.type, page], queryFn: () => stage ? api.comments(task.id, stage.type, page) : api.activity(task.id, page), retry: false });
  async function submit(event: FormEvent) { event.preventDefault(); if (!stage || lock.current) return; lock.current = true; setBusy(true); setError(null); try { await api.addComment(task.id, stage.type, { text, request_key: key }); setText(""); setKey(crypto.randomUUID()); setPage(1); await history.refetch(); onComment(); } catch (caught) { setError(message(caught)); } finally { lock.current = false; setBusy(false); } }
  return <Drawer open title={stage ? "Comments history" : "Task activity"} description={`${task.name}${stage ? ` · ${api.stages[stage.type]}` : ""}`} onClose={() => { if (!busy) onClose(); }}><div className="min-w-0"><ErrorBanner message={error ?? (history.error ? message(history.error) : null)} />{history.isFetching && <p role="status">Loading history…</p>}{history.isError && <Button variant="secondary" onClick={() => void history.refetch()}>Retry history</Button>}{stage && writable && <form onSubmit={submit}><TextareaField label="New comment" required maxLength={10000} value={text} onChange={event => setText(event.target.value)} /><Button type="submit" loading={busy}>Add Comment</Button></form>}<p className="my-4 text-xs text-textSecondary">Latest first · India Standard Time</p>{history.data?.total === 0 && <p>No history yet.</p>}<ol aria-label={stage ? "Stage comments" : "Activity timeline"} className="space-y-4">{history.data?.items.map(entry => <li key={entry.id} className="break-words rounded-lg border border-border bg-background p-4"><p className="text-sm font-semibold">{"author_name" in entry ? entry.author_name : entry.actor_name}</p><time className="text-xs text-textSecondary">{formatISTDateTime(entry.created_at)}</time>{"text" in entry ? <p className="mt-2 whitespace-pre-wrap">{entry.text}</p> : <><p className="mt-2 font-medium">{entry.action.replaceAll("_", " ")}</p>{entry.stage_id && <p className="text-xs">{api.stages[task.stages.find(item => item.id === entry.stage_id)?.type ?? "development"]}</p>}<p className="mt-1 whitespace-pre-wrap text-xs">{JSON.stringify(entry.before)} → {JSON.stringify(entry.after)}</p></>}</li>)}</ol><Pagination page={page} pageSize={50} totalItems={history.data?.total ?? 0} totalPages={Math.max(1, Math.ceil((history.data?.total ?? 0) / 50))} onPageChange={setPage} /></div></Drawer>;
}
